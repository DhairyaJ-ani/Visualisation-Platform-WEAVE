import { create } from "zustand";
import { AI_DOWN, api, type AgentResult, type Citation, type InsightView, type ReportData, type ReportSource, type Suggestions } from "@/lib/api";
import { useWorkspace } from "./workspace";

export type AiTab = "chat" | "suggestions" | "insights" | "report";

export type ChatMessage = {
  id: string;
  role: "user" | "ai";
  text: string;
  citations?: Citation[];
  agents?: string[];
  tools?: string[];
  planner?: string;
  error?: boolean;
  hasReport?: boolean;
  fallback?: boolean;
};

type AiState = {
  workspaceId: string | null;
  enabled: boolean | null;
  offline: boolean;
  mode: string;
  open: boolean;
  tab: AiTab;
  messages: ChatMessage[];
  conversationId: string | null;
  busy: string | null;
  suggestions: Suggestions;
  insights: InsightView | null;
  report: string;
  reportSources: ReportSource[];
  reportData: ReportData | null;
  notice: string | null;
  openPanel: (tab?: AiTab) => void;
  closePanel: () => void;
  setTab: (tab: AiTab) => void;
  init: (workspaceId: string) => Promise<void>;
  ask: (message: string, nodeIds?: string[]) => Promise<void>;
  refreshSuggestions: () => Promise<void>;
  decide: (id: string, accept: boolean) => Promise<void>;
  decideAll: (accept: boolean) => Promise<void>;
  loadInsights: () => Promise<void>;
  generateReport: (request?: string) => Promise<void>;
  findRelated: (nodeId: string) => Promise<string>;
  setNotice: (notice: string | null) => void;
};

const empty: Suggestions = { edges: [], groups: [] };
let counter = 0;
const nextId = () => `m${++counter}`;

function failure(error: unknown) {
  return error instanceof Error && error.message ? error.message : AI_DOWN;
}

export const useAi = create<AiState>((set, get) => {
  const guard = async <T,>(label: string, fn: () => Promise<T>): Promise<T | undefined> => {
    set({ busy: label, notice: null });
    try {
      return await fn();
    } catch (error) {
      set({ notice: failure(error) });
      return undefined;
    } finally {
      set({ busy: null });
    }
  };

  return {
    workspaceId: null,
    enabled: null,
    offline: false,
    mode: "",
    open: false,
    tab: "chat",
    messages: [],
    conversationId: null,
    busy: null,
    suggestions: empty,
    insights: null,
    report: "",
    reportSources: [],
    reportData: null,
    notice: null,
    openPanel: (tab) => {
      set((state) => ({ open: true, tab: tab ?? state.tab }));
      // Re-check the model every time the panel opens, so a changed .env shows without a page reload.
      void api.aiHealth().then((h) => set({ offline: h.offline, mode: h.llm_mode })).catch(() => undefined);
    },
    closePanel: () => set({ open: false }),
    setTab: (tab) => set({ tab }),
    setNotice: (notice) => set({ notice }),
    init: async (workspaceId) => {
      if (get().workspaceId !== workspaceId) {
        set({ workspaceId, messages: [], conversationId: null, suggestions: empty, insights: null, report: "", reportSources: [], reportData: null, notice: null });
      }
      try {
        const health = await api.aiHealth();
        set({ enabled: health.enabled, offline: health.offline, mode: health.llm_mode });
        if (health.enabled) {
          const [suggestions, latest] = await Promise.all([
            api.suggestions(workspaceId),
            api.latestReport(workspaceId).catch(() => null),
          ]);
          set((state) => ({ suggestions, report: state.report || latest?.markdown || "", reportSources: state.reportSources.length ? state.reportSources : latest?.sources ?? [] }));
        }
      } catch {
        set({ enabled: false });
      }
    },
    refreshSuggestions: async () => {
      const id = get().workspaceId;
      if (!id) return;
      try {
        set({ suggestions: await api.suggestions(id) });
      } catch {
        /* AI optional */
      }
    },
    ask: async (message, nodeIds) => {
      const id = get().workspaceId;
      if (!id || !message.trim()) return;
      set((state) => ({ messages: [...state.messages, { id: nextId(), role: "user", text: message }] }));
      const result = await guard("ask", () => api.agent(id, message, get().conversationId, nodeIds));
      if (!result) {
        set((state) => ({
          messages: [...state.messages, { id: nextId(), role: "ai", text: state.notice ?? AI_DOWN, error: true }],
          notice: null,
        }));
        return;
      }
      applyAgent(result);
      set((state) => ({
        conversationId: result.conversation_id ?? state.conversationId,
        report: result.report ?? state.report,
        messages: [
          ...state.messages,
          {
            id: nextId(),
            role: "ai",
            text: result.answer || "Done.",
            citations: result.citations,
            agents: result.steps.map((step) => step.agent),
            tools: result.tools,
            planner: result.plan.planner,
            hasReport: Boolean(result.report),
            fallback: result.fallback,
          },
        ],
      }));
      if (result.changed) {
        await get().refreshSuggestions();
        await useWorkspace.getState().refresh();
      }
      function applyAgent(r: AgentResult) {
        if (r.suggestions && (r.suggestions.edges.length || r.suggestions.groups.length)) set({ suggestions: { edges: r.suggestions.edges, groups: r.suggestions.groups } });
      }
    },
    decide: async (id, accept) => {
      await guard("decide", async () => {
        if (accept) await api.acceptSuggestion(id);
        else await api.dismissSuggestion(id);
        await get().refreshSuggestions();
        await useWorkspace.getState().refresh();
      });
    },
    decideAll: async (accept) => {
      const ws = get().workspaceId;
      if (!ws) return;
      await guard("decide", async () => {
        if (accept) await api.acceptAll(ws);
        else await api.dismissAll(ws);
        await get().refreshSuggestions();
        await useWorkspace.getState().refresh();
      });
    },
    loadInsights: async () => {
      const ws = get().workspaceId;
      if (!ws) return;
      const insights = await guard("insights", () => api.insights(ws));
      if (insights) set({ insights });
    },
    generateReport: async (request) => {
      const ws = get().workspaceId;
      if (!ws) return;
      const result = await guard("report", () => api.agent(ws, request?.trim() ? `Generate a full research report. ${request.trim()}` : "Generate a full research report", get().conversationId));
      if (result?.report) set({ report: result.report, reportSources: result.report_sources ?? [], reportData: result.report_data ?? null, conversationId: result.conversation_id ?? get().conversationId });
    },
    findRelated: async (nodeId) => {
      const result = await guard("related", () => api.findRelated(nodeId));
      if (!result) return "";
      await get().refreshSuggestions();
      await useWorkspace.getState().refresh();
      if (result.suggestions.edges.length) get().openPanel("suggestions");
      return result.summary;
    },
  };
});
