"use client";

import { FormEvent, useEffect, useState } from "react";
import {
  Activity,
  Bot,
  Brain,
  Check,
  ListChecks,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { buttonClass, fieldClass, primaryClass } from "@/lib/ui";
import { useAgents, type AgentsTab } from "@/store/agents";
import { useWorkspace } from "@/store/workspace";

const TABS: { id: AgentsTab; label: string; icon: typeof Bot }[] = [
  { id: "tasks", label: "Agents & Tasks", icon: ListChecks },
  { id: "activity", label: "Activity", icon: Activity },
  { id: "memory", label: "Research Memory", icon: Brain },
];

export function AgentsPanel() {
  const workspace = useWorkspace((s) => s.workspace);
  const store = useAgents();
  const [newTitle, setNewTitle] = useState("");
  const [redirectId, setRedirectId] = useState<string | null>(null);
  const [redirectText, setRedirectText] = useState("");

  useEffect(() => {
    if (workspace) void store.init(workspace.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspace?.id]);

  if (!workspace || !store.open) return null;

  const pendingApprovals = store.tasks.filter((t) => t.status === "awaiting_approval" || t.requires_approval).length;

  async function onCreateTask(e: FormEvent) {
    e.preventDefault();
    if (!newTitle.trim() || !workspace) return;
    const created = await store.createTask(workspace.id, newTitle.trim(), newTitle.trim());
    if (created) setNewTitle("");
  }

  return (
    <aside
      className="fixed inset-y-0 right-0 z-40 flex w-[min(480px,100vw)] flex-col border-l border-line bg-panel shadow-card"
      aria-label="Agent orchestration and research memory"
    >
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <div>
          <p className="flex items-center gap-1.5 text-base font-semibold">
            <Bot className="h-4 w-4 text-focus" /> Agent Monitor & Memory
          </p>
          <p className="text-xs text-mute">
            {store.agents.length} agents · {store.tasks.length} tasks
          </p>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            className="rounded-md p-1.5 text-mute hover:bg-subtle"
            onClick={() => void store.refresh(workspace.id)}
            aria-label="Refresh agent status"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
          <button
            type="button"
            className="rounded-md p-1.5 text-mute hover:bg-subtle"
            onClick={store.closePanel}
            aria-label="Close agent monitor"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </header>

      <nav className="flex gap-1 border-b border-line px-3 py-2" aria-label="Agent monitor sections">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            aria-pressed={store.tab === id}
            className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs ${
              store.tab === id ? "bg-lime/25 font-medium text-focus" : "text-mute hover:bg-subtle"
            }`}
            onClick={() => store.setTab(id)}
          >
            <Icon className="h-3.5 w-3.5" />
            {label}
            {id === "tasks" && pendingApprovals > 0 && (
              <span className="rounded-full bg-accent px-1.5 text-[10px] text-onaccent">{pendingApprovals}</span>
            )}
          </button>
        ))}
      </nav>

      {store.error && (
        <p className="flex items-start justify-between gap-2 border-b border-line bg-red-50 px-4 py-2 text-sm text-red-800" role="alert">
          <span>{store.error}</span>
          <button type="button" onClick={() => store.setError(null)} aria-label="Dismiss">
            <X className="h-3.5 w-3.5" />
          </button>
        </p>
      )}

      <div className="min-h-0 flex-1 overflow-auto p-4 text-sm">
        {store.tab === "tasks" && (
          <div className="space-y-4">
            <section>
              <p className="mb-2 text-[11px] uppercase tracking-[0.16em] text-mute">Available Agents</p>
              <div className="grid grid-cols-2 gap-2">
                {store.agents.map((agent) => (
                  <div key={agent.name} className="rounded-xl border border-line bg-white px-3 py-2">
                    <p className="truncate text-xs font-medium">{agent.name.replace(/_/g, " ")}</p>
                    <p className="mt-0.5 text-[11px] text-mute">{agent.status.replace(/_/g, " ")}</p>
                  </div>
                ))}
              </div>
            </section>

            <form className="flex gap-2" onSubmit={onCreateTask}>
              <input
                className={fieldClass}
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="Assign a new agent task…"
                aria-label="New agent task"
              />
              <button type="submit" className={primaryClass} disabled={!newTitle.trim() || store.busy === "create"}>
                <Plus className="h-3.5 w-3.5" /> Start
              </button>
            </form>

            <section className="space-y-2.5">
              <p className="text-[11px] uppercase tracking-[0.16em] text-mute">Tasks</p>
              {store.tasks.length === 0 && <p className="text-xs text-mute">No tasks in this workspace yet.</p>}
              {store.tasks.map((task) => {
                const isBusy = store.busy === task.id;
                const awaiting = task.status === "awaiting_approval";
                const pct = Math.round((task.progress ?? 0) * 100);
                return (
                  <div key={task.id} className="space-y-2 rounded-xl border border-line bg-white p-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-medium leading-snug">{task.title}</p>
                        <p className="text-xs text-mute">
                          {task.assigned_agent.replace(/_/g, " ")} · {task.status.replace(/_/g, " ")}
                        </p>
                      </div>
                      <span className="rounded-full border border-line bg-subtle px-2 py-0.5 text-[11px] font-mono">
                        {pct}%
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-subtle">
                      <div className="h-full bg-focus transition-all" style={{ width: `${pct}%` }} />
                    </div>
                    {task.proposed_action && (
                      <div className="rounded-lg border border-focus/30 bg-lime/20 px-2.5 py-1.5 text-xs text-paper">
                        <span className="font-medium">Proposed action:</span> {task.proposed_action}
                      </div>
                    )}
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {awaiting && (
                        <>
                          <button
                            type="button"
                            className={primaryClass}
                            disabled={isBusy}
                            onClick={() => void store.performAction(task.id, "approve")}
                          >
                            <Check className="h-3.5 w-3.5" /> Approve
                          </button>
                          <button
                            type="button"
                            className={buttonClass}
                            disabled={isBusy}
                            onClick={() => void store.performAction(task.id, "reject")}
                          >
                            <X className="h-3.5 w-3.5" /> Reject
                          </button>
                        </>
                      )}
                      {task.status === "running" && (
                        <button
                          type="button"
                          className={buttonClass}
                          disabled={isBusy}
                          onClick={() => void store.performAction(task.id, "pause")}
                        >
                          <Pause className="h-3.5 w-3.5" /> Pause
                        </button>
                      )}
                      {task.status === "paused" && (
                        <button
                          type="button"
                          className={buttonClass}
                          disabled={isBusy}
                          onClick={() => void store.performAction(task.id, "resume")}
                        >
                          <Play className="h-3.5 w-3.5" /> Resume
                        </button>
                      )}
                      {task.status !== "completed" && task.status !== "cancelled" && task.status !== "rejected" && (
                        <>
                          <button
                            type="button"
                            className={buttonClass}
                            disabled={isBusy}
                            onClick={() => void store.performAction(task.id, "cancel")}
                          >
                            <Square className="h-3.5 w-3.5" /> Cancel
                          </button>
                          <button
                            type="button"
                            className={buttonClass}
                            disabled={isBusy}
                            onClick={() => {
                              setRedirectId(redirectId === task.id ? null : task.id);
                              setRedirectText("");
                            }}
                          >
                            Redirect
                          </button>
                        </>
                      )}
                    </div>
                    {redirectId === task.id && (
                      <form
                        className="flex gap-1.5 pt-1"
                        onSubmit={(e) => {
                          e.preventDefault();
                          if (!redirectText.trim()) return;
                          void store.performAction(task.id, "redirect", redirectText.trim()).then(() => {
                            setRedirectId(null);
                            setRedirectText("");
                          });
                        }}
                      >
                        <input
                          className={fieldClass}
                          value={redirectText}
                          onChange={(e) => setRedirectText(e.target.value)}
                          placeholder="Additional instructions…"
                        />
                        <button type="submit" className={primaryClass} disabled={isBusy}>
                          <Send className="h-3.5 w-3.5" />
                        </button>
                      </form>
                    )}
                  </div>
                );
              })}
            </section>
          </div>
        )}

        {store.tab === "activity" && (
          <div className="space-y-2">
            {store.activity.length === 0 && <p className="text-xs text-mute">No agent activity recorded yet.</p>}
            {store.activity.map((item) => (
              <div key={item.id} className="rounded-xl border border-line bg-white p-3">
                <div className="flex items-center justify-between text-xs text-mute">
                  <span className="font-medium text-paper">{item.agent.replace(/_/g, " ")}</span>
                  <span>{item.status.replace(/_/g, " ")}</span>
                </div>
                <p className="mt-1 text-sm">{item.message}</p>
              </div>
            ))}
          </div>
        )}

        {store.tab === "memory" && (
          <div className="space-y-3">
            <p className="text-xs text-mute">
              Verified experiment outcomes and fixes are clearly separated from unverified AI suggestions.
            </p>
            {store.memory.length === 0 && <p className="text-xs text-mute">No research memory items saved yet.</p>}
            {store.memory.map((item) => (
              <div key={item.id} className="rounded-xl border border-line bg-white p-3">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                      item.verified
                        ? "border-ok/30 bg-ok/15 text-ok"
                        : "border-focus/30 bg-lime/25 text-focus"
                    }`}
                  >
                    {item.verified ? <ShieldAlert className="h-3 w-3" /> : <Sparkles className="h-3 w-3" />}
                    {item.verified ? "Verified result" : "AI suggestion (unverified)"}
                  </span>
                  <span className="text-[11px] text-mute">{item.kind.replace(/_/g, " ")}</span>
                </div>
                <p className="mt-1.5 font-medium">{item.title}</p>
                <p className="mt-0.5 text-xs text-mute">{item.detail}</p>
                {item.tags.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {item.tags.map((tag) => (
                      <span key={tag} className="rounded-full bg-subtle px-2 py-0.5 text-[11px] text-mute">
                        #{tag}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}
