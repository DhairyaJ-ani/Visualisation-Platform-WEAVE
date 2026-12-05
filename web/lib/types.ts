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

export type ExperimentDatasetRef = {
  name: string;
  format: string;
  inline_content?: string;
  url?: string;
};

export type ExperimentArtifact = {
  id: string;
  run_id: string;
  experiment_id: string;
  name: string;
  rel_path: string;
  kind: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  download_url: string;
  created_at: string;
};

export type ExperimentResultTable = {
  name: string;
  columns: string[];
  rows: string[][];
};

export type ExperimentResult = {
  id: string;
  run_id: string;
  experiment_id: string;
  summary: string;
  metrics: Record<string, number | string>;
  tables: ExperimentResultTable[];
  graph_node_id: string | null;
  created_at: string;
};

export type ExperimentRun = {
  id: string;
  experiment_id: string;
  parent_run_id: string | null;
  run_number: number;
  status: string;
  sandbox_mode: string;
  isolation_details?: Record<string, unknown>;
  command: string;
  params: Record<string, unknown>;
  env_snapshot?: Record<string, unknown>;
  safety_report?: { blocked: boolean; requires_approval: boolean; findings: unknown[] };
  approval_required?: boolean;
  approval_reason?: string;
  approved_by?: string | null;
  approved_at?: string | null;
  exit_code: number | null;
  duration_ms: number | null;
  error_report: Record<string, unknown> | string | null;
  error_graph_node_id?: string | null;
  result: ExperimentResult | null;
  artifacts: ExperimentArtifact[];
  fixes: unknown[];
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
};

export type ExperimentChildSummary = {
  id: string;
  title: string;
  status: string;
};

export type Experiment = {
  id: string;
  workspace_id: string;
  parent_experiment_id: string | null;
  title: string;
  description: string;
  source_type: string;
  source_node_ids: string[];
  dataset_refs: ExperimentDatasetRef[];
  files: Record<string, string>;
  entry_command: string;
  env_config: Record<string, unknown>;
  dependencies: string[];
  params: Record<string, unknown>;
  status: string;
  graph_node_id: string | null;
  what_if_children: ExperimentChildSummary[];
  latest_run: ExperimentRun | null;
  runs?: ExperimentRun[];
  created_at: string;
  updated_at: string;
  completed_at: string | null;
};

export type ExperimentLogEntry = {
  ts: string;
  stream: string;
  line: string;
};

export type ExperimentLogsResponse = {
  experiment_id: string;
  run_id: string | null;
  status: string;
  entries: ExperimentLogEntry[];
  total: number;
  offset: number;
  has_more: boolean;
};

export type ExperimentComparison = {
  original: { title: string; status: string; params: Record<string, unknown>; metrics: Record<string, unknown> };
  rerun: { title: string; status: string; params: Record<string, unknown>; metrics: Record<string, unknown> };
  param_diffs: { param: string; original: unknown; rerun: unknown }[];
  metric_diffs: { metric: string; original: unknown; rerun: unknown; delta: number | null; pct_change: number | null }[];
};

export type ExperimentResultsResponse = {
  experiment_id: string;
  run_id: string | null;
  run_number: number;
  status: string;
  duration_ms: number | null;
  result: ExperimentResult | null;
  artifacts: ExperimentArtifact[];
  comparison: ExperimentComparison | null;
};

export type ExperimentDebugResponse = {
  experiment_id: string;
  run_id: string | null;
  status: string;
  sandbox_mode: string;
  exit_code: number | null;
  error_report: Record<string, unknown> | string | null;
  fixes: unknown[];
  stderr_tail: string[];
};

export type CreateExperimentPayload = {
  workspace_id: string;
  title: string;
  description?: string;
  source_type?: string;
  source_node_ids?: string[];
  dataset_refs?: ExperimentDatasetRef[];
  files?: Record<string, string>;
  entry_command?: string;
  env_config?: Record<string, unknown>;
  dependencies?: string[];
  params?: Record<string, unknown>;
};

export type AgentInfo = {
  name: string;
  status: string;
};

export type AgentTask = {
  id: string;
  workspace_id: string;
  title: string;
  assigned_agent: string;
  status: string;
  progress: number;
  requires_approval: boolean;
  proposed_action?: string;
  created_at: string;
  updated_at: string;
};

export type AgentActivity = {
  id: string;
  workspace_id: string;
  task_id: string;
  agent: string;
  status: string;
  message: string;
  created_at: string;
};

export type ResearchMemoryItem = {
  id: string;
  workspace_id: string;
  kind: string;
  verified: boolean;
  title: string;
  detail: string;
  tags: string[];
  created_at: string;
};
