export const CATEGORIES = [
  { id: "important", label: "Important", color: "#e2b15a" },
  { id: "reference", label: "Reference", color: "#7eb6d6" },
  { id: "background", label: "Background", color: "#b7b1a4" },
  { id: "paper", label: "Research Paper", color: "#c7a0e0" },
  { id: "documentation", label: "Documentation", color: "#7dcaa5" },
  { id: "question", label: "Question", color: "#e08b9a" },
  { id: "to-read", label: "To Read", color: "#e09a62" },
] as const;

export const RELATIONS = [
  { id: "related", label: "Related" },
  { id: "reference", label: "Reference" },
  { id: "parent", label: "Parent" },
  { id: "child", label: "Child" },
  { id: "supports", label: "Supports" },
  { id: "custom", label: "Custom" },
] as const;

export const GROUP_COLORS = ["#243028", "#2a2438", "#382a22", "#1e2c33", "#33242c"];

export function categoryMeta(id: string) {
  return CATEGORIES.find((item) => item.id === id) ?? CATEGORIES[1];
}

export function relationLabel(id: string) {
  return RELATIONS.find((item) => item.id === id)?.label ?? id;
}

export const RELATION_COLORS: Record<string, string> = {
  related: "#d7d1c2",
  reference: "#7eb6d6",
  parent: "#c7a0e0",
  child: "#e2b15a",
  supports: "#7dcaa5",
  custom: "#e09a62",
};

export function relationColor(id: string) {
  return RELATION_COLORS[id] ?? RELATION_COLORS.related;
}

export const EVENT_LABELS: Record<string, string> = {
  page_added: "Page added",
  page_removed: "Page removed",
  tracking_paused: "Tracking paused",
  tracking_resumed: "Tracking resumed",
  exported: "Exported",
};
