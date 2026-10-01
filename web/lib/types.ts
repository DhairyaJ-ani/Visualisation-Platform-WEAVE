export type Workspace = {
  id: string;
  name: string;
  description: string;
  notes: string;
  color: string;
  created_at: string;
  updated_at: string;
  node_count: number;
  edge_count?: number;
  group_count?: number;
};

export type PageNode = {
  id: string;
  workspace_id: string;
  group_id: string | null;
  title: string;
  url: string;
  domain: string;
  favicon: string;
  preview: string;
  category: string;
  tags: string[];
  notes: string;
  ai_status?: string;
  has_content?: boolean;
  kind?: string;
  quotes?: { id: string; kind: "quote" | "moment"; text: string; link: string; t?: number }[];
  relevance?: { status: string; score?: number; reason?: string; shared_terms?: string[]; shared_entities?: string[]; method?: string } | null;
  meta?: Record<string, unknown> | null;
  analysis?: PageAnalysis | null;
  x: number;
  y: number;
  created_at: string;
  updated_at: string;
};

export type GraphEdge = {
  id: string;
  workspace_id: string;
  source_id: string;
  target_id: string;
  relation: string;
  label: string;
  origin?: string;
  status?: string;
  reason?: string | null;
  score?: number | null;
  created_at: string;
  updated_at: string;
};

export type ResearchGroup = {
  id: string;
  workspace_id: string;
  name: string;
  color: string;
  notes: string;
  x: number;
  y: number;
  width: number;
  height: number;
  origin?: string;
  status?: string;
  member_ids?: string[];
  background?: { enabled: boolean; topic: string; url: string | null; credit: { title?: string; creator?: string; license?: string; page?: string; source?: string } | null };
  created_at: string;
  updated_at: string;
};

export type SessionInfo = {
  id: string;
  workspace_id: string;
  tracking_enabled: boolean;
  created_at: string;
  updated_at: string;
};

export type ActivityEvent = {
  id: string;
  session_id: string;
  type: string;
  payload: Record<string, string | boolean | undefined>;
  created_at: string;
};

export type SearchHit = {
  kind: "workspace" | "node" | "group";
  id: string;
  workspace_id: string;
  title: string;
  subtitle: string;
};

export type WorkspaceDetail = {
  workspace: Workspace;
  nodes: PageNode[];
  edges: GraphEdge[];
  groups: ResearchGroup[];
  session: SessionInfo;
  events: ActivityEvent[];
};

export type Selection = {
  nodeIds: string[];
  groupIds: string[];
  edgeIds: string[];
};

export type ViewMode = "graph" | "3d" | "list" | "grid";

export type PageDraft = {
  title?: string;
  url: string;
  favicon?: string;
  preview?: string;
  category?: string;
  tags?: string[];
  notes?: string;
  x?: number;
  y?: number;
  group_id?: string | null;
};

export type LayoutPayload = {
  nodes: { id: string; x: number; y: number; group_id: string | null; update_group: boolean }[];
  groups: { id: string; x: number; y: number; width: number; height: number }[];
};

export type PageAnalysis = {
  main_topic: string;
  keywords: string[];
  page_type: string;
  summary: string;
  concepts: string[];
  entities: string[];
  origin?: string;
};
