"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { fieldClass, primaryClass } from "@/lib/ui";
import type { SearchHit, Workspace } from "@/lib/types";
import { Wordmark } from "@/components/Wordmark";

function countLabel(count: number, singular: string) {
  return `${count} ${singular}${count === 1 ? "" : "s"}`;
}

export default function HomePage() {
  const router = useRouter();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [online, setOnline] = useState<boolean | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);

  async function refresh() {
    try {
      await api.health();
      setOnline(true);
      setWorkspaces(await api.workspaces());
      setError(null);
    } catch {
      setOnline(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  useEffect(() => {
    if (!search.trim() || online === false) {
      setHits([]);
      return;
    }
    const timer = window.setTimeout(() => {
      api.search(search.trim()).then(setHits).catch(() => setHits([]));
    }, 180);
    return () => window.clearTimeout(timer);
  }, [search, online]);

  async function onCreate(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      const workspace = await api.createWorkspace({ name: name.trim(), description: description.trim() });
      router.push(`/w/${workspace.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the workspace");
      setBusy(false);
    }
  }

  async function onSample() {
    setBusy(true);
    try {
      const workspace = await api.sampleWorkspace();
      router.push(`/w/${workspace.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the sample");
      setBusy(false);
    }
  }

  async function onImport(file: File) {
    setBusy(true);
    try {
      const text = await file.text();
      const body = JSON.parse(text) as unknown;
      const response = await fetch("/api/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error("That file is not a Weave workspace export");
      const workspace = (await response.json()) as Workspace;
      router.push(`/w/${workspace.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed");
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh bg-ink text-paper">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Wordmark />
        <span className="text-[11px] uppercase tracking-[0.18em] text-mute">Hackathon edition</span>
      </header>
      <main className="mx-auto grid max-w-6xl gap-12 px-6 pb-16 lg:grid-cols-[1.15fr_0.85fr] lg:items-start">
        <section>
          <p className="mb-3 text-sm text-focus">Visual research workspace</p>
          <h1 className="max-w-xl font-serif text-5xl leading-[0.98] tracking-tight sm:text-7xl">Research, arranged as a map.</h1>
          <div className="hero-map mt-6" aria-hidden="true">
            <span className="hero-node hero-node-a">Paper</span>
            <span className="hero-node hero-node-b">Notes</span>
            <span className="hero-node hero-node-c">Source</span>
            <svg viewBox="0 0 280 92" className="hero-links">
              <path d="M78 28 C120 28, 120 62, 168 62" />
              <path d="M78 28 C130 10, 180 10, 214 28" />
            </svg>
          </div>
          <p className="mt-5 max-w-xl text-lg leading-relaxed text-mute">
            Collect the pages already open in your browser, then connect, group, tag, and annotate them. The map is saved on this machine and works without an AI service.
          </p>
          <p className="mt-4 text-sm">
            <span className={`mr-2 inline-block h-2 w-2 rounded-full ${online ? "bg-lime" : online === false ? "bg-clay" : "bg-mute"}`} />
            {online === null && "Checking the local API…"}
            {online === true && "Local API connected"}
            {online === false && "API offline. Start it with backend\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8000"}
          </p>
          <form className="mt-8 max-w-lg space-y-3" onSubmit={onCreate}>
            <label className="block text-xs uppercase tracking-[0.14em] text-mute" htmlFor="workspace-name">
              New workspace
            </label>
            <input id="workspace-name" className={fieldClass} placeholder="AI Healthcare" value={name} onChange={(event) => setName(event.target.value)} />
            <textarea
              className={`${fieldClass} min-h-20 resize-none`}
              placeholder="What is this research about?"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
            <div className="flex flex-wrap gap-2">
              <button className={primaryClass} type="submit" disabled={busy || online === false}>
                Create workspace
              </button>
              <button className="rounded-lg border border-line px-3 py-1.5 text-sm" type="button" disabled={busy || online === false} onClick={() => void onSample()}>
                Open a sample map
              </button>
              <label className="cursor-pointer rounded-lg border border-line px-3 py-1.5 text-sm">
                Import JSON
                <input
                  className="sr-only"
                  type="file"
                  accept="application/json,.json"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) void onImport(file);
                    event.target.value = "";
                  }}
                />
              </label>
            </div>
            {error && <p className="text-sm text-clay">{error}</p>}
          </form>
        </section>
        <section className="rounded-3xl border border-line bg-panel p-5">
          <label className="block text-xs uppercase tracking-[0.14em] text-mute" htmlFor="global-search">
            Search all research
          </label>
          <input
            id="global-search"
            className={`${fieldClass} mt-2`}
            placeholder="privacy, datasets, a domain…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          {hits.length > 0 && (
            <ul className="mt-3 divide-y divide-line">
              {hits.map((hit) => (
                <li key={`${hit.kind}-${hit.id}`}>
                  <button
                    className="w-full py-2 text-left"
                    type="button"
                    onClick={() =>
                      router.push(
                        hit.kind === "workspace"
                          ? `/w/${hit.workspace_id}`
                          : hit.kind === "group"
                            ? `/w/${hit.workspace_id}?group=${hit.id}`
                            : `/w/${hit.workspace_id}?focus=${hit.id}`,
                      )
                    }
                  >
                    <span className="block text-sm">{hit.title}</span>
                    <span className="text-xs text-mute">
                      {hit.subtitle} · {hit.kind}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-5 space-y-2">
            {workspaces.length === 0 && <p className="text-sm text-mute">No workspaces yet.</p>}
            {workspaces.map((workspace) => (
              <button
                key={workspace.id}
                type="button"
                onClick={() => router.push(`/w/${workspace.id}`)}
                className="flex w-full items-center justify-between rounded-2xl border border-line bg-ink px-3 py-3 text-left hover:border-lime/40"
              >
                <span className="min-w-0">
                  <span className="block truncate font-medium">{workspace.name}</span>
                  <span className="line-clamp-2 text-xs text-mute">{workspace.description || "No description yet"}</span>
                  <span className="mt-1 block text-[11px] text-mute">
                    {countLabel(workspace.node_count, "page")}
                    {typeof workspace.edge_count === "number" ? ` · ${countLabel(workspace.edge_count, "link")}` : ""}
                    {typeof workspace.group_count === "number" ? ` · ${countLabel(workspace.group_count, "group")}` : ""}
                  </span>
                </span>
                <span className="ml-3 h-10 w-1.5 shrink-0 rounded-full" style={{ background: !workspace.color || workspace.color.toLowerCase() === "#d6ff4a" ? "#d6ff4a" : workspace.color }} />
              </button>
            ))}
          </div>
        </section>
      </main>
      <section className="mx-auto grid max-w-6xl gap-4 px-6 pb-16 md:grid-cols-3">
        {[
          ["1", "Load the extension", "Build extension/dist and load it unpacked in Chrome. It reads the tab you choose to add — nothing else."],
          ["2", "Collect pages", "Pick the active workspace, add the current tab or a selection of open tabs, and pause tracking whenever you want."],
          ["3", "Arrange the map", "Move pages, draw relationships, group them, and export JSON or Markdown. Reopen the workspace and the layout is still there."],
        ].map(([step, title, copy]) => (
          <article key={step} className="rounded-2xl border border-line p-4">
            <p className="font-serif text-3xl text-focus">{step}</p>
            <h2 className="mt-2 font-medium">{title}</h2>
            <p className="mt-2 text-sm leading-relaxed text-mute">{copy}</p>
          </article>
        ))}
      </section>
    </div>
  );
}
