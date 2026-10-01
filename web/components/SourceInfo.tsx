"use client";

import { useMemo, useState } from "react";
import { Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { PageNode } from "@/lib/types";
import { buttonClass, fieldClass } from "@/lib/ui";
import { useWorkspace } from "@/store/workspace";

type Cred = { domain_type?: string; published?: string | null; cites_sources?: boolean | null; signals?: string[] };

export const credOf = (page: Pick<PageNode, "meta">): Cred | null => ((page.meta as { credibility?: Cred } | null)?.credibility ?? null);

/** Short, honest label for cards and lists. */
export function credLine(page: Pick<PageNode, "meta">) {
  const c = credOf(page);
  if (!c) return "";
  return [c.domain_type, c.published ? c.published.slice(0, 4) : null, c.cites_sources === true ? "cites sources" : null].filter(Boolean).join(" · ");
}

/** Credibility heuristics. Deliberately labelled: they describe the source, they do not say it is right or wrong. */
export function CredibilityNotice({ page }: { page: PageNode }) {
  const c = credOf(page);
  if (!c) return null;
  const cites = c.cites_sources === true ? "Yes" : c.cites_sources === false ? "No references found" : "Unknown";
  return (
    <section className="rounded-xl border border-line bg-subtle p-3 text-sm" aria-label="Source credibility (heuristic)">
      <p className="text-[11px] font-semibold uppercase tracking-wide text-mute">Source signals · heuristic, not a verdict</p>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
        <dt className="text-mute">Source type</dt><dd>{c.domain_type}</dd>
        <dt className="text-mute">Published</dt><dd>{c.published ?? "not found on the page"}</dd>
        <dt className="text-mute">Cites sources</dt><dd>{cites}</dd>
      </dl>
      {c.signals && c.signals.length > 0 && <p className="mt-1 text-xs text-mute">Based on: {c.signals.join("; ")}.</p>}
      <p className="mt-1 text-xs text-mute">Guessed from the domain name and the page text. A reputable domain can be wrong and a small site can be right.</p>
    </section>
  );
}

/** Quotes and saved video moments. Each opens the original page at that exact passage or time. */
export function QuotesPanel({ page }: { page: PageNode }) {
  const refresh = useWorkspace((s) => s.refresh);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const items = page.quotes ?? [];
  return (
    <section className="rounded-xl border border-line bg-subtle p-3 text-sm" aria-label="Quotes">
      <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-mute">Quotes &amp; moments</p>
      {items.length === 0 && <p className="text-mute">Highlight text on the page and use “Save selection as quote” in the extension.</p>}
      <ul className="space-y-2">
        {items.map((q) => (
          <li key={q.id} className="flex items-start gap-2">
            <a className="min-w-0 flex-1 border-l-4 border-lime bg-white px-2 py-1 hover:bg-lime/20" href={q.link} target="_blank" rel="noreferrer" title="Opens the page at this passage">
              {q.kind === "moment" ? "▶ " : "“"}{q.text}{q.kind === "moment" ? "" : "”"}
            </a>
            <button type="button" aria-label="Delete quote" className="p-1 text-mute hover:text-clay" onClick={async () => { await api.deleteQuote(page.id, q.id); await refresh(); }}>
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </li>
        ))}
      </ul>
      <div className="mt-2 flex gap-2">
        <input className={fieldClass} value={draft} placeholder="Paste a passage from the page" aria-label="Quote text" onChange={(e) => setDraft(e.target.value)} />
        <button
          className={buttonClass}
          type="button"
          disabled={draft.trim().length < 3}
          onClick={async () => { try { await api.addQuote(page.id, draft); setDraft(""); setError(""); await refresh(); } catch (e) { setError(e instanceof Error ? e.message : "Could not save"); } }}
        >
          Add
        </button>
      </div>
      {error && <p className="mt-1 text-clay">{error}</p>}
    </section>
  );
}

const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

/** YouTube transcript (timestamps open the video at that second) or PDF pages (open at that page). */
export function TextSource({ page }: { page: PageNode }) {
  const [q, setQ] = useState("");
  const meta = (page.meta ?? {}) as Record<string, unknown>;
  const lines = ((meta.transcript as { lines?: { t: number; text: string }[] } | undefined)?.lines ?? []);
  const pdfPages = (meta.page_text as { n: number; text: string }[] | undefined) ?? [];
  const videoId = typeof meta.video_id === "string" ? meta.video_id : "";
  const shown = useMemo(() => {
    const term = q.trim().toLowerCase();
    if (page.kind === "youtube") return lines.filter((l) => !term || l.text.toLowerCase().includes(term)).slice(0, 200);
    return pdfPages.filter((p) => !term || p.text.toLowerCase().includes(term)).slice(0, 60);
  }, [q, lines, pdfPages, page.kind]);

  if (page.kind === "youtube") {
    const status = (meta.transcript as { status?: string } | undefined)?.status;
    if (status !== "ok") return meta.transcript ? <p className="rounded-xl border border-line bg-subtle p-3 text-sm text-mute">Transcript not available.</p> : null;
  } else if (page.kind === "pdf") {
    if (typeof meta.pages !== "number") return null;
    if (meta.text_status === "none") return <p className="rounded-xl border border-line bg-subtle p-3 text-sm text-mute">{meta.pages as number} pages · No extractable text (this may be a scanned PDF).</p>;
  } else return null;

  return (
    <section className="rounded-xl border border-line bg-subtle p-3 text-sm" aria-label={page.kind === "youtube" ? "Transcript" : "PDF pages"}>
      <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-mute">
        {page.kind === "youtube" ? `Transcript · ${lines.length} lines` : `${meta.pages as number} pages${meta.pdf_title ? ` · ${String(meta.pdf_title)}` : ""}`}
      </p>
      <input className={fieldClass} value={q} placeholder="Search in text" aria-label="Search in text" onChange={(e) => setQ(e.target.value)} />
      <ul className="mt-2 max-h-56 space-y-1 overflow-auto">
        {page.kind === "youtube"
          ? (shown as { t: number; text: string }[]).map((l) => (
              <li key={l.t + l.text}>
                <a className="mr-2 font-mono text-focus underline" href={`https://www.youtube.com/watch?v=${videoId}&t=${Math.floor(l.t)}s`} target="_blank" rel="noreferrer">{mmss(l.t)}</a>
                {l.text}
              </li>
            ))
          : (shown as { n: number; text: string }[]).map((p) => (
              <li key={p.n}>
                <a className="mr-2 font-mono text-focus underline" href={`${page.url.split("#")[0]}#page=${p.n}`} target="_blank" rel="noreferrer">p.{p.n}</a>
                {p.text.slice(0, 220)}…
              </li>
            ))}
      </ul>
    </section>
  );
}
