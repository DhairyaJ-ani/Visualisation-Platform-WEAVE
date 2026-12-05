import { create } from "zustand";
import { api } from "@/lib/api";
import type {
  CreateExperimentPayload,
  Experiment,
  ExperimentComparison,
  ExperimentDebugResponse,
  ExperimentLogEntry,
  ExperimentResultsResponse,
} from "@/lib/types";
import { useWorkspace } from "./workspace";

type ExperimentsState = {
  workspaceId: string | null;
  open: boolean;
  creating: boolean;
  prefillNodeIds: string[];
  experiments: Experiment[];
  selectedId: string | null;
  selected: Experiment | null;
  logs: ExperimentLogEntry[];
  results: ExperimentResultsResponse | null;
  debug: ExperimentDebugResponse | null;
  comparison: ExperimentComparison | null;
  streaming: boolean;
  busy: string | null;
  error: string | null;
  openPanel: (options?: { experimentId?: string; createFromNodeIds?: string[] }) => void;
  closePanel: () => void;
  setCreating: (creating: boolean, prefillNodeIds?: string[]) => void;
  setError: (error: string | null) => void;
  init: (workspaceId: string) => Promise<void>;
  refreshList: (workspaceId?: string) => Promise<void>;
  selectExperiment: (id: string) => Promise<void>;
  streamLogs: (id: string) => void;
  createExperiment: (payload: CreateExperimentPayload) => Promise<Experiment | null>;
  runExperiment: (id: string, paramsOverride?: Record<string, unknown>) => Promise<void>;
  cancelExperiment: (id: string) => Promise<void>;
  rerunExperiment: (
    id: string,
    body: { title?: string; params?: Record<string, unknown>; auto_run?: boolean },
  ) => Promise<Experiment | null>;
  recoverExperiment: (id: string) => Promise<void>;
};

let activeSource: EventSource | null = null;

function closeStream() {
  if (activeSource) {
    activeSource.close();
    activeSource = null;
  }
}

function errorText(err: unknown) {
  return err instanceof Error && err.message ? err.message : "Experiment request failed";
}

export const useExperiments = create<ExperimentsState>((set, get) => ({
  workspaceId: null,
  open: false,
  creating: false,
  prefillNodeIds: [],
  experiments: [],
  selectedId: null,
  selected: null,
  logs: [],
  results: null,
  debug: null,
  comparison: null,
  streaming: false,
  busy: null,
  error: null,
  openPanel: (options) => {
    set({
      open: true,
      creating: Boolean(options?.createFromNodeIds),
      prefillNodeIds: options?.createFromNodeIds ?? [],
    });
    const wid = get().workspaceId ?? useWorkspace.getState().workspace?.id;
    if (wid) {
      void get().refreshList(wid);
    }
    if (options?.experimentId) {
      void get().selectExperiment(options.experimentId);
    }
  },
  closePanel: () => {
    closeStream();
    set({ open: false, streaming: false });
  },
  setCreating: (creating, prefillNodeIds = []) => set({ creating, prefillNodeIds }),
  setError: (error) => set({ error }),
  init: async (workspaceId) => {
    closeStream();
    set({
      workspaceId,
      experiments: [],
      selectedId: null,
      selected: null,
      logs: [],
      results: null,
      debug: null,
      comparison: null,
      streaming: false,
      error: null,
    });
    await get().refreshList(workspaceId);
  },
  refreshList: async (workspaceId) => {
    const wid = workspaceId ?? get().workspaceId;
    if (!wid) return;
    try {
      const list = await api.experiments(wid);
      set({ experiments: list, error: null });
      const currentSelected = get().selectedId;
      if (!currentSelected && list.length > 0 && !get().creating) {
        await get().selectExperiment(list[0].id);
      }
    } catch (err) {
      set({ error: errorText(err) });
    }
  },
  selectExperiment: async (id) => {
    closeStream();
    set({ selectedId: id, busy: "load", error: null, creating: false });
    try {
      const [detail, logsRes, resultsRes, debugRes] = await Promise.all([
        api.experiment(id),
        api.experimentLogs(id).catch(() => null),
        api.experimentResults(id).catch(() => null),
        api.experimentDebug(id).catch(() => null),
      ]);
      let comparison = resultsRes?.comparison ?? null;
      if (!comparison && detail.parent_experiment_id) {
        comparison = await api.experimentCompare(id).catch(() => null);
      }
      set({
        selected: detail,
        logs: logsRes?.entries ?? [],
        results: resultsRes,
        debug: debugRes,
        comparison,
        busy: null,
      });
    } catch (err) {
      set({ busy: null, error: errorText(err) });
    }
  },
  streamLogs: (id) => {
    closeStream();
    if (typeof EventSource === "undefined") return;
    set({ streaming: true, logs: [] });
    const source = new EventSource(`/api/experiments/${encodeURIComponent(id)}/logs/stream`);
    activeSource = source;
    source.addEventListener("log", (event) => {
      try {
        const entry = JSON.parse((event as MessageEvent).data) as ExperimentLogEntry;
        set((state) => ({ logs: [...state.logs, entry] }));
      } catch {
        /* ignore malformed log line */
      }
    });
    source.addEventListener("done", () => {
      closeStream();
      set({ streaming: false });
    });
    source.onerror = () => {
      closeStream();
      set({ streaming: false });
    };
  },
  createExperiment: async (payload) => {
    set({ busy: "create", error: null });
    try {
      const created = await api.createExperiment(payload);
      await get().refreshList(payload.workspace_id);
      await get().selectExperiment(created.id);
      await useWorkspace.getState().refresh();
      set({ busy: null, creating: false, prefillNodeIds: [] });
      return created;
    } catch (err) {
      set({ busy: null, error: errorText(err) });
      return null;
    }
  },
  runExperiment: async (id, paramsOverride) => {
    set({ busy: "run", error: null });
    try {
      await api.runExperiment(id, paramsOverride);
      await get().refreshList();
      await get().selectExperiment(id);
      get().streamLogs(id);
      await useWorkspace.getState().refresh();
      set({ busy: null });
    } catch (err) {
      set({ busy: null, error: errorText(err) });
    }
  },
  cancelExperiment: async (id) => {
    set({ busy: "cancel", error: null });
    try {
      await api.cancelExperiment(id);
      closeStream();
      await get().refreshList();
      await get().selectExperiment(id);
      set({ busy: null, streaming: false });
    } catch (err) {
      set({ busy: null, error: errorText(err) });
    }
  },
  rerunExperiment: async (id, body) => {
    set({ busy: "rerun", error: null });
    try {
      const created = await api.rerunExperiment(id, body);
      await get().refreshList();
      await get().selectExperiment(created.id);
      await useWorkspace.getState().refresh();
      set({ busy: null });
      return created;
    } catch (err) {
      set({ busy: null, error: errorText(err) });
      return null;
    }
  },
  recoverExperiment: async (id) => {
    set({ busy: "recover", error: null });
    try {
      await api.recoverExperiment(id);
      await get().refreshList();
      await get().selectExperiment(id);
      await useWorkspace.getState().refresh();
      set({ busy: null });
    } catch (err) {
      set({ busy: null, error: errorText(err) });
    }
  },
}));
