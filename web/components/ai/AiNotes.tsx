"use client";

import { useEffect, useState } from "react";
import { api, type AiNote } from "@/lib/api";
import { buttonClass } from "@/lib/ui";

export function AiNotes({ nodeId }: { nodeId: string }) {
  const [notes, setNotes] = useState<AiNote[] | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    void api
      .pageNotes(nodeId)
      .then((rows) => {
        if (live) setNotes(rows);
      })
      .catch(() => {
        if (live) setNotes(null);
      });
    return () => {
      live = false;
    };
  }, [nodeId]);

  if (notes === null) return null;

  async function generate() {
    setBusy(true);
    try {
      const note = await api.generatePageNote(nodeId);
      setNotes((current) => [note, ...(current ?? []).filter((row) => row.id !== note.id)]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl border border-dashed border-lime/40 p-2">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-xs text-mute">Suggested notes</p>
        <button className={buttonClass} type="button" disabled={busy} onClick={() => void generate()}>
          Generate
        </button>
      </div>
      {notes.length === 0 && <p className="text-xs text-mute">Nothing suggested yet. Your notes stay as you wrote them.</p>}
      {notes.map((note) => (
        <p key={note.id} className="mt-2 whitespace-pre-wrap text-sm">
          {note.content}
        </p>
      ))}
    </div>
  );
}
