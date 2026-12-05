import type {
  AgentActivity,
  AgentInfo,
  AgentTask,
  CreateExperimentPayload,
  Experiment,
  ExperimentComparison,
  ExperimentDebugResponse,
  ExperimentLogsResponse,
  ExperimentResultsResponse,
  ExperimentRun,
  GraphEdge,
  LayoutPayload,
  PageAnalysis,
  PageDraft,
  PageNode,
  ResearchGroup,
  ResearchMemoryItem,
  SearchHit,
  SessionInfo,
  Workspace,
  WorkspaceDetail,
} from "./types";

export const AI_DOWN = "AI service unavailable. Your research workspace is still fully available.";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let message = response.statusText || "Request failed";
    try {
      const body = await response.json();
      if (body.error === "ai_unavailable") message = body.message || AI_DOWN;
      else if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) {
        message = body.detail.map((item: { msg?: string }) => item.msg ?? "Invalid value").join(", ");
      }
    } catch {
      /* response had no JSON body */
    }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<{ ok: boolean; ai: boolean; version: string }>("/health"),
  workspaces: () => request<Workspace[]>("/workspaces"),
  createWorkspace: (body: { name: string; description?: string }) =>
    request<Workspace>("/workspaces", { method: "POST", body: JSON.stringify(body) }),
  sampleWorkspace: () => request<Workspace>("/sample-workspace", { method: "POST" }),
  workspace: (id: string) => request<WorkspaceDetail>(`/workspaces/${id}`),
  updateWorkspace: (id: string, body: Partial<Pick<Workspace, "name" | "description" | "notes" | "color">>) =>
    request<Workspace>(`/workspaces/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteWorkspace: (id: string) => request<void>(`/workspaces/${id}`, { method: "DELETE" }),
  addNode: (id: string, body: PageDraft) =>
    request<PageNode>(`/workspaces/${id}/nodes`, { method: "POST", body: JSON.stringify(body) }),
  updateNode: (id: string, body: Record<string, unknown>) =>
    request<PageNode>(`/nodes/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  keepNode: (id: string) => request<PageNode>(`/nodes/${id}/keep`, { method: "POST" }),
  moveNode: (id: string, workspace_id: string) =>
    request<PageNode>(`/nodes/${id}/move`, { method: "POST", body: JSON.stringify({ workspace_id }) }),
  addQuote: (id: string, text: string) => request<PageNode>(`/nodes/${id}/quotes`, { method: "POST", body: JSON.stringify({ text }) }),
  deleteQuote: (id: string, quoteId: string) => request<PageNode>(`/nodes/${id}/quotes/${quoteId}`, { method: "DELETE" }),
  refreshNode: (id: string) => request<PageNode>(`/nodes/${id}/refresh`, { method: "POST" }),
  duplicateNode: (id: string) => request<PageNode>(`/nodes/${id}/duplicate`, { method: "POST" }),
  deleteNode: (id: string) => request<void>(`/nodes/${id}`, { method: "DELETE" }),
  addEdge: (id: string, body: { source_id: string; target_id: string; relation: string; label: string }) =>
    request<GraphEdge>(`/workspaces/${id}/edges`, { method: "POST", body: JSON.stringify(body) }),
  updateEdge: (id: string, body: Record<string, unknown>) =>
    request<GraphEdge>(`/edges/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteEdge: (id: string) => request<void>(`/edges/${id}`, { method: "DELETE" }),
  addGroup: (
    id: string,
    body: {
      name: string;
      color: string;
      notes?: string;
      x: number;
      y: number;
      width: number;
      height: number;
      node_ids: string[];
    },
  ) => request<ResearchGroup>(`/workspaces/${id}/groups`, { method: "POST", body: JSON.stringify(body) }),
  updateGroup: (id: string, body: Record<string, unknown>) =>
    request<ResearchGroup>(`/groups/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  findBackground: (id: string, topic: string) =>
    request<ResearchGroup>(`/groups/${id}/background`, { method: "POST", body: JSON.stringify({ topic }) }),
  fillBackgrounds: (id: string) => request<{ added: number }>(`/workspaces/${id}/backgrounds`, { method: "POST" }),
  deleteGroup: (id: string) => request<void>(`/groups/${id}`, { method: "DELETE" }),
  layout: (id: string, body: LayoutPayload) =>
    request<{ ok: boolean }>(`/workspaces/${id}/layout`, { method: "POST", body: JSON.stringify(body) }),
  setTracking: (id: string, tracking_enabled: boolean) =>
    request<SessionInfo>(`/workspaces/${id}/session`, {
      method: "PATCH",
      body: JSON.stringify({ tracking_enabled }),
    }),
  search: (q: string) => request<SearchHit[]>(`/search?q=${encodeURIComponent(q)}`),
  aiHealth: () => request<{ enabled: boolean; llm_ok: boolean; llm_mode: string; offline: boolean }>("/ai/health"),
  privacy: (id: string, body: { ai_excluded?: boolean; block_domains?: string[] }) =>
    request<{ ai_excluded: boolean; block_domains: string[] }>(`/ai/workspaces/${id}/privacy`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  reindex: (id: string) => request<{ queued: number }>(`/ai/workspaces/${id}/reindex`, { method: "POST" }),
  agent: (id: string, message: string, conversationId: string | null, nodeIds?: string[]) =>
    request<AgentResult>(`/ai/workspaces/${id}/agent`, {
      method: "POST",
      body: JSON.stringify({ message, conversation_id: conversationId, node_ids: nodeIds }),
    }),
  suggestions: (id: string) => request<Suggestions>(`/ai/workspaces/${id}/suggestions`),
  acceptSuggestion: (id: string) => request<unknown>(`/ai/suggestions/${id}/accept`, { method: "POST" }),
  dismissSuggestion: (id: string) => request<unknown>(`/ai/suggestions/${id}/dismiss`, { method: "POST" }),
  acceptAll: (id: string) => request<{ accepted: number }>(`/ai/workspaces/${id}/suggestions/accept-all`, { method: "POST" }),
  dismissAll: (id: string) => request<{ dismissed: number }>(`/ai/workspaces/${id}/suggestions/dismiss-all`, { method: "POST" }),
  analyzePage: (id: string) => request<PageAnalysis>(`/ai/nodes/${id}/analyze?force=true`, { method: "POST" }),
  findRelated: (id: string) =>
    request<{ summary: string; suggestions: Suggestions }>(`/ai/nodes/${id}/related`, { method: "POST" }),
  generatePageNote: (id: string) => request<AiNote>(`/ai/nodes/${id}/notes/generate`, { method: "POST" }),
  generateGroupNote: (workspaceId: string, groupId: string) =>
    request<AiNote>(`/ai/workspaces/${workspaceId}/notes/generate`, { method: "POST", body: JSON.stringify({ group_id: groupId }) }),
  generateWorkspaceNote: (workspaceId: string, nodeIds?: string[]) =>
    request<AiNote>(`/ai/workspaces/${workspaceId}/notes/generate`, { method: "POST", body: JSON.stringify({ node_ids: nodeIds }) }),
  pageNotes: (id: string) => request<AiNote[]>(`/ai/nodes/${id}/notes`),
  workspaceNotes: (id: string) => request<AiNote[]>(`/ai/workspaces/${id}/notes`),
  editNote: (id: string, content: string) =>
    request<AiNote>(`/ai/notes/${id}`, { method: "PATCH", body: JSON.stringify({ content }) }),
  acceptNote: (id: string) => request<{ notes: string }>(`/ai/notes/${id}/accept`, { method: "POST" }),
  discardNote: (id: string) => request<void>(`/ai/notes/${id}`, { method: "DELETE" }),
  insights: (id: string) => request<InsightView>(`/ai/workspaces/${id}/insights`),
  latestReport: (id: string) => request<{ markdown: string; sources?: ReportSource[] }>(`/ai/workspaces/${id}/report/latest`),

  // Experiment Engine
  experiments: (workspaceId?: string) =>
    request<Experiment[]>(workspaceId ? `/experiments?workspace_id=${encodeURIComponent(workspaceId)}` : "/experiments"),
  experiment: (id: string) => request<Experiment>(`/experiments/${id}`),
  createExperiment: (body: CreateExperimentPayload) =>
    request<Experiment>("/experiments", { method: "POST", body: JSON.stringify(body) }),
  runExperiment: (id: string, paramsOverride?: Record<string, unknown>) =>
    request<ExperimentRun>(`/experiments/${id}/run`, {
      method: "POST",
      body: JSON.stringify(paramsOverride ? { params_override: paramsOverride } : {}),
    }),
  cancelExperiment: (id: string) =>
    request<ExperimentRun>(`/experiments/${id}/cancel`, { method: "POST", body: JSON.stringify({}) }),
  experimentLogs: (id: string) => request<ExperimentLogsResponse>(`/experiments/${id}/logs`),
  experimentResults: (id: string) => request<ExperimentResultsResponse>(`/experiments/${id}/results`),
  experimentDebug: (id: string) => request<ExperimentDebugResponse>(`/experiments/${id}/debug`),
  experimentCompare: (id: string) => request<ExperimentComparison>(`/experiments/${id}/compare`),
  rerunExperiment: (id: string, body: { title?: string; params?: Record<string, unknown>; auto_run?: boolean }) =>
    request<Experiment>(`/experiments/${id}/rerun`, { method: "POST", body: JSON.stringify(body) }),
  recoverExperiment: (id: string) =>
    request<{ fix: { id: string; applied: boolean }; run: ExperimentRun }>(`/experiments/${id}/recover`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  // Agent Orchestration & Research Memory
  agents: () => request<{ agents: AgentInfo[] }>("/agents"),
  agentTasks: (workspaceId?: string) =>
    request<AgentTask[]>(workspaceId ? `/agents/tasks?workspace_id=${encodeURIComponent(workspaceId)}` : "/agents/tasks"),
  agentTask: (id: string) => request<AgentTask>(`/agents/tasks/${id}`),
  createAgentTask: (body: { workspace_id: string; title: string; message?: string }) =>
    request<AgentTask>("/agents/tasks", { method: "POST", body: JSON.stringify(body) }),
  agentTaskAction: (
    id: string,
    action: "pause" | "resume" | "cancel" | "approve" | "reject" | "redirect",
    instruction?: string,
  ) =>
    request<AgentTask>(`/agents/tasks/${id}/${action}`, {
      method: "POST",
      body: JSON.stringify(instruction ? { instruction } : {}),
    }),
  agentActivity: (workspaceId?: string) =>
    request<AgentActivity[]>(
      workspaceId ? `/agents/activity?workspace_id=${encodeURIComponent(workspaceId)}` : "/agents/activity",
    ),
  researchMemory: (workspaceId?: string) =>
    request<ResearchMemoryItem[]>(
      workspaceId ? `/research-memory?workspace_id=${encodeURIComponent(workspaceId)}` : "/research-memory",
    ),
};

export type Citation = { n?: number; node_id?: string; title?: string; url?: string; snippet?: string };
export type EdgeSuggestion = {
  id: string;
  source_id: string;
  target_id: string;
  source_title: string;
  target_title: string;
  relation: string;
  reason: string | null;
  score?: number | null;
};
export type GroupSuggestion = { id: string; name: string; member_ids: string[]; member_titles: string[] };
export type Suggestions = { edges: EdgeSuggestion[]; groups: GroupSuggestion[] };
export type AgentResult = {
  plan: { planner: string; steps: { agent: string; reason: string }[] };
  steps: { agent: string; status: string; summary: string }[];
  answer: string;
  citations: Citation[];
  suggestions: (Suggestions & { topics?: unknown[] }) | null;
  report: string | null;
  report_data?: ReportData | null;
  fallback?: boolean;
  report_sources?: ReportSource[];
  analyses: { node_id: string; title: string; main_topic: string }[];
  tools: string[];
  changed: boolean;
  conversation_id: string | null;
};
export type InsightView = {
  metrics: { components: string[][]; hubs: string[]; isolated: string[]; bridge_nodes: string[] };
  narrative: { key_clusters: string[]; hub_sources: string[]; isolated_sources: string[]; potential_gaps: string[] };
};

export type AiNote = { id: string; node_id: string | null; group_id: string | null; content: string; origin: "ai" };

export async function downloadExport(id: string, format: "json" | "md" | "obsidian" | "bibtex" | "apa", name: string) {
  const response = await fetch(`/api/workspaces/${id}/export/${format}`);
  if (!response.ok) throw new Error("Export failed");
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "workspace";
  link.download = `${slug}${format === "obsidian" ? "-obsidian.zip" : format === "bibtex" ? ".bib" : format === "apa" ? "-apa.txt" : format === "md" ? ".md" : ".json"}`;
  link.click();
  URL.revokeObjectURL(url);
}

export type ReportSource = { n: number; node_id: string; title: string; url: string };
export type ReportData = {
  metric: string | null;
  entities: string[];
  series: { entity: string; value: number; unit: string; period?: string; quote: string; source: { title: string; url: string; node_id: string | null }; origin: "workspace" | "web" }[];
  missing: string[];
  note: string;
};
