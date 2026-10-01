"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { PageNode } from "@/lib/types";
import { buttonClass } from "@/lib/ui";
import { useWorkspace } from "@/store/workspace";

/** Explains why a page was or was not linked, and offers the off-topic actions. */
export function RelevanceNotice({ page }: { page: PageNode }) {
  const refresh = useWorkspace((state) => state.refresh);
  const deleteNode = useWorkspace((state) => state.deleteNode);
  const current = useWorkspace((state) => state.workspace);
  const [others, setOthers] = useState<{ id: string; name: string }[]>([]);
  const [target, setTarget] = useState("");
  const [error, setError] = useState("");
  const r = page.relevance;

  useEffect(() => {
    void api.workspaces().then((list) => setOthers(list.filter((w) => w.id !== current?.id))).catch(() => undefined);
  }, [current?.id]);

  if (!r || r.status === "unknown") return null;
  const off = r.status === "off_topic";

  return (
    <section className={`rounded-xl border p-3 text-sm ${off ? "border-clay/40 bg-[#fdeee3]" : "border-line bg-subtle"}`} aria-label="Relevance">
      <p className={`text-[11px] font-semibold uppercase tracking-wide ${off ? "text-clay" : "text-mute"}`}>
        {off ? "Possibly off-topic" : r.status === "kept" ? "Kept by you" : "Relevant to this workspace"}
      </p>
      <p className="mt-1">{r.reason}</p>
      <p className="mt-1 text-xs text-mute">
        Score {r.score?.toFixed(2)}
        {r.shared_entities?.length ? ` · entities: ${r.shared_entities.join(", ")}` : ""}
        {r.shared_terms?.length ? ` · terms: ${r.shared_terms.slice(0, 5).join(", ")}` : ""}
        {r.method === "llm" ? " · checked by the assistant" : ""}
      </p>
      {off && (
        <div className="mt-2 space-y-2">
          <div className="flex flex-wrap gap-2">
            <button className={buttonClass} type="button" onClick={async () => { await api.keepNode(page.id); await refresh(); }}>Keep anyway</button>
            <button className={`${buttonClass} text-clay`} type="button" onClick={() => void deleteNode(page.id)}>Remove</button>
          </div>
          {others.length > 0 && (
            <div className="flex gap-2">
              <select aria-label="Move to workspace" className="min-w-0 flex-1 rounded-lg border border-line bg-white px-2 py-1.5 text-sm" value={target} onChange={(e) => setTarget(e.target.value)}>
                <option value="">Move to another workspace…</option>
                {others.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </select>
              <button
                className={buttonClass}
                type="button"
                disabled={!target}
                onClick={async () => {
                  try { await api.moveNode(page.id, target); setError(""); await refresh(); } catch (e) { setError(e instanceof Error ? e.message : "Could not move"); }
                }}
              >
                Move
              </button>
            </div>
          )}
          {error && <p className="text-clay">{error}</p>}
        </div>
      )}
    </section>
  );
}
