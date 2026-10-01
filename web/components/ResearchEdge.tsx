"use client";

import { useState } from "react";
import { BaseEdge, EdgeLabelRenderer, useStore, type EdgeProps } from "@xyflow/react";
import { pathOf, type Geometry } from "@/lib/labels";

export type ResearchEdgeData = {
  geom?: Geometry;
  text: string;
  label?: { x: number; y: number; w: number } | null;
};

/** Edge drawn from precomputed geometry, with a solid-pill label placed by lib/labels (no overlaps). */
export function ResearchEdge({ id, data, style, markerEnd, selected, sourceX, sourceY, targetX, targetY }: EdgeProps) {
  const [hover, setHover] = useState(false);
  const zoom = useStore((state) => state.transform[2]);
  const d = data as ResearchEdgeData | undefined;
  const path = d?.geom ? pathOf(d.geom) : `M ${sourceX} ${sourceY} L ${targetX} ${targetY}`;
  const open = Boolean(selected || hover);
  const visible = open || zoom >= 0.5; // labels appear on zoom in
  return (
    <>
      <BaseEdge id={id} path={path} style={{ ...style, ...(open ? { strokeWidth: 2.6 } : null) }} markerEnd={markerEnd} interactionWidth={22} />
      {d?.label && d.text && visible && (
        <EdgeLabelRenderer>
          <div
            className={`edge-label nodrag nopan ${open ? "is-open" : ""}`}
            title={d.text}
            style={{ transform: `translate(-50%, -50%) translate(${d.label.x}px, ${d.label.y}px)`, maxWidth: open ? 320 : 160, zIndex: open ? 1000 : 10 }}
            onMouseEnter={() => setHover(true)}
            onMouseLeave={() => setHover(false)}
          >
            {d.text}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
