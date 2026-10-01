import type {
  GraphEdge,
  LayoutPayload,
  PageDraft,
  PageNode,
  ResearchGroup,
  SearchHit,
  SessionInfo,
  Workspace,
  WorkspaceDetail,
} from "./types";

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
      if (body.error === "ai_unavailable") message = "AI is unavailable right now. The desk still works.";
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
  deleteGroup: (id: string) => request<void>(`/groups/${id}`, { method: "DELETE" }),
  layout: (id: string, body: LayoutPayload) =>
    request<{ ok: boolean }>(`/workspaces/${id}/layout`, { method: "POST", body: JSON.stringify(body) }),
  setTracking: (id: string, tracking_enabled: boolean) =>
    request<SessionInfo>(`/workspaces/${id}/session`, {
      method: "PATCH",
      body: JSON.stringify({ tracking_enabled }),
    }),
  search: (q: string) => request<SearchHit[]>(`/search?q=${encodeURIComponent(q)}`),
  aiHealth: () => request<{ enabled: boolean; llm_provider: string; embed_provider: string }>("/ai/health"),
  privacy: (id: string, body: { ai_excluded?: boolean; block_domains?: string[] }) =>
    request<{ ai_excluded: boolean; block_domains: string[] }>(`/ai/workspaces/${id}/privacy`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  reindex: (id: string) => request<{ queued: number }>(`/ai/workspaces/${id}/reindex`, { method: "POST" }),
  analyze: (id: string) => request<unknown>(`/ai/workspaces/${id}/analyze`, { method: "POST" }),
  suggestions: (id: string) => request<Suggestions>(`/ai/workspaces/${id}/suggestions`),
  acceptSuggestion: (id: string) => request<unknown>(`/ai/suggestions/${id}/accept`, { method: "POST" }),
  dismissSuggestion: (id: string) => request<unknown>(`/ai/suggestions/${id}/dismiss`, { method: "POST" }),
  generatePageNote: (id: string) => request<AiNote>(`/ai/nodes/${id}/notes/generate`, { method: "POST" }),
  pageNotes: (id: string) => request<AiNote[]>(`/ai/nodes/${id}/notes`),
  insights: (id: string) => request<InsightView>(`/ai/workspaces/${id}/insights`),
  conversations: (id: string) => request<{ id: string; title: string }[]>(`/ai/workspaces/${id}/conversations`),
};

export type AiNote = { id: string; node_id: string | null; content: string; created_at: string };
export type Suggestions = { edges: GraphEdge[]; groups: ResearchGroup[] };
export type InsightView = { metrics: Record<string, unknown>; narrative: string | Record<string, string[]> };

export async function downloadExport(id: string, format: "json" | "md", name: string) {
  const response = await fetch(`/api/workspaces/${id}/export/${format}`);
  if (!response.ok) throw new Error("Export failed");
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "workspace";
  link.download = `${slug}.${format === "md" ? "md" : "json"}`;
  link.click();
  URL.revokeObjectURL(url);
}
