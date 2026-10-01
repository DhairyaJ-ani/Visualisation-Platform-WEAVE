"use client";

import { useMemo } from "react";
import { credOf } from "./SourceInfo";
import { useWorkspace } from "@/store/workspace";

/** Research health, computed from the graph itself. Every figure is a plain count; nothing here comes from a model. */
export function HealthMeter() {
  const pages = useWorkspace((s) => s.nodes);
  const edges = useWorkspace((s) => s.edges);
  const m = useMemo(() => {
    const active = edges.filter((e) => (e.status ?? "active") === "active");
    const linked = new Set(active.flatMap((e) => [e.source_id, e.target_id]));
    const byId = new Map(pages.map((p) => [p.id, p]));
    const isolated = pages.filter((p) => !linked.has(p.id)).length;
    const unanswered = pages.filter(
      (p) => p.category === "question" && !active.some((e) => (e.source_id === p.id || e.target_id === p.id) && byId.get(e.source_id === p.id ? e.target_id : e.source_id)?.category !== "question"),
    ).length;
    const covered = pages.filter((p) => p.relevance?.status !== "off_topic" && (linked.has(p.id) || p.group_id)).length;
    const coverage = pages.length ? Math.round((covered / pages.length) * 100) : 0;
    const dated = pages.filter((p) => credOf(p)?.published).length;
    return { sources: pages.length, isolated, unanswered, coverage, dated };
  }, [pages, edges]);

  if (m.sources === 0) return null;
  const tone = m.coverage >= 70 ? "bg-focus" : m.coverage >= 40 ? "bg-[#b7791f]" : "bg-clay";
  return (
    <section className="rounded-xl border border-line bg-subtle p-3 text-sm" aria-label="Research health">
      <p className="text-[11px] uppercase tracking-[0.16em] text-mute">Research health</p>
      <p className="mt-1">
        {m.sources} source{m.sources === 1 ? "" : "s"}, {m.isolated} isolated, {m.unanswered} unanswered question{m.unanswered === 1 ? "" : "s"}, coverage {m.coverage}%
      </p>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-white ring-1 ring-line" role="progressbar" aria-valuenow={m.coverage} aria-valuemin={0} aria-valuemax={100} aria-label="Coverage">
        <div className={`h-full ${tone}`} style={{ width: `${m.coverage}%` }} />
      </div>
      <p className="mt-1 text-xs text-mute">
        Isolated: no connection. Unanswered: a “Question” page not linked to any non-question page. Coverage: sources that are on-topic and linked or grouped. {m.dated}/{m.sources} have a publish date.
      </p>
    </section>
  );
}
