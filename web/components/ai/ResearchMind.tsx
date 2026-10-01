"use client";

import { FormEvent, useEffect, useState } from "react";
import { api, type Suggestions } from "@/lib/api";
import { buttonClass, fieldClass, primaryClass } from "@/lib/ui";
import { useWorkspace } from "@/store/workspace";

export const MIND_EVENT = "poyon-mind";

type Citation = { node_id?: string; title?: string; n?: number };

export function ResearchMind() {
  const workspace = useWorkspace((state) => state.workspace);
  const openWorkspace = useWorkspace((state) => state.openWorkspace);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const [enabled, setEnabled] = useState(false);
  const [open, setOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [answer, setAnswer] = useState("");
  const [citations, setCitations] = useState<Citation[]>([]);
  const [busy, setBusy] = useState(false);
  const [suggestions, setSuggestions] = useState<Suggestions>({ edges: [], groups: [] });
  const [narrative, setNarrative] = useState("");
  const [report, setReport] = useState("");

  useEffect(() => {
    let live = true;
    void api
      .health()
      .then((health) => {
        if (live) setEnabled(Boolean(health.ai));
      })
      .catch(() => {
        if (live) setEnabled(false);
      });
    return () => {
      live = false;
    };
  }, [workspace?.id]);

  useEffect(() => {
    const openDrawer = () => setOpen(true);
    window.addEventListener(MIND_EVENT, openDrawer);
    return () => window.removeEventListener(MIND_EVENT, openDrawer);
  }, []);

  useEffect(() => {
    if (!enabled || !workspace) return;
    void api.suggestions(workspace.id).then(setSuggestions).catch(() => undefined);
  }, [enabled, workspace]);

  if (!enabled || !workspace) return notice ? <Notice text={notice} onClose={() => setNotice(null)} /> : null;

  async function ask(event: FormEvent) {
    event.preventDefault();
    const message = question.trim();
    if (!message || !workspace) return;
    setBusy(true);
    setAnswer("");
    setCitations([]);
    try {
      const response = await fetch(`/api/ai/workspaces/${workspace.id}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, conversation_id: conversationId }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.error === "ai_unavailable" ? "AI is unavailable right now. The desk still works." : "Chat failed");
      }
      const text = await response.text();
      let next = "";
      let cites: Citation[] = [];
      for (const block of text.split("\n\n")) {
        let kind = "message";
        let data = "";
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) kind = line.slice(6).trim();
          if (line.startsWith("data:")) data += line.slice(5).trim();
        }
        if (!data) continue;
        const payload = JSON.parse(data) as { text?: string; citations?: Citation[]; conversation_id?: string };
        if (kind === "token" && payload.text) next += payload.text;
        if (kind === "citations" && payload.citations) cites = payload.citations;
        if (kind === "done" && payload.conversation_id) setConversationId(payload.conversation_id);
      }
      setAnswer(next.trim());
      setCitations(cites);
      setQuestion("");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "AI is unavailable right now. The desk still works.");
    } finally {
      setBusy(false);
    }
  }

  async function organize() {
    if (!workspace) return;
    setBusy(true);
    try {
      await api.analyze(workspace.id);
      setSuggestions(await api.suggestions(workspace.id));
      await openWorkspace(workspace.id);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "AI is unavailable right now. The desk still works.");
    } finally {
      setBusy(false);
    }
  }

  async function decide(id: string, accept: boolean) {
    if (!workspace) return;
    try {
      if (accept) await api.acceptSuggestion(id);
      else await api.dismissSuggestion(id);
      setSuggestions(await api.suggestions(workspace.id));
      await openWorkspace(workspace.id);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not update that suggestion.");
    }
  }

  async function loadInsights() {
    if (!workspace) return;
    setBusy(true);
    try {
      const view = await api.insights(workspace.id);
      setNarrative(formatNarrative(view.narrative));
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "AI is unavailable right now. The desk still works.");
    } finally {
      setBusy(false);
    }
  }

  async function writeReport() {
    if (!workspace) return;
    setBusy(true);
    setReport("");
    try {
      const response = await fetch(`/api/ai/workspaces/${workspace.id}/report`, { method: "POST" });
      if (!response.ok) throw new Error("AI is unavailable right now. The desk still works.");
      const text = await response.text();
      let markdown = "";
      for (const block of text.split("\n\n")) {
        let kind = "message";
        let data = "";
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) kind = line.slice(6).trim();
          if (line.startsWith("data:")) data += line.slice(5).trim();
        }
        if (!data) continue;
        const payload = JSON.parse(data) as { text?: string };
        if (kind === "token" && payload.text) markdown += payload.text;
      }
      setReport(markdown);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "AI is unavailable right now. The desk still works.");
    } finally {
      setBusy(false);
    }
  }

  const pending = suggestions.edges.length + suggestions.groups.length;

  return (
    <>
      {notice && <Notice text={notice} onClose={() => setNotice(null)} />}
      <button className={`${buttonClass} fixed bottom-4 right-4 z-30`} type="button" onClick={() => setOpen((value) => !value)}>
        Mind{pending > 0 ? ` · ${pending}` : ""}
      </button>
      {open && (
        <aside className="fixed bottom-16 right-4 z-30 flex max-h-[70vh] w-[min(380px,calc(100vw-2rem))] flex-col gap-3 overflow-auto rounded-2xl border border-line bg-panel p-3 shadow-card">
          <div className="flex items-center justify-between">
            <p className="font-serif text-xl">Research mind</p>
            <button className="text-mute" type="button" onClick={() => setOpen(false)} aria-label="Close mind">
              ×
            </button>
          </div>
          <form className="flex flex-col gap-2" onSubmit={ask}>
            <textarea
              className={`${fieldClass} min-h-16 resize-none`}
              value={question}
              placeholder="Ask about the sources in this workspace"
              aria-label="Ask the research mind"
              onChange={(event) => setQuestion(event.target.value)}
            />
            <button className={primaryClass} type="submit" disabled={busy || !question.trim()}>
              Ask
            </button>
          </form>
          {answer && <p className="whitespace-pre-wrap text-sm">{answer}</p>}
          {citations.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {citations.map((cite, index) => (
                <button
                  key={`${cite.node_id ?? "cite"}-${index}`}
                  className="rounded-full bg-lime px-2 py-0.5 text-xs text-ink"
                  type="button"
                  onClick={() => cite.node_id && focusOnNode(cite.node_id)}
                >
                  {cite.title || `Source ${cite.n ?? index + 1}`}
                </button>
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button className={buttonClass} type="button" disabled={busy} onClick={() => void organize()}>
              Suggest links
            </button>
            <button className={buttonClass} type="button" disabled={busy} onClick={() => void loadInsights()}>
              Insights
            </button>
            <button className={buttonClass} type="button" disabled={busy} onClick={() => void writeReport()}>
              Report
            </button>
          </div>
          {suggestions.edges.map((edge) => (
            <div key={edge.id} className="rounded-xl border border-dashed border-lime/50 p-2 text-sm">
              <p>{edge.reason || edge.label || "Suggested link"}</p>
              <div className="mt-2 flex gap-2">
                <button className={primaryClass} type="button" onClick={() => void decide(edge.id, true)}>
                  Accept
                </button>
                <button className={buttonClass} type="button" onClick={() => void decide(edge.id, false)}>
                  Dismiss
                </button>
              </div>
            </div>
          ))}
          {suggestions.groups.map((group) => (
            <div key={group.id} className="rounded-xl border border-dashed border-lime/50 p-2 text-sm">
              <p>Group · {group.name}</p>
              <div className="mt-2 flex gap-2">
                <button className={primaryClass} type="button" onClick={() => void decide(group.id, true)}>
                  Accept
                </button>
                <button className={buttonClass} type="button" onClick={() => void decide(group.id, false)}>
                  Dismiss
                </button>
              </div>
            </div>
          ))}
          {narrative && <p className="whitespace-pre-wrap text-sm text-paper/90">{narrative}</p>}
          {report && <pre className="whitespace-pre-wrap font-sans text-sm">{report}</pre>}
        </aside>
      )}
    </>
  );
}

function formatNarrative(value: string | Record<string, string[]> | undefined) {
  if (!value) return "";
  if (typeof value === "string") return value;
  return Object.entries(value)
    .filter((entry) => Array.isArray(entry[1]) && entry[1].length > 0)
    .map(([key, items]) => `${key.replaceAll("_", " ")}: ${items.join(", ")}`)
    .join("\n");
}

function Notice({ text, onClose }: { text: string; onClose: () => void }) {
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-4 z-40 flex justify-center px-3">
      <div className="pointer-events-auto flex items-center gap-3 rounded-full border border-line bg-panel px-3 py-1.5 text-sm shadow-card">
        <span>{text}</span>
        <button className="text-mute" type="button" onClick={onClose} aria-label="Dismiss notice">
          ×
        </button>
      </div>
    </div>
  );
}
