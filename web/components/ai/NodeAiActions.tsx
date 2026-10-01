"use client";

import { useState } from "react";
import { Link2, Sparkles } from "lucide-react";
import { api, AI_DOWN } from "@/lib/api";
import type { PageNode } from "@/lib/types";
import { buttonClass } from "@/lib/ui";
import { AiNoteDraft } from "./AiNoteDraft";
import { useAi } from "@/store/ai";
import { useWorkspace } from "@/store/workspace";

/** AI actions for the selected page. Everything here is a suggestion until the user accepts it. */
export function NodeAiActions({ page }: { page: PageNode }) {
  const enabled = useAi((state) => state.enabled);
  const findRelated = useAi((state) => state.findRelated);
  const refresh = useWorkspace((state) => state.refresh);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  if (!enabled) return null;

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label);
    setMessage("");
    try {
      await fn();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : AI_DOWN);
    } finally {
      setBusy(null);
    }
  }

  const analysis = page.analysis;

  return (
    <section className="rounded-xl border border-dashed border-focus/50 bg-lime/25 p-3" aria-label="AI actions">
      <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-focus">
        <Sparkles className="h-3.5 w-3.5" /> AI actions
      </p>
      <div className="flex flex-wrap gap-2">
        <button
          className={buttonClass}
          type="button"
          disabled={Boolean(busy)}
          onClick={() =>
            void run("summarize", async () => {
              await api.analyzePage(page.id);
              await refresh();
            })
          }
        >
          {busy === "summarize" ? "Reading…" : "Summarize"}
        </button>
        <button
          className={buttonClass}
          type="button"
          disabled={Boolean(busy)}
          onClick={() => void run("related", async () => setMessage(await findRelated(page.id)))}
        >
          <Link2 className="h-3.5 w-3.5" />
          {busy === "related" ? "Searching…" : "Find related"}
        </button>
      </div>
      {message && <p className="mt-2 text-sm text-mute" role="status">{message}</p>}
      {analysis && (
        <div className="mt-3 space-y-1 text-sm">
          <p><strong>{analysis.main_topic}</strong> <span className="text-mute">· {analysis.page_type}</span></p>
          {analysis.summary && <p>{analysis.summary}</p>}
          {analysis.keywords.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {analysis.keywords.map((word) => (
                <span key={word} className="rounded-full bg-white px-2 py-0.5 text-xs text-mute ring-1 ring-line">{word}</span>
              ))}
            </div>
          )}
        </div>
      )}
      <div className="mt-3">
        <AiNoteDraft scope={page.id} generate={() => api.generatePageNote(page.id)} load={() => api.pageNotes(page.id)} />
      </div>
    </section>
  );
}
