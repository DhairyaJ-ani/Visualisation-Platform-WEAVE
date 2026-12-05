"use client";

import { useState } from "react";
import { FlaskConical, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import { kindMeta } from "@/lib/kinds";
import type { PageNode } from "@/lib/types";
import { buttonClass, primaryClass } from "@/lib/ui";
import { useExperiments } from "@/store/experiments";
import { useWorkspace } from "@/store/workspace";

const str = (v: unknown) => (typeof v === "string" ? v : "");
const list = (v: unknown) => (Array.isArray(v) ? (v as string[]) : []);

/** Type-specific facts. Only shows what was actually fetched; nothing is filled in. */
export function KindDetails({ page }: { page: PageNode }) {
  const refresh = useWorkspace((state) => state.refresh);
  const [busy, setBusy] = useState(false);
  const meta = (page.meta ?? {}) as Record<string, unknown>;
  const kind = kindMeta(page.kind);
  if (!page.kind || page.kind === "webpage") return null;

  return (
    <section className="rounded-xl border border-line bg-subtle p-3 text-sm" aria-label={`${kind.noun} details`}>
      <div className="mb-2 flex items-center justify-between">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-mute">{kind.icon} {kind.noun}</p>
        <button
          className={buttonClass}
          type="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await api.refreshNode(page.id);
              await refresh();
            } finally {
              setBusy(false);
            }
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" /> {busy ? "Refreshing…" : "Refresh metadata"}
        </button>
      </div>
      {meta.status === "partial" && <p className="mb-2 text-clay">Partial: {str(meta.error) || "some details could not be fetched"}.</p>}
      {!meta.status && <p className="text-mute">Details are being fetched…</p>}
      {page.kind === "arxiv" && (
        <div className="space-y-1">
          {list(meta.authors).length > 0 && <p><strong>Authors:</strong> {list(meta.authors).join(", ")}</p>}
          {str(meta.arxiv_id) && <p><strong>arXiv:</strong> {str(meta.arxiv_id)} {list(meta.categories).length > 0 && `· ${list(meta.categories).join(", ")}`}</p>}
          {str(meta.published) && <p><strong>Published:</strong> {str(meta.published).slice(0, 10)}</p>}
          {str(meta.abstract) && <p className="text-paper/90">{str(meta.abstract)}</p>}
        </div>
      )}
      {page.kind === "github" && (
        <div className="space-y-1">
          {str(meta.description) && <p>{str(meta.description)}</p>}
          <p>
            {typeof meta.stars === "number" && <>★ {meta.stars.toLocaleString()} · </>}
            {typeof meta.forks === "number" && <>{meta.forks.toLocaleString()} forks · </>}
            {str(meta.language)} {str(meta.license) && `· ${str(meta.license)}`}
          </p>
          {list(meta.topics).length > 0 && <p className="text-mute">{list(meta.topics).map((t) => `#${t}`).join(" ")}</p>}
          {str(meta.readme) && <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-2 text-xs">{str(meta.readme).slice(0, 1500)}</pre>}
        </div>
      )}
      {page.kind === "pdf" && (
        <div className="space-y-1">
          {typeof meta.pages === "number" && <p><strong>Pages:</strong> {meta.pages}</p>}
          {list(meta.authors).length > 0 && <p><strong>Author:</strong> {list(meta.authors).join(", ")}</p>}
          {str(meta.text_note) && <p className="text-mute">{str(meta.text_note)}</p>}
        </div>
      )}
      {page.kind === "youtube" && (
        <div className="space-y-1">
          {str(meta.channel) && <p><strong>Channel:</strong> {str(meta.channel)}</p>}
        </div>
      )}
      {(page.kind === "experiment" || page.kind === "result") && (
        <div className="space-y-2">
          {str(meta.status) && <p><strong>Status:</strong> {str(meta.status)}</p>}
          {str(meta.source_type) && <p><strong>Source type:</strong> {str(meta.source_type)}</p>}
          {typeof meta.metrics === "object" && meta.metrics !== null && (
            <div className="rounded-lg border border-line bg-white p-2 text-xs">
              {Object.entries(meta.metrics as Record<string, unknown>).map(([k, v]) => (
                <div key={k} className="flex justify-between gap-2">
                  <span className="text-mute">{k}</span>
                  <span className="font-mono font-medium">{String(v)}</span>
                </div>
              ))}
            </div>
          )}
          {str(meta.experiment_id) && (
            <button
              type="button"
              className={`${primaryClass} w-full`}
              onClick={() => useExperiments.getState().openPanel({ experimentId: str(meta.experiment_id) })}
            >
              <FlaskConical className="h-3.5 w-3.5" />
              Open in Experiments
            </button>
          )}
        </div>
      )}
    </section>
  );
}
