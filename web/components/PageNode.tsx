"use client";

import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { categoryMeta } from "@/lib/categories";
import type { PageFlowData } from "@/lib/flow";
import { Mark } from "./Mark";

type PageNodeType = Node<PageFlowData, "page">;

export function PageNode({ data, selected }: NodeProps<PageNodeType>) {
  const snippet = data.notes.trim() || data.preview.trim();
  const category = categoryMeta(data.category);
  return (
    <div className={`page-card ${selected ? "is-selected" : ""} ${data.dimmed ? "is-dim" : ""}`}>
      <Handle id="t" type="source" position={Position.Top} />
      <Handle id="r" type="source" position={Position.Right} />
      <Handle id="b" type="source" position={Position.Bottom} />
      <Handle id="l" type="source" position={Position.Left} />
      <div className="page-card-bar" style={{ background: data.color }} />
      <div className="page-card-body">
        <div className="page-card-kicker" style={{ color: category.color }}>
          <Mark domain={data.domain} favicon={data.favicon} title={data.title} />
          <span>{category.label}</span>
        </div>
        <h3>{data.title}</h3>
        <p className="page-card-domain">{data.domain}</p>
        {snippet && <p className="page-card-note">{snippet}</p>}
        {data.tags.length > 0 && (
          <div className="page-card-tags">
            {data.tags.slice(0, 3).map((tag) => (
              <span key={tag}>#{tag}</span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
