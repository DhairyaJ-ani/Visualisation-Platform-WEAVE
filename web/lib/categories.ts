export const CATEGORIES = [
  { id: "important", label: "Important", color: "#b7791f" },
  { id: "reference", label: "Reference", color: "#2b7bb9" },
  { id: "background", label: "Background", color: "#6b7280" },
  { id: "paper", label: "Research Paper", color: "#7c3aed" },
  { id: "documentation", label: "Documentation", color: "#15803d" },
  { id: "question", label: "Question", color: "#be185d" },
  { id: "to-read", label: "To Read", color: "#c2410c" },
  { id: "dataset", label: "Dataset", color: "#0f766e" },
  { id: "notebook", label: "Notebook", color: "#4338ca" },
  { id: "note", label: "Note", color: "#526b12" },
  { id: "experiment", label: "Experiment", color: "#15803d" },
  { id: "result", label: "Result", color: "#b7791f" },
  { id: "error", label: "Error / Fix", color: "#a65322" },
  { id: "ai-insight", label: "AI Insight", color: "#7c3aed" },
] as const;

export const RELATIONS = [
  { id: "related", label: "Related" },
  { id: "reference", label: "Reference" },
  { id: "parent", label: "Parent" },
  { id: "child", label: "Child" },
  { id: "supports", label: "Supports" },
  { id: "custom", label: "Custom" },
] as const;

export const GROUP_COLORS = ["#e8f0fe", "#efe9fb", "#fdeee3", "#e3f4f1", "#fbe9ef"];

const LEGACY_GROUP_COLORS: Record<string, string> = {
  "#243028": "#e8f0fe",
  "#2a2438": "#efe9fb",
  "#382a22": "#fdeee3",
  "#1e2c33": "#e3f4f1",
  "#33242c": "#fbe9ef",
};

/** Groups saved under the old dark theme keep their identity but render as the matching light tint. */
export function lightGroupColor(color: string) {
  return LEGACY_GROUP_COLORS[color?.toLowerCase()] ?? color;
}

export function categoryMeta(id: string) {
  return CATEGORIES.find((item) => item.id === id) ?? CATEGORIES[1];
}

export function relationLabel(id: string) {
  return RELATIONS.find((item) => item.id === id)?.label ?? id;
}

export const RELATION_COLORS: Record<string, string> = {
  related: "#8a94a6",
  reference: "#2b7bb9",
  parent: "#7c3aed",
  child: "#b7791f",
  supports: "#15803d",
  custom: "#c2410c",
};

export function relationColor(id: string) {
  return RELATION_COLORS[id] ?? RELATION_COLORS.related;
}

export const EVENT_LABELS: Record<string, string> = {
  page_added: "Page added",
  page_updated: "Page updated",
  page_removed: "Page removed",
  tracking_paused: "Tracking paused",
  tracking_resumed: "Tracking resumed",
  exported: "Exported",
};
