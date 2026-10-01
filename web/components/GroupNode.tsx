"use client";

import { NodeResizer, type Node, type NodeProps } from "@xyflow/react";
import type { GroupFlowData } from "@/lib/flow";

type GroupNodeType = Node<GroupFlowData, "cluster">;

export function GroupNode({ id, data, selected }: NodeProps<GroupNodeType>) {
  return (
    <div className={`cluster-frame ${selected ? "is-selected" : ""}`} style={{ background: data.color }}>
      <NodeResizer
        isVisible={selected}
        minWidth={280}
        minHeight={180}
        lineStyle={{ borderColor: "#d6ff4a" }}
        handleStyle={{ width: 8, height: 8, borderRadius: 2, background: "#d6ff4a", border: "none" }}
        onResizeEnd={(_, params) => data.onResize?.(id, params.x, params.y, params.width, params.height)}
      />
      <div className="cluster-label">{data.name}</div>
    </div>
  );
}
