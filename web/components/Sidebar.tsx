"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { EVENT_LABELS } from "@/lib/categories";
import { AiNoteDraft } from "./ai/AiNoteDraft";
import { api } from "@/lib/api";
import { fieldClass, primaryClass } from "@/lib/ui";
import type { Workspace } from "@/lib/types";
import { useWorkspace } from "@/store/workspace";
import { HealthMeter } from "./HealthMeter";
import { Wordmark } from "./Wordmark";

function formatWhen(iso: string) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(date);
}

export function Sidebar({ open }: { open: boolean }) {
  const router = useRouter();
  const workspace = useWorkspace((state) => state.workspace);
  const events = useWorkspace((state) => state.events);
  const session = useWorkspace((state) => state.session);
  const updateWorkspace = useWorkspace((state) => state.updateWorkspace);
  const setTracking = useWorkspace((state) => state.setTracking);
  const deleteWorkspace = useWorkspace((state) => state.deleteWorkspace);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");

  useEffect(() => {
    api.workspaces().then(setWorkspaces).catch(() => setWorkspaces([]));
  }, [workspace?.id, workspace?.updated_at, workspace?.node_count]);

  useEffect(() => {
    setName(workspace?.name ?? "");
    setNotes(workspace?.notes ?? "");
  }, [workspace?.id, workspace?.name, workspace?.notes]);

  return (
    <aside className={`sidebar flex flex-col border-r border-line bg-panel ${open ? "is-open" : ""}`}>
      <div className="flex items-center justify-between px-4 py-4">
        <Link href="/" aria-label="All workspaces">
          <Wordmark compact />
        </Link>
      </div>
      <div className="px-4">
        <p className="mb-2 text-[11px] uppercase tracking-[0.16em] text-mute">Workspaces</p>
        <div className="max-h-40 space-y-1 overflow-auto">
          {workspaces.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => router.push(`/w/${item.id}`)}
              className={`block w-full rounded-lg px-2 py-1.5 text-left text-sm ${
                item.id === workspace?.id ? "bg-ink text-paper" : "text-mute hover:bg-ink/60 hover:text-paper"
              }`}
            >
              <span className="block truncate">{item.name}</span>
              <span className="text-[11px]">{item.node_count} pages</span>
            </button>
          ))}
        </div>
      </div>
      {workspace && (
        <div className="mt-4 space-y-3 px-4">
          <HealthMeter />
          <label className="block text-[11px] uppercase tracking-[0.16em] text-mute" htmlFor="workspace-name">
            Name
          </label>
          <input
            id="workspace-name"
            className={fieldClass}
            value={name}
            onChange={(event) => setName(event.target.value)}
            onBlur={() => {
              if (name.trim() && name.trim() !== workspace.name) void updateWorkspace({ name: name.trim() });
            }}
          />
          <label className="block text-[11px] uppercase tracking-[0.16em] text-mute" htmlFor="workspace-notes">
            Workspace notes
          </label>
          <textarea
            id="workspace-notes"
            className={`${fieldClass} min-h-24 resize-none`}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            onBlur={() => {
              if (notes !== workspace.notes) void updateWorkspace({ notes });
            }}
          />
          <AiNoteDraft scope={workspace.id} label="Generate workspace note" generate={() => api.generateWorkspaceNote(workspace.id)} load={() => api.workspaceNotes(workspace.id)} />
          <button
            className={`${primaryClass} w-full`}
            type="button"
            onClick={() => void setTracking(!session?.tracking_enabled)}
          >
            {session?.tracking_enabled ? "Pause tracking" : "Resume tracking"}
          </button>
          <p className="text-xs leading-relaxed text-mute">
            {session?.tracking_enabled
              ? "The extension can collect pages into this workspace."
              : "Tracking is paused. The map, notes, and export still work. Collection from the extension is off."}
          </p>
          <button
            className="text-left text-xs text-mute underline-offset-2 hover:text-clay hover:underline"
            type="button"
            onClick={() => {
              if (!window.confirm(`Delete “${workspace.name}” and everything in it?`)) return;
              void deleteWorkspace().then(() => router.push("/"));
            }}
          >
            Delete workspace
          </button>
        </div>
      )}
      <div className="mt-4 min-h-0 flex-1 overflow-auto px-4 pb-4">
        <p className="mb-2 text-[11px] uppercase tracking-[0.16em] text-mute">Session</p>
        {events.length === 0 && <p className="text-sm text-mute">No activity recorded yet.</p>}
        <ol className="space-y-2">
          {events.map((event) => (
            <li key={event.id} className="rounded-lg border border-line bg-ink/50 px-2.5 py-2">
              <p className="text-sm">{EVENT_LABELS[event.type] ?? event.type}</p>
              {typeof event.payload.title === "string" && <p className="truncate text-xs text-mute">{event.payload.title}</p>}
              <p className="text-[11px] text-mute">{formatWhen(event.created_at)}</p>
            </li>
          ))}
        </ol>
      </div>
    </aside>
  );
}
