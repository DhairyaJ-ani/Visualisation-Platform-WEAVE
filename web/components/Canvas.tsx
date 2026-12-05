"use client";

import { useCallback, useEffect, useMemo, useRef } from "react";
import {
  Background,
  BackgroundVariant,
  ConnectionMode,
  Controls,
  MiniMap,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Connection,
  type Edge,
  type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { CATEGORIES, categoryMeta } from "@/lib/categories";
import { buildFlowEdges, buildFlowNodes, readLayout } from "@/lib/flow";
import { useWorkspace } from "@/store/workspace";
import { GroupNode } from "./GroupNode";
import { PageNode } from "./PageNode";
import { ResearchEdge } from "./ResearchEdge";
import { placeLabels, routeEdges, type Rect } from "@/lib/labels";

const nodeTypes = { page: PageNode, cluster: GroupNode };
const edgeTypes = { research: ResearchEdge };

function FlowCanvas() {
  const pages = useWorkspace((state) => state.nodes);
  const graphEdges = useWorkspace((state) => state.edges);
  const groups = useWorkspace((state) => state.groups);
  const focusGroupId = useWorkspace((state) => state.focusGroupId);
  const focusNodeId = useWorkspace((state) => state.focusNodeId);
  const focusTick = useWorkspace((state) => state.focusTick);
  const query = useWorkspace((state) => state.query);
  const categoryFilter = useWorkspace((state) => state.categoryFilter);
  const kindFilter = useWorkspace((state) => state.kindFilter);
  const workspaceId = useWorkspace((state) => state.workspace?.id);
  const setSelection = useWorkspace((state) => state.setSelection);
  const addConnection = useWorkspace((state) => state.addConnection);
  const updateEdge = useWorkspace((state) => state.updateEdge);
  const saveLayout = useWorkspace((state) => state.saveLayout);
  const selectMode = useWorkspace((state) => state.selectMode);
  const layoutTick = useWorkspace((state) => state.layoutTick);
  const { fitView, getNodes } = useReactFlow();
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const fitted = useRef<string | null>(null);
  const tickRef = useRef(0);
  const saveLock = useRef(false);

  const persistRef = useRef<() => Promise<void>>(async () => undefined);
  persistRef.current = async () => {
    if (saveLock.current || !workspaceId) return;
    saveLock.current = true;
    try {
      const layout = readLayout(getNodes());
      if (layout.nodes.length === 0 && layout.groups.length === 0) return;
      await saveLayout(layout);
    } finally {
      saveLock.current = false;
    }
  };

  const onResize = useCallback((id: string, x: number, y: number, width: number, height: number) => {
    setNodes((current) =>
      current.map((node) => {
        if (node.id !== id) return node;
        return {
          ...node,
          position: { x, y },
          style: { ...node.style, width, height },
          data: { ...node.data, width, height },
        };
      }),
    );
    window.setTimeout(() => {
      void persistRef.current();
    }, 30);
  }, [setNodes]);

  const structureKey = JSON.stringify({
    focusGroupId,
    query,
    categoryFilter,
    kindFilter,
    pages: pages.map((page) => [
      page.id,
      page.x,
      page.y,
      page.group_id,
      page.title,
      page.notes,
      page.preview,
      page.category,
      page.tags,
      page.favicon,
      page.url,
      page.domain,
      page.kind,
      page.meta?.status,
    ]),
    groups: groups.map((group) => [group.id, group.x, group.y, group.width, group.height, group.name, group.color, group.notes, group.background?.enabled, group.background?.url]),
    edges: graphEdges.map((edge) => [edge.id, edge.source_id, edge.target_id, edge.relation, edge.label]),
  });

  useEffect(() => {
    const shouldFocus = focusTick !== tickRef.current && focusTick !== 0;
    if (shouldFocus) tickRef.current = focusTick;
    setNodes((current) => {
      const selected = new Set(current.filter((node) => node.selected).map((node) => node.id));
      const built = buildFlowNodes(pages, groups, focusGroupId, onResize, query, categoryFilter, kindFilter);
      for (const node of built) node.selected = shouldFocus ? node.id === focusNodeId : selected.has(node.id);
      return built;
    });
    setEdges((current) => {
      const selected = new Set(current.filter((edge) => edge.selected).map((edge) => edge.id));
      const visible = new Set(
        buildFlowNodes(pages, groups, focusGroupId, onResize, query, categoryFilter, kindFilter)
          .filter((node) => node.type === "page")
          .map((node) => node.id),
      );
      const built = buildFlowEdges(graphEdges, visible);
      for (const edge of built) edge.selected = selected.has(edge.id);
      return built;
    });
    if (shouldFocus && focusNodeId) {
      const id = focusNodeId;
      window.requestAnimationFrame(() => {
        window.requestAnimationFrame(() => {
          fitView({ nodes: [{ id }], padding: 0.5, duration: 400 });
        });
      });
    }
  }, [structureKey, focusTick, focusNodeId, fitView, setNodes, setEdges, pages, groups, focusGroupId, onResize, query, categoryFilter, kindFilter, graphEdges]);

  useEffect(() => {
    if (!workspaceId || pages.length === 0 || focusNodeId) return;
    if (fitted.current === workspaceId) return;
    fitted.current = workspaceId;
    const frame = window.requestAnimationFrame(() => fitView({ padding: 0.18, duration: 280 }));
    return () => window.cancelAnimationFrame(frame);
  }, [workspaceId, pages.length, focusNodeId, fitView]);

  useEffect(() => {
    if (!layoutTick) return;
    const frame = window.requestAnimationFrame(() => fitView({ padding: 0.16, duration: 420 }));
    return () => window.cancelAnimationFrame(frame);
  }, [layoutTick, fitView]);

  const onConnect = useCallback(
    (connection: Connection) => {
      if (!connection.source || !connection.target) return;
      void addConnection(connection.source, connection.target);
    },
    [addConnection],
  );

  // Routing and label placement follow live node positions (drags included); recomputed only when those change.
  const geometryKey = nodes.map((n) => `${n.id}:${Math.round(n.position.x)},${Math.round(n.position.y)}:${n.measured?.width ?? 0}x${n.measured?.height ?? 0}`).join("|") + edges.map((e) => `${e.id}${e.source}${e.target}${(e.data as { text?: string } | undefined)?.text ?? ""}`).join("|");
  const displayEdges = useMemo(() => {
    const abs = new Map<string, { x: number; y: number }>();
    for (const n of nodes) {
      const parent = n.parentId ? nodes.find((p) => p.id === n.parentId) : undefined;
      abs.set(n.id, { x: n.position.x + (parent?.position.x ?? 0), y: n.position.y + (parent?.position.y ?? 0) });
    }
    const rects = new Map<string, Rect>();
    for (const n of nodes) {
      if (n.type !== "page") continue;
      const p = abs.get(n.id)!;
      rects.set(n.id, { x: p.x, y: p.y, w: n.measured?.width ?? 240, h: n.measured?.height ?? 130 });
    }
    const inputs = edges.map((e) => ({ id: e.id, source: e.source, target: e.target, text: (e.data as { text?: string } | undefined)?.text ?? "" }));
    const geoms = routeEdges(inputs, rects);
    const labels = placeLabels(inputs, geoms, [...rects.values()]);
    return edges.map((e) => {
      const g = geoms.get(e.id);
      return g ? { ...e, sourceHandle: g.sourceHandle, targetHandle: g.targetHandle, data: { ...e.data, geom: g, label: labels.get(e.id) ?? null } } : e;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [geometryKey]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={displayEdges}
      edgeTypes={edgeTypes}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      nodeTypes={nodeTypes}
      onConnect={onConnect}
      onReconnect={(edge, connection) => {
        if (!connection.source || !connection.target || connection.source === connection.target) return;
        void updateEdge(edge.id, { source_id: connection.source, target_id: connection.target });
      }}
      onNodeDragStop={() => {
        void persistRef.current();
      }}
      onSelectionChange={({ nodes: selectedNodes, edges: selectedEdges }) => {
        setSelection({
          nodeIds: selectedNodes.filter((node) => node.type === "page").map((node) => node.id),
          groupIds: selectedNodes.filter((node) => node.type === "cluster").map((node) => node.id),
          edgeIds: selectedEdges.map((edge) => edge.id),
        });
      }}
      minZoom={0.2}
      maxZoom={1.75}
      connectionMode={ConnectionMode.Loose}
      deleteKeyCode={null}
      zoomOnDoubleClick={false}
      elevateNodesOnSelect={false}
      selectionOnDrag={selectMode}
      panOnDrag={selectMode ? [1, 2] : true}
      selectionKeyCode={selectMode ? null : "Shift"}
      panOnScroll
      colorMode="light"
      proOptions={{ hideAttribution: false }}
      isValidConnection={(connection) => connection.source !== connection.target}
    >
      <Background variant={BackgroundVariant.Dots} gap={22} size={1.15} color="#d5dbd1" />
      <Controls showInteractive={false} />
      <MiniMap
        pannable
        zoomable
        maskColor="rgba(244,245,239,0.7)"
        nodeColor={(node) => (node.type === "cluster" ? "#cfd8c8" : categoryMeta(String(node.data?.category ?? "reference")).color)}
      />
      {pages.length === 0 && (
        <Panel position="top-center">
          <div className="mt-16 max-w-sm rounded-2xl border border-line bg-panel/95 px-5 py-4 text-center shadow-card">
            <p className="font-serif text-2xl text-paper">This map is empty</p>
            <p className="mt-2 text-sm leading-relaxed text-mute">
              Add a page from the toolbar, or collect open tabs with the browser extension. Drag between the blue handles to connect sources.
            </p>
          </div>
        </Panel>
      )}
      {pages.length > 0 && (
        <Panel position="top-left">
          <div className="map-legend">
            {CATEGORIES.map((category) => (
              <span key={category.id}>
                <i style={{ background: category.color }} />
                {category.label}
              </span>
            ))}
          </div>
          <p className="map-hint">
            {selectMode ? "Drag to select pages, then group them." : "Shift-click to select. Drag a blue handle to connect."}
          </p>
        </Panel>
      )}
    </ReactFlow>
  );
}

export function Canvas() {
  return (
    <div className="h-full w-full">
      <ReactFlowProvider>
        <FlowCanvas />
      </ReactFlowProvider>
    </div>
  );
}
