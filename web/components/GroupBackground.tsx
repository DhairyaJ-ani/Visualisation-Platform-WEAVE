"use client";

import { useState } from "react";
import { ImageIcon } from "lucide-react";
import { api } from "@/lib/api";
import type { ResearchGroup } from "@/lib/types";
import { buttonClass, fieldClass } from "@/lib/ui";
import { useWorkspace } from "@/store/workspace";

/** Toggle and search for a themed backdrop. The image is found online for the topic you give; nothing is bundled. */
export function GroupBackground({ group }: { group: ResearchGroup }) {
  const updateGroup = useWorkspace((state) => state.updateGroup);
  const refresh = useWorkspace((state) => state.refresh);
  const bg = group.background;
  const [topic, setTopic] = useState(bg?.topic || group.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function search() {
    setBusy(true);
    setError("");
    try {
      await api.findBackground(group.id, topic.trim() || group.name);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not find an image");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-xl border border-line bg-subtle p-3 text-sm" aria-label="Group background">
      <label className="flex items-center justify-between gap-2 font-medium">
        <span className="flex items-center gap-1.5"><ImageIcon className="h-4 w-4" /> Themed background</span>
        <input
          type="checkbox"
          checked={Boolean(bg?.enabled)}
          disabled={!bg?.url}
          aria-label="Show themed background"
          onChange={(event) => void updateGroup(group.id, { bg_enabled: event.target.checked })}
        />
      </label>
      <label className="mt-2 block text-xs text-mute" htmlFor="bg-topic">Subject (e.g. Wuthering Waves)</label>
      <div className="flex gap-2">
        <input id="bg-topic" className={fieldClass} value={topic} onChange={(event) => setTopic(event.target.value)} />
        <button className={buttonClass} type="button" disabled={busy} onClick={() => void search()}>
          {busy ? "Searching…" : bg?.url ? "New image" : "Find"}
        </button>
      </div>
      {error && <p className="mt-2 text-clay" role="alert">{error}</p>}
      {bg?.credit && bg.url && (
        <p className="mt-2 text-xs text-mute">
          “{bg.credit.title}” by {bg.credit.creator} · {bg.credit.license} ·{" "}
          <a className="text-focus underline" href={bg.credit.page} target="_blank" rel="noreferrer">{bg.credit.source}</a>
        </p>
      )}
    </section>
  );
}
