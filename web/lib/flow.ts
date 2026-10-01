import { MarkerType, type Edge, type Node } from "@xyflow/react";
import { categoryMeta, relationColor, relationLabel } from "./categories";
import { kindStat } from "./kinds";
import { credLine } from "@/components/SourceInfo";
import { pageMatches } from "./search";
import type { GraphEdge, PageNode, ResearchGroup } from "./types";

export type PageFlowData = {
  title: string;
  url: string;
  domain: string;
  favicon: string;
  preview: string;
  notes: string;
  tags: string[];
  category: string;
  color: string;
  kind: string;
  stat: string;
  cred: string;
  quotes: number;
  lastQuote: string;
  thumbnail: string;
  partial: boolean;
  offTopic: boolean;
  dimmed: boolean;
};

export type GroupFlowData = {
  name: string;
  color: string;
  notes: string;
  bgUrl: string;
  width: number;
  height: number;
  onResize?: (id: string, x: number, y: number, width: number, height: number) => void;
};

function sizeOf(node: Node, key: "width" | "height", fallback: number) {
  const measured = node.measured?.[key];
  if (typeof measured === "number" && measured > 0) return measured;
  const styled = node.style?.[key];
  if (typeof styled === "number") return styled;
  if (typeof styled === "string") {
    const parsed = Number.parseFloat(styled);
    if (!Number.isNaN(parsed)) return parsed;
  }
  const fromData = (node.data as { width?: number; height?: number } | undefined)?.[key];
  if (typeof fromData === "number") return fromData;
  return fallback;
}

export function buildFlowNodes(
  pages: PageNode[],
  groups: ResearchGroup[],
  focusGroupId: string | null,
  onResize: GroupFlowData["onResize"],
  query: string,
  category: string | null,
  kind: string | null = null,
): Node[] {
  const placed = groups.filter((group) => group.status !== "suggested" && group.status !== "dismissed");
  const visibleGroups = focusGroupId ? placed.filter((group) => group.id === focusGroupId) : placed;
  const visibleIds = new Set(visibleGroups.map((group) => group.id));
  const visiblePages = focusGroupId ? pages.filter((page) => page.group_id === focusGroupId) : pages;

  const groupNodes: Node[] = visibleGroups.map((group) => ({
    id: group.id,
    type: "cluster",
    position: { x: group.x, y: group.y },
    style: { width: group.width, height: group.height },
    data: {
      name: group.name,
      color: group.color,
      notes: group.notes,
      bgUrl: group.background?.enabled && group.background.url ? group.background.url : "",
      width: group.width,
      height: group.height,
      onResize,
    } satisfies GroupFlowData,
    selectable: true,
    draggable: true,
    connectable: false,
    zIndex: 0,
  }));

  const pageNodes: Node[] = visiblePages.map((page) => {
    const group = page.group_id ? groups.find((item) => item.id === page.group_id) : undefined;
    const inside = Boolean(group && visibleIds.has(group.id));
    const groupName = group?.name ?? "";
    return {
      id: page.id,
      type: "page",
      position: inside ? { x: page.x - group!.x, y: page.y - group!.y } : { x: page.x, y: page.y },
      parentId: inside ? group!.id : undefined,
      extent: inside ? "parent" : undefined,
      expandParent: false,
      zIndex: 1,
      data: {
        title: page.title,
        url: page.url,
        domain: page.domain,
        favicon: page.favicon,
        preview: page.preview,
        notes: page.notes,
        tags: page.tags,
        category: page.category,
        color: categoryMeta(page.category).color,
        kind: page.kind ?? "webpage",
        stat: kindStat(page),
        cred: credLine(page),
        quotes: (page.quotes ?? []).filter((q) => q.kind === "quote").length,
        lastQuote: (page.quotes ?? []).filter((q) => q.kind === "quote").slice(-1)[0]?.text ?? "",
        thumbnail: typeof page.meta?.thumbnail === "string" ? page.meta.thumbnail : "",
        partial: page.meta?.status === "partial",
        offTopic: page.relevance?.status === "off_topic",
        dimmed: !pageMatches(page, query, category, groupName, kind),
      } satisfies PageFlowData,
    };
  });

  return [...groupNodes, ...pageNodes];
}

export function buildFlowEdges(edges: GraphEdge[], visibleNodeIds: Set<string>): Edge[] {
  return edges
    .filter((edge) => edge.status !== "dismissed" && visibleNodeIds.has(edge.source_id) && visibleNodeIds.has(edge.target_id))
    .map((edge) => ({
      id: edge.id,
      source: edge.source_id,
      target: edge.target_id,
      type: "research",
      data: { text: edge.label.trim() || (edge.status === "suggested" ? edge.reason || "Suggested" : relationLabel(edge.relation)) },
      markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: relationColor(edge.relation) },
      style: {
        stroke: edge.status === "suggested" ? "#526b12" : relationColor(edge.relation),
        strokeWidth: edge.status === "suggested" ? 1.4 : 1.7,
        strokeDasharray: edge.status === "suggested" ? "6 5" : undefined,
      },
    }));
}

export function readLayout(nodes: Node[]) {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const groups: { id: string; x: number; y: number; width: number; height: number }[] = [];
  const pages: { id: string; x: number; y: number; group_id: string | null; update_group: boolean }[] = [];

  for (const node of nodes) {
    if (node.type === "cluster") {
      groups.push({
        id: node.id,
        x: node.position.x,
        y: node.position.y,
        width: sizeOf(node, "width", 480),
        height: sizeOf(node, "height", 320),
      });
      continue;
    }
    if (node.type !== "page") continue;
    let x = node.position.x;
    let y = node.position.y;
    if (node.parentId) {
      const parent = byId.get(node.parentId);
      if (parent) {
        x += parent.position.x;
        y += parent.position.y;
      }
    }
    pages.push({
      id: node.id,
      x,
      y,
      group_id: node.parentId ?? null,
      update_group: true,
    });
  }

  return { nodes: pages, groups };
}
