"use client";

import { useEffect, useState } from "react";
import { AssistantPanel } from "./ai/AssistantPanel";
import { SuggestionBanner } from "./ai/SuggestionBanner";
import { AgentsPanel } from "./agents/AgentsPanel";
import { Canvas } from "./Canvas";
import { ExperimentsPanel } from "./experiments/ExperimentsPanel";
import { Graph3D } from "./Graph3D";
import { Inspector } from "./Inspector";
import { Sidebar } from "./Sidebar";
import { SourceViews } from "./SourceViews";
import { Toolbar } from "./Toolbar";
import { useWorkspace } from "@/store/workspace";

export function WorkspaceApp({ id, focus, group }: { id: string; focus?: string | null; group?: string | null }) {
  const openWorkspace = useWorkspace((state) => state.openWorkspace);
  const loading = useWorkspace((state) => state.loading);
  const error = useWorkspace((state) => state.error);
  const workspace = useWorkspace((state) => state.workspace);
  const view = useWorkspace((state) => state.view);
  const status = useWorkspace((state) => state.status);
  const undo = useWorkspace((state) => state.undo);
  const runUndo = useWorkspace((state) => state.runUndo);
  const clearStatus = useWorkspace((state) => state.clearStatus);
  const removeSelection = useWorkspace((state) => state.removeSelection);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const focusOnGroup = useWorkspace((state) => state.focusOnGroup);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);

  useEffect(() => {
    let active = true;
    void openWorkspace(id).then(() => {
      if (!active) return;
      if (group) focusOnGroup(group);
      else if (focus) focusOnNode(focus);
    });
    return () => {
      active = false;
    };
  }, [id, focus, group, openWorkspace, focusOnGroup, focusOnNode]);

  // The extension adds pages from outside this tab; pick them up when the user returns here.
  useEffect(() => {
    const onFocus = () => document.visibilityState === "visible" && void useWorkspace.getState().refresh();
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Delete") return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select")) return;
      void removeSelection();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [removeSelection]);

  useEffect(() => {
    if (!workspace) return;
    document.title = `${workspace.name} — Weave`;
  }, [workspace]);

  return (
    <div className="app-shell">
      {(sidebarOpen || inspectorOpen) && (
        <button
          className="fixed inset-0 z-20 bg-slate-900/30 min-[1081px]:hidden"
          aria-label="Close panels"
          onClick={() => {
            setSidebarOpen(false);
            setInspectorOpen(false);
          }}
        />
      )}
      <Sidebar open={sidebarOpen} />
      <Toolbar onOpenSidebar={() => setSidebarOpen(true)} onOpenInspector={() => setInspectorOpen(true)} />
      <main className="stage relative bg-ink">
        {loading && <div className="grid h-full place-items-center text-mute">Opening workspace…</div>}
        {!loading && error && !workspace && (
          <div className="grid h-full place-items-center px-6 text-center">
            <div>
              <p className="font-serif text-3xl">Workspace unavailable</p>
              <p className="mt-2 text-mute">{error}</p>
            </div>
          </div>
        )}
        {!loading && workspace && <SuggestionBanner />}
        {!loading && workspace && (view === "graph" ? <Canvas /> : view === "3d" ? <Graph3D /> : <SourceViews />)}
        {(error || status || undo) && workspace && (
          <div className="pointer-events-none absolute inset-x-0 top-3 z-10 flex justify-center px-3">
            <div className="pointer-events-auto flex items-center gap-3 rounded-full border border-line bg-panel/95 px-3 py-1.5 text-sm shadow-card">
              <span>{error ?? status}</span>
              {undo && (
                <button className="text-focus" type="button" onClick={() => void runUndo()}>
                  Undo
                </button>
              )}
              <button className="text-mute" type="button" onClick={clearStatus} aria-label="Dismiss">
                ×
              </button>
            </div>
          </div>
        )}
      </main>
      <Inspector open={inspectorOpen} />
      <AssistantPanel />
      <ExperimentsPanel />
      <AgentsPanel />
    </div>
  );
}
