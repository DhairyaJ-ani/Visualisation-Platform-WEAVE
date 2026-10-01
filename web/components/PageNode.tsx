"use client";

import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { categoryMeta } from "@/lib/categories";
import { kindMeta } from "@/lib/kinds";
import type { PageFlowData } from "@/lib/flow";
import { Mark } from "./Mark";

type PageNodeType = Node<PageFlowData, "page">;

export function PageNode({ data, selected }: NodeProps<PageNodeType>) {
  const snippet = data.notes.trim() || data.preview.trim();
  const category = categoryMeta(data.category);
  const kind = kindMeta(data.kind);
  return (
    <div className={`page-card kind-${data.kind} ${selected ? "is-selected" : ""} ${data.dimmed ? "is-dim" : ""}`}>
      <Handle id="t" type="source" position={Position.Top} />
      <Handle id="r" type="source" position={Position.Right} />
      <Handle id="b" type="source" position={Position.Bottom} />
      <Handle id="l" type="source" position={Position.Left} />
      <div className="page-card-bar" style={{ background: data.color }} />
      {data.kind === "youtube" && data.thumbnail && (
        <div className="page-card-thumb">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={data.thumbnail} alt="" loading="lazy" decoding="async" />
          <span className="page-card-play" aria-hidden="true">▶</span>
        </div>
      )}
      <div className="page-card-body">
        <div className="page-card-kicker" style={{ color: category.color }}>
          <Mark domain={data.domain} favicon={data.favicon} title={data.title} />
          <span>{category.label}</span>
          {data.kind !== "webpage" && (
            <span className="page-card-kind"><span aria-hidden="true">{kind.icon}</span> {kind.noun}</span>
          )}
          {data.offTopic && <span className="page-card-partial" title="Not linked or grouped automatically">possibly off-topic</span>}
          {data.partial && <span className="page-card-partial" title="Some details could not be fetched">partial</span>}
        </div>
        <h3>{data.title}</h3>
        {data.cred && <p className="page-card-cred" title="Heuristic guess from the domain and page text, not a verdict">{data.cred}</p>}
        <p className="page-card-domain">{data.stat ? `${data.stat} · ` : ""}{data.domain}</p>
        {data.quotes > 0 && (
          <p className="page-card-quote" title={data.lastQuote}>
            ❝ {data.lastQuote} {data.quotes > 1 ? `(+${data.quotes - 1} more)` : ""}
          </p>
        )}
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
