import { create } from "zustand";
import { api } from "@/lib/api";
import type { AgentActivity, AgentInfo, AgentTask, ResearchMemoryItem } from "@/lib/types";
import { useWorkspace } from "./workspace";

export type AgentsTab = "tasks" | "activity" | "memory";

type AgentsState = {
  workspaceId: string | null;
  open: boolean;
  tab: AgentsTab;
  agents: AgentInfo[];
  tasks: AgentTask[];
  activity: AgentActivity[];
  memory: ResearchMemoryItem[];
  busy: string | null;
  error: string | null;
  openPanel: (tab?: AgentsTab) => void;
  closePanel: () => void;
  setTab: (tab: AgentsTab) => void;
  setError: (error: string | null) => void;
  init: (workspaceId: string) => Promise<void>;
  refresh: (workspaceId?: string) => Promise<void>;
  createTask: (workspaceId: string, title: string, message?: string) => Promise<AgentTask | null>;
  performAction: (
    taskId: string,
    action: "pause" | "resume" | "cancel" | "approve" | "reject" | "redirect",
    instruction?: string,
  ) => Promise<void>;
};

function errorText(err: unknown) {
  return err instanceof Error && err.message ? err.message : "Agent request failed";
}

export const useAgents = create<AgentsState>((set, get) => ({
  workspaceId: null,
  open: false,
  tab: "tasks",
  agents: [],
  tasks: [],
  activity: [],
  memory: [],
  busy: null,
  error: null,
  openPanel: (tab) => {
    set((state) => ({ open: true, tab: tab ?? state.tab }));
    const wid = get().workspaceId ?? useWorkspace.getState().workspace?.id;
    if (wid) void get().refresh(wid);
  },
  closePanel: () => set({ open: false }),
  setTab: (tab) => set({ tab }),
  setError: (error) => set({ error }),
  init: async (workspaceId) => {
    set({ workspaceId, agents: [], tasks: [], activity: [], memory: [], error: null });
    await get().refresh(workspaceId);
  },
  refresh: async (workspaceId) => {
    const wid = workspaceId ?? get().workspaceId;
    if (!wid) return;
    try {
      const [agentsRes, tasksRes, activityRes, memoryRes] = await Promise.all([
        api.agents(),
        api.agentTasks(wid),
        api.agentActivity(wid),
        api.researchMemory(wid),
      ]);
      set({
        agents: agentsRes.agents ?? [],
        tasks: tasksRes ?? [],
        activity: activityRes ?? [],
        memory: memoryRes ?? [],
        error: null,
      });
    } catch (err) {
      set({ error: errorText(err) });
    }
  },
  createTask: async (workspaceId, title, message) => {
    set({ busy: "create", error: null });
    try {
      const task = await api.createAgentTask({ workspace_id: workspaceId, title, message });
      await get().refresh(workspaceId);
      set({ busy: null });
      return task;
    } catch (err) {
      set({ busy: null, error: errorText(err) });
      return null;
    }
  },
  performAction: async (taskId, action, instruction) => {
    set({ busy: taskId, error: null });
    try {
      const updated = await api.agentTaskAction(taskId, action, instruction);
      set((state) => ({
        tasks: state.tasks.map((t) => (t.id === taskId ? updated : t)),
      }));
      await get().refresh();
      set({ busy: null });
    } catch (err) {
      set({ busy: null, error: errorText(err) });
    }
  },
}));
