"use client";

import { useEffect, useState } from "react";
import { NotebookPen } from "lucide-react";
import { AI_DOWN, api, type AiNote } from "@/lib/api";
import { buttonClass, fieldClass, primaryClass } from "@/lib/ui";
import { useAi } from "@/store/ai";
import { useWorkspace } from "@/store/workspace";

/**
 * Generate an AI note for a page, group, selection or workspace. The draft stays editable and only
 * becomes part of the user's notes when they press Save.
 */
export function AiNoteDraft({
  generate,
  load,
  label = "Generate note",
  scope,
}: {
  generate: () => Promise<AiNote>;
  load?: () => Promise<AiNote[]>;
  label?: string;
  scope: string;
}) {
  const enabled = useAi((state) => state.enabled);
  const refresh = useWorkspace((state) => state.refresh);
  const [note, setNote] = useState<AiNote | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    setNote(null);
    setMessage("");
    if (!enabled || !load) return;
    let live = true;
    void load()
      .then((rows) => {
        if (live && rows[0]) {
          setNote(rows[0]);
          setDraft(rows[0].content);
        }
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope, enabled]);

  if (!enabled) return null;

  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await fn();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : AI_DOWN);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <button
        className={buttonClass}
        type="button"
        disabled={busy}
        onClick={() =>
          void act(async () => {
            const created = await generate();
            setNote(created);
            setDraft(created.content);
          })
        }
      >
        <NotebookPen className="h-3.5 w-3.5" />
        {busy && !note ? "Writing…" : label}
      </button>
      {message && <p className="mt-2 text-sm text-mute" role="status">{message}</p>}
      {note && (
        <div className="mt-3">
          <label className="mb-1 block text-xs text-mute" htmlFor={`ai-note-${scope}`}>AI note · edit before saving</label>
          <textarea id={`ai-note-${scope}`} className={`${fieldClass} min-h-40 font-mono text-xs`} value={draft} onChange={(event) => setDraft(event.target.value)} />
          <div className="mt-2 flex gap-2">
            <button
              className={primaryClass}
              type="button"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  if (draft !== note.content) await api.editNote(note.id, draft);
                  await api.acceptNote(note.id);
                  setNote(null);
                  await refresh();
                  setMessage("Saved to your notes.");
                })
              }
            >
              Save to my notes
            </button>
            <button
              className={buttonClass}
              type="button"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  await api.discardNote(note.id);
                  setNote(null);
                })
              }
            >
              Discard
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
