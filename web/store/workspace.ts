import { create } from "zustand";
import { tidyLayout } from "@/lib/arrange";
import { api } from "@/lib/api";
import type {
  ActivityEvent,
  GraphEdge,
  LayoutPayload,
  PageDraft,
  PageNode,
  ResearchGroup,
  Selection,
  SessionInfo,
  ViewMode,
  Workspace,
} from "@/lib/types";

type UndoAction = { label: string; apply: () => Promise<void> };

type WorkspaceState = {
  workspace: Workspace | null;
  nodes: PageNode[];
  edges: GraphEdge[];
  groups: ResearchGroup[];
  session: SessionInfo | null;
  events: ActivityEvent[];
  loading: boolean;
  error: string | null;
  status: string | null;
  selection: Selection;
  view: ViewMode;
  selectMode: boolean;
  layoutTick: number;
  query: string;
  categoryFilter: string | null;
  kindFilter: string | null;
  setKindFilter: (kind: string | null) => void;
  focusGroupId: string | null;
  focusNodeId: string | null;
  focusTick: number;
  undo: UndoAction | null;
  setSelection: (selection: Selection) => void;
  setView: (view: ViewMode) => void;
  setSelectMode: (selectMode: boolean) => void;
  arrange: () => Promise<void>;
  setQuery: (query: string) => void;
  setCategoryFilter: (category: string | null) => void;
  setFocusGroup: (id: string | null) => void;
  focusOnNode: (id: string) => void;
  focusOnGroup: (id: string) => void;
  clearStatus: () => void;
  openWorkspace: (id: string) => Promise<void>;
  refresh: () => Promise<void>;
  updateWorkspace: (patch: Partial<Pick<Workspace, "name" | "description" | "notes" | "color">>) => Promise<void>;
  deleteWorkspace: () => Promise<void>;
  addPage: (draft: PageDraft) => Promise<PageNode | null>;
  updateNode: (id: string, patch: Record<string, unknown>) => Promise<void>;
  duplicateNode: (id: string) => Promise<void>;
  deleteNode: (id: string) => Promise<void>;
  addConnection: (sourceId: string, targetId: string) => Promise<void>;
  updateEdge: (id: string, patch: Record<string, unknown>) => Promise<void>;
  deleteEdge: (id: string) => Promise<void>;
  createGroup: (input: {
    name: string;
    color: string;
    nodeIds: string[];
    x: number;
    y: number;
    width: number;
    height: number;
  }) => Promise<void>;
  updateGroup: (id: string, patch: Record<string, unknown>) => Promise<void>;
  deleteGroup: (id: string) => Promise<void>;
  saveLayout: (layout: LayoutPayload) => Promise<void>;
  setTracking: (enabled: boolean) => Promise<void>;
  removeSelection: () => Promise<void>;
  runUndo: () => Promise<void>;
};

const emptySelection: Selection = { nodeIds: [], groupIds: [], edgeIds: [] };
let loadToken = 0;

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong";
}

function samePage(a: string, b: string) {
  const clean = (value: string) => {
    try {
      const url = new URL(value.includes("://") ? value : `https://${value}`);
      const host = url.hostname.replace(/^www\./, "").toLowerCase();
      const path = url.pathname.replace(/\/$/, "");
      return `${host}${path}${url.search}`;
    } catch {
      return value.trim().toLowerCase().replace(/\/$/, "");
    }
  };
  return clean(a) === clean(b);
}

