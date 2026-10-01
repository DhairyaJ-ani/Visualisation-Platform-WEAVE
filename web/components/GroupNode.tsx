"use client";

import { NodeResizer, type Node, type NodeProps } from "@xyflow/react";
import { lightGroupColor } from "@/lib/categories";
import type { GroupFlowData } from "@/lib/flow";

type GroupNodeType = Node<GroupFlowData, "cluster">;

export function GroupNode({ id, data, selected }: NodeProps<GroupNodeType>) {
  return (
    <div className={`cluster-frame ${selected ? "is-selected" : ""}`} style={{ background: lightGroupColor(data.color) }}>
      <NodeResizer
        isVisible={selected}
        minWidth={280}
        minHeight={180}
        lineStyle={{ borderColor: "#526b12" }}
        handleStyle={{ width: 8, height: 8, borderRadius: 2, background: "#526b12", border: "none" }}
        onResizeEnd={(_, params) => data.onResize?.(id, params.x, params.y, params.width, params.height)}
      />
      {data.bgUrl && (
        <div className="cluster-bg" aria-hidden="true">
          <div className="cluster-bg-image" style={{ backgroundImage: `url("${data.bgUrl}")` }} />
          <div className="cluster-bg-glass" />
        </div>
      )}
      <div className="cluster-label">{data.name}</div>
    </div>
  );
}