export const useWorkspace = create<WorkspaceState>((set, get) => ({
  workspace: null,
  nodes: [],
  edges: [],
  groups: [],
  session: null,
  events: [],
  loading: false,
  error: null,
  status: null,
  selection: emptySelection,
  view: "graph",
  selectMode: false,
  layoutTick: 0,
  query: "",
  categoryFilter: null,
  kindFilter: null,
  setKindFilter: (kindFilter) => set({ kindFilter }),
  focusGroupId: null,
  focusNodeId: null,
  focusTick: 0,
  undo: null,
  setSelection: (selection) => set({ selection }),
  setView: (view) => set({ view, selectMode: view === "graph" ? get().selectMode : false }),
  setSelectMode: (selectMode) => set({ selectMode, view: "graph" }),
  arrange: async () => {
    const current = get().workspace;
    if (!current || get().nodes.length === 0) return;
    const layout = tidyLayout(get().nodes, get().groups);
    await get().saveLayout(layout);
    set((state) => ({
      layoutTick: state.layoutTick + 1,
      focusGroupId: null,
      view: "graph",
      status: "Map arranged",
    }));
  },
  setQuery: (query) => set({ query }),
  setCategoryFilter: (categoryFilter) => set({ categoryFilter }),
  setFocusGroup: (focusGroupId) => set({ focusGroupId, focusNodeId: null }),
  focusOnNode: (id) =>
    set((state) => ({
      view: "graph",
      focusGroupId: null,
      focusNodeId: id,
      focusTick: state.focusTick + 1,
      selection: { nodeIds: [id], groupIds: [], edgeIds: [] },
    })),
  focusOnGroup: (id) =>
    set((state) => ({
      view: "graph",
      focusGroupId: id,
      focusNodeId: id,
      focusTick: state.focusTick + 1,
      selection: { nodeIds: [], groupIds: [id], edgeIds: [] },
    })),
  clearStatus: () => set({ status: null, error: null }),
  openWorkspace: async (id) => {
    const token = ++loadToken;
    set({
      loading: true,
      error: null,
      status: null,
      selection: emptySelection,
      query: "",
      categoryFilter: null,
      focusGroupId: null,
      focusNodeId: null,
      undo: null,
    });
    try {
      const detail = await api.workspace(id);
      if (token !== loadToken) return;
      set({
        loading: false,
        workspace: detail.workspace,
        nodes: detail.nodes,
        edges: detail.edges,
        groups: detail.groups,
        session: detail.session,
        events: detail.events,
      });
    } catch (error) {
      if (token !== loadToken) return;
      set({ loading: false, error: messageOf(error), workspace: null, nodes: [], edges: [], groups: [] });
    }
  },
  refresh: async () => {
    const current = get().workspace;
    if (!current) return;
    try {
      const detail = await api.workspace(current.id);
      if (get().workspace?.id !== current.id) return;
      set((state) => ({
        workspace: detail.workspace,
        nodes: detail.nodes,
        edges: detail.edges,
        groups: detail.groups,
        session: detail.session,
        events: detail.events,
        selection: {
          nodeIds: state.selection.nodeIds.filter((id) => detail.nodes.some((node) => node.id === id)),
          groupIds: state.selection.groupIds.filter((id) => detail.groups.some((group) => group.id === id)),
          edgeIds: state.selection.edgeIds.filter((id) => detail.edges.some((edge) => edge.id === id)),
        },
      }));
    } catch {
      /* keep what is on screen */
    }
  },
  updateWorkspace: async (patch) => {
    const current = get().workspace;
    if (!current) return;
    try {
      const workspace = await api.updateWorkspace(current.id, patch);
      set({ workspace: { ...workspace, node_count: current.node_count }, error: null });
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  deleteWorkspace: async () => {
    const current = get().workspace;
    if (!current) return;
    await api.deleteWorkspace(current.id);
    set({ workspace: null, nodes: [], edges: [], groups: [], events: [], session: null });
  },
  addPage: async (draft) => {
    const current = get().workspace;
    if (!current) return null;
    const existing = get().nodes.find((node) => samePage(node.url, draft.url));
    if (existing) {
      get().focusOnNode(existing.id);
      set({ status: `“${existing.title}” is already in this map` });
      return existing;
    }
    try {
      const node = await api.addNode(current.id, draft);
      const event: ActivityEvent | null = get().session?.tracking_enabled
        ? {
            id: `local-${node.id}`,
            session_id: get().session?.id ?? "",
            type: "page_added",
            payload: { title: node.title, url: node.url },
            created_at: new Date().toISOString(),
          }
        : null;
      set((state) => ({
        nodes: [...state.nodes, node],
        workspace: state.workspace ? { ...state.workspace, node_count: state.workspace.node_count + 1 } : state.workspace,
        events: event ? [event, ...state.events].slice(0, 40) : state.events,
        error: null,
        status: `Added ${node.title}`,
      }));
      get().focusOnNode(node.id);
      return node;
    } catch (error) {
      set({ error: messageOf(error) });
      return null;
    }
  },
  updateNode: async (id, patch) => {
    const previous = get().nodes.find((node) => node.id === id);
    if (previous) {
      set((state) => ({
        nodes: state.nodes.map((node) => (node.id === id ? { ...node, ...patch, tags: (patch.tags as string[]) ?? node.tags } : node)),
      }));
    }
    try {
      const node = await api.updateNode(id, patch);
      set((state) => ({
        nodes: state.nodes.map((item) => (item.id === id ? node : item)),
        error: null,
      }));
    } catch (error) {
      if (previous) {
        set((state) => ({ nodes: state.nodes.map((item) => (item.id === id ? previous : item)) }));
      }
      set({ error: messageOf(error) });
    }
  },
  duplicateNode: async (id) => {
    const current = get().workspace;
    if (!current) return;
    try {
      const node = await api.duplicateNode(id);
      set((state) => ({
        nodes: [...state.nodes, node],
        workspace: state.workspace ? { ...state.workspace, node_count: state.workspace.node_count + 1 } : state.workspace,
        status: "Duplicated page",
        error: null,
      }));
      get().focusOnNode(node.id);
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  deleteNode: async (id) => {
    const node = get().nodes.find((item) => item.id === id);
    if (!node) return;
    const related = get().edges.filter((edge) => edge.source_id === id || edge.target_id === id);
    const workspaceId = node.workspace_id;
    try {
      await api.deleteNode(id);
      set((state) => ({
        nodes: state.nodes.filter((item) => item.id !== id),
        edges: state.edges.filter((edge) => edge.source_id !== id && edge.target_id !== id),
        selection: {
          nodeIds: state.selection.nodeIds.filter((item) => item !== id),
          groupIds: state.selection.groupIds,
          edgeIds: state.selection.edgeIds.filter((edgeId) => !related.some((edge) => edge.id === edgeId)),
        },
        workspace: state.workspace ? { ...state.workspace, node_count: Math.max(0, state.workspace.node_count - 1) } : state.workspace,
        status: `Removed ${node.title}`,
        undo: {
          label: `Removed ${node.title}`,
          apply: async () => {
            const created = await api.addNode(workspaceId, {
              title: node.title,
              url: node.url,
              favicon: node.favicon,
              preview: node.preview,
              category: node.category,
              tags: node.tags,
              notes: node.notes,
              x: node.x,
              y: node.y,
              group_id: node.group_id,
            });
            for (const edge of related) {
              const source = edge.source_id === id ? created.id : edge.source_id;
              const target = edge.target_id === id ? created.id : edge.target_id;
              const sourceAlive = source === created.id || get().nodes.some((item) => item.id === source);
              const targetAlive = target === created.id || get().nodes.some((item) => item.id === target);
              if (!sourceAlive || !targetAlive) continue;
              try {
                await api.addEdge(workspaceId, {
                  source_id: source,
                  target_id: target,
                  relation: edge.relation,
                  label: edge.label,
                });
              } catch {
                /* the connection may already exist */
              }
            }
            const detail = await api.workspace(workspaceId);
            set({
              nodes: detail.nodes,
              edges: detail.edges,
              groups: detail.groups,
              events: detail.events,
              workspace: detail.workspace,
              undo: null,
              status: `Restored ${node.title}`,
            });
            get().focusOnNode(created.id);
          },
        },
      }));
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  addConnection: async (sourceId, targetId) => {
    const current = get().workspace;
    if (!current || sourceId === targetId) return;
    if (get().edges.some((edge) => edge.source_id === sourceId && edge.target_id === targetId)) {
      set({ status: "Those pages are already connected" });
      return;
    }
    try {
      const edge = await api.addEdge(current.id, {
        source_id: sourceId,
        target_id: targetId,
        relation: "related",
        label: "",
      });
      set((state) => ({ edges: [...state.edges, edge], error: null, status: "Connection added" }));
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  updateEdge: async (id, patch) => {
    try {
      const edge = await api.updateEdge(id, patch);
      set((state) => ({
        edges: state.edges.map((item) => (item.id === id ? edge : item)),
        error: null,
      }));
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  deleteEdge: async (id) => {
    const edge = get().edges.find((item) => item.id === id);
    const workspaceId = get().workspace?.id;
    if (!edge || !workspaceId) return;
    try {
      await api.deleteEdge(id);
      set((state) => ({
        edges: state.edges.filter((item) => item.id !== id),
        selection: { ...state.selection, edgeIds: state.selection.edgeIds.filter((item) => item !== id) },
        status: "Connection removed",
        undo: {
          label: "Connection removed",
          apply: async () => {
            const restored = await api.addEdge(workspaceId, {
              source_id: edge.source_id,
              target_id: edge.target_id,
              relation: edge.relation,
              label: edge.label,
            });
            set((state) => ({ edges: [...state.edges, restored], undo: null, status: "Connection restored" }));
          },
        },
      }));
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  createGroup: async (input) => {
    const current = get().workspace;
    if (!current) return;
    try {
      const group = await api.addGroup(current.id, {
        name: input.name,
        color: input.color,
        x: input.x,
        y: input.y,
        width: input.width,
        height: input.height,
        node_ids: input.nodeIds,
      });
      set((state) => ({
        groups: [...state.groups, group],
        nodes: state.nodes.map((node) => (input.nodeIds.includes(node.id) ? { ...node, group_id: group.id } : node)),
        error: null,
        status: `Grouped as ${group.name}`,
      }));
      get().focusOnGroup(group.id);
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  updateGroup: async (id, patch) => {
    try {
      const group = await api.updateGroup(id, patch);
      set((state) => ({
        groups: state.groups.map((item) => (item.id === id ? group : item)),
        error: null,
      }));
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  deleteGroup: async (id) => {
    const group = get().groups.find((item) => item.id === id);
    const members = get().nodes.filter((node) => node.group_id === id);
    const workspaceId = get().workspace?.id;
    if (!group || !workspaceId) return;
    try {
      await api.deleteGroup(id);
      set((state) => ({
        groups: state.groups.filter((item) => item.id !== id),
        nodes: state.nodes.map((node) => (node.group_id === id ? { ...node, group_id: null } : node)),
        focusGroupId: state.focusGroupId === id ? null : state.focusGroupId,
        selection: { ...state.selection, groupIds: state.selection.groupIds.filter((item) => item !== id) },
        status: `Removed group ${group.name}`,
        undo: {
          label: `Removed group ${group.name}`,
          apply: async () => {
            const restored = await api.addGroup(workspaceId, {
              name: group.name,
              color: group.color,
              notes: group.notes,
              x: group.x,
              y: group.y,
              width: group.width,
              height: group.height,
              node_ids: members.map((node) => node.id).filter((nodeId) => get().nodes.some((node) => node.id === nodeId)),
            });
            if (group.notes) await api.updateGroup(restored.id, { notes: group.notes });
            const detail = await api.workspace(workspaceId);
            set({
              nodes: detail.nodes,
              edges: detail.edges,
              groups: detail.groups,
              undo: null,
              status: `Restored ${group.name}`,
            });
          },
        },
      }));
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  saveLayout: async (layout) => {
    const current = get().workspace;
    if (!current) return;
    set((state) => ({
      nodes: state.nodes.map((node) => {
        const next = layout.nodes.find((item) => item.id === node.id);
        if (!next) return node;
        return { ...node, x: next.x, y: next.y, group_id: next.update_group ? next.group_id : node.group_id };
      }),
      groups: state.groups.map((group) => {
        const next = layout.groups.find((item) => item.id === group.id);
        return next ? { ...group, ...next } : group;
      }),
    }));
    try {
      await api.layout(current.id, layout);
    } catch (error) {
      set({ error: messageOf(error) });
      await get().openWorkspace(current.id);
    }
  },
  setTracking: async (enabled) => {
    const current = get().workspace;
    if (!current) return;
    try {
      const session = await api.setTracking(current.id, enabled);
      const detail = await api.workspace(current.id);
      set({ session, events: detail.events, status: enabled ? "Tracking resumed" : "Tracking paused" });
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
  removeSelection: async () => {
    const { selection, edges, nodes, groups } = get();
    const edgeIds = [...selection.edgeIds];
    const nodeIds = [...selection.nodeIds];
    const groupIds = [...selection.groupIds];
    if (edgeIds.length + nodeIds.length + groupIds.length > 1) {
      const pageCount = nodeIds.length;
      const groupCount = groupIds.length;
      const parts = [
        pageCount ? `${pageCount} page${pageCount === 1 ? "" : "s"}` : "",
        edgeIds.length ? `${edgeIds.length} connection${edgeIds.length === 1 ? "" : "s"}` : "",
        groupCount ? `${groupCount} group${groupCount === 1 ? "" : "s"}` : "",
      ].filter(Boolean);
      if (!window.confirm(`Remove ${parts.join(", ")}?`)) return;
    }
    for (const id of edgeIds) {
      if (get().edges.some((edge) => edge.id === id)) await get().deleteEdge(id);
    }
    for (const id of nodeIds) {
      if (get().nodes.some((node) => node.id === id)) await get().deleteNode(id);
    }
    for (const id of groupIds) {
      if (get().groups.some((group) => group.id === id)) await get().deleteGroup(id);
    }
    void edges;
    void nodes;
    void groups;
  },
  runUndo: async () => {
    const action = get().undo;
    if (!action) return;
    set({ undo: null, status: "Restoring…" });
    try {
      await action.apply();
    } catch (error) {
      set({ error: messageOf(error) });
    }
  },
}));
