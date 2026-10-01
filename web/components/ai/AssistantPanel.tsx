"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { Check, Download, FileText, Lightbulb, MessageSquare, Network, Sparkles, X } from "lucide-react";
import { buttonClass, fieldClass, primaryClass } from "@/lib/ui";
import { relationLabel } from "@/lib/categories";
import { useAi, type AiTab } from "@/store/ai";
import { useWorkspace } from "@/store/workspace";
import { renderToStaticMarkup } from "react-dom/server";
import { Markdown } from "./Markdown";
import { ComparisonChart, ReportCharts } from "./ReportCharts";

const TABS: { id: AiTab; label: string; icon: typeof Sparkles }[] = [
  { id: "chat", label: "Assistant", icon: MessageSquare },
  { id: "suggestions", label: "Suggestions", icon: Network },
  { id: "insights", label: "Insights", icon: Lightbulb },
  { id: "report", label: "Report", icon: FileText },
];

const STARTERS = [
  "What are the main topics in this research?",
  "Find relationships between these pages.",
  "What information appears to be missing?",
  "Summarize my research.",
];

const AGENT_LABEL: Record<string, string> = {
  page_understanding: "Page Understanding",
  graph_organization: "Graph Organization",
  research_assistant: "Research Assistant",
  report: "Report",
};

export function AssistantPanel() {
  const workspace = useWorkspace((state) => state.workspace);
  const ai = useAi();
  const pending = ai.suggestions.edges.length + ai.suggestions.groups.length;

  useEffect(() => {
    if (workspace) void ai.init(workspace.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspace?.id]);

  if (!workspace || ai.enabled === false) return null;

  return (
    <>
      {ai.open && (
        <aside
          className="fixed inset-y-0 right-0 z-40 flex w-[min(460px,100vw)] flex-col border-l border-line bg-panel shadow-card"
          aria-label="Research assistant"
        >
          <header className="flex items-center justify-between border-b border-line px-4 py-3">
            <div>
              <p className="flex items-center gap-1.5 text-base font-semibold">
                <Sparkles className="h-4 w-4 text-focus" /> Research assistant
              </p>
              <p className="text-xs text-mute">
                Using “{workspace.name}” as context
                {ai.offline && " · offline mode"}
              </p>
            </div>
            <button type="button" className="rounded-md p-1.5 text-mute hover:bg-subtle" onClick={ai.closePanel} aria-label="Close assistant">
              <X className="h-4 w-4" />
            </button>
          </header>
          <nav className="flex gap-1 border-b border-line px-3 py-2" aria-label="Assistant sections">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                aria-pressed={ai.tab === id}
                className={`flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm ${ai.tab === id ? "bg-lime/25 font-medium text-focus" : "text-mute hover:bg-subtle"}`}
                onClick={() => ai.setTab(id)}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
                {id === "suggestions" && pending > 0 && <span className="rounded-full bg-accent px-1.5 text-[10px] text-onaccent">{pending}</span>}
              </button>
            ))}
          </nav>
          {ai.offline && (
            <p className="border-b border-line bg-amber-50 px-4 py-2 text-xs text-amber-900">
              No LLM key is configured, so answers are extracted from your sources. Set <code>LLM_API_KEY</code> on the backend for full AI answers.
            </p>
          )}
          {ai.notice && (
            <p className="flex items-start justify-between gap-2 border-b border-line bg-red-50 px-4 py-2 text-sm text-red-800" role="alert">
              <span>{ai.notice}</span>
              <button type="button" onClick={() => ai.setNotice(null)} aria-label="Dismiss">
                <X className="h-3.5 w-3.5" />
              </button>
            </p>
          )}
          <div className="min-h-0 flex-1 overflow-auto">
            {ai.tab === "chat" && <ChatTab />}
            {ai.tab === "suggestions" && <SuggestionsTab />}
            {ai.tab === "insights" && <InsightsTab />}
            {ai.tab === "report" && <ReportTab />}
          </div>
        </aside>
      )}
    </>
  );
}

function ChatTab() {
  const { messages, busy, ask } = useAi();
  const nodes = useWorkspace((state) => state.nodes);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const openPanel = useAi((state) => state.openPanel);
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, busy]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    setDraft("");
    void ask(text);
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 space-y-4 overflow-auto px-4 py-4">
        {messages.length === 0 && (
          <div>
            <p className="text-sm text-mute">
              {nodes.length === 0
                ? "This workspace has no pages yet. Collect tabs with the extension, then ask about them."
                : "Ask about the pages, notes, tags, groups and connections in this workspace."}
            </p>
            {nodes.length > 0 && (
              <div className="mt-3 flex flex-col gap-2">
                {STARTERS.map((text) => (
                  <button key={text} type="button" className={`${buttonClass} justify-start text-left`} onClick={() => void ask(text)}>
                    {text}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {messages.map((message) =>
          message.role === "user" ? (
            <div key={message.id}>
              <p className="mb-1 text-xs font-medium text-mute">You</p>
              <p className="rounded-xl bg-lime/25 px-3 py-2 text-sm">{message.text}</p>
            </div>
          ) : (
            <div key={message.id}>
              <p className="mb-1 text-xs font-medium text-mute">AI</p>
              <div className={`rounded-xl border px-3 py-2 ${message.error ? "border-red-200 bg-red-50 text-red-800" : "border-line bg-white"}`}>
                <Markdown text={message.text} />
                {message.hasReport && (
                  <button type="button" className="mt-2 text-sm font-medium text-focus hover:underline" onClick={() => openPanel("report")}>
                    Open the generated report →
                  </button>
                )}
              </div>
              {message.fallback && <p className="mt-1 text-[11px] text-clay">The AI model did not respond (quota or network), so this answer was extracted from your sources offline.</p>}
              {message.citations && message.citations.length > 0 && (
                <div className="mt-2">
                  <p className="mb-1 text-xs text-mute">Sources</p>
                  <div className="flex flex-wrap gap-1.5">
                    {message.citations.map((cite, index) => (
                      <button
                        key={`${cite.node_id}-${index}`}
                        type="button"
                        title={cite.snippet}
                        className="rounded-full border border-focus/30 bg-lime/25 px-2 py-0.5 text-xs text-focus hover:bg-lime/50"
                        onClick={() => cite.node_id && nodes.some((n) => n.id === cite.node_id) && focusOnNode(cite.node_id)}
                      >
                        [{cite.n ?? index + 1}] {cite.title}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              {message.agents && message.agents.length > 0 && (
                <p className="mt-2 text-[11px] text-mute">
                  Agents: {message.agents.map((agent) => AGENT_LABEL[agent] ?? agent).join(" → ")}
                  {message.tools && message.tools.length > 0 && ` · tools: ${message.tools.join(", ")}`}
                </p>
              )}
            </div>
          ),
        )}
        {busy === "ask" && <p className="text-sm text-mute">Working through your sources…</p>}
        <div ref={end} />
      </div>
      <form className="border-t border-line p-3" onSubmit={submit}>
        <div className="flex gap-2">
          <input
            className={fieldClass}
            value={draft}
            placeholder="Ask about your research..."
            aria-label="Ask about your research"
            onChange={(event) => setDraft(event.target.value)}
          />
          <button className={primaryClass} type="submit" disabled={!draft.trim() || Boolean(busy)}>
            Send
          </button>
        </div>
      </form>
    </div>
  );
}

function SuggestionsTab() {
  const { suggestions, busy, decide, decideAll, ask } = useAi();
  const nodes = useWorkspace((state) => state.nodes);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const total = suggestions.edges.length + suggestions.groups.length;

  return (
    <div className="space-y-3 px-4 py-4">
      <p className="text-xs text-mute">
        Suggested by AI. Nothing is added to your graph until you accept it, and your own connections always take priority.
      </p>
      <button className={primaryClass} type="button" disabled={Boolean(busy) || nodes.length < 2} onClick={() => void ask("Organize these pages and find related sources.")}>
        <Network className="h-4 w-4" />
        {busy === "ask" ? "Analysing…" : "Find relationships"}
      </button>
      {total > 1 && (
        <div className="flex gap-2">
          <button className={buttonClass} type="button" disabled={Boolean(busy)} onClick={() => void decideAll(true)}>
            <Check className="h-4 w-4" /> Accept all ({total})
          </button>
          <button className={buttonClass} type="button" disabled={Boolean(busy)} onClick={() => void decideAll(false)}>
            Dismiss all
          </button>
        </div>
      )}
      {total === 0 && <p className="text-sm text-mute">No pending suggestions.</p>}
      {suggestions.edges.map((edge) => (
        <div key={edge.id} className="rounded-xl border border-dashed border-focus/50 bg-lime/25 p-3 text-sm">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-focus">Suggested connection · {relationLabel(edge.relation)}</p>
          <p className="mt-1 font-medium">
            <button type="button" className="hover:underline" onClick={() => focusOnNode(edge.source_id)}>{edge.source_title}</button>
            <span className="mx-1.5 text-mute">↔</span>
            <button type="button" className="hover:underline" onClick={() => focusOnNode(edge.target_id)}>{edge.target_title}</button>
          </p>
          <p className="mt-1 text-mute">Reason: {edge.reason}</p>
          <div className="mt-2 flex gap-2">
            <button className={primaryClass} type="button" disabled={Boolean(busy)} onClick={() => void decide(edge.id, true)}>Accept</button>
            <button className={buttonClass} type="button" disabled={Boolean(busy)} onClick={() => void decide(edge.id, false)}>Reject</button>
          </div>
        </div>
      ))}
      {suggestions.groups.map((group) => (
        <div key={group.id} className="rounded-xl border border-dashed border-focus/50 bg-lime/25 p-3 text-sm">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-focus">Suggested group</p>
          <p className="mt-1 font-medium">{group.name}</p>
          <p className="mt-1 text-mute">{group.member_titles.join(" · ")}</p>
          <div className="mt-2 flex gap-2">
            <button className={primaryClass} type="button" disabled={Boolean(busy)} onClick={() => void decide(group.id, true)}>Accept</button>
            <button className={buttonClass} type="button" disabled={Boolean(busy)} onClick={() => void decide(group.id, false)}>Reject</button>
          </div>
        </div>
      ))}
    </div>
  );
}

function InsightsTab() {
  const { insights, busy, loadInsights } = useAi();
  const nodes = useWorkspace((state) => state.nodes);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const title = (id: string) => nodes.find((node) => node.id === id)?.title ?? id;
  const link = (id: string) => (
    <button key={id} type="button" className="mr-2 text-focus hover:underline" onClick={() => focusOnNode(id)}>
      {title(id)}
    </button>
  );

  return (
    <div className="space-y-4 px-4 py-4">
      <button className={primaryClass} type="button" disabled={Boolean(busy) || nodes.length === 0} onClick={() => void loadInsights()}>
        <Lightbulb className="h-4 w-4" />
        {busy === "insights" ? "Analysing…" : insights ? "Refresh insights" : "Analyse graph"}
      </button>
      {!insights && <p className="text-sm text-mute">Find clusters, hub pages, isolated sources and possible gaps in this workspace.</p>}
      {insights && (
        <>
          <section>
            <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-mute">From your graph</p>
            <p className="text-sm"><strong>Clusters:</strong> {insights.metrics.components.filter((c) => c.length > 1).length}</p>
            <p className="text-sm"><strong>Most connected:</strong> {insights.metrics.hubs.length ? insights.metrics.hubs.map(link) : "none yet"}</p>
            <p className="text-sm"><strong>Isolated sources:</strong> {insights.metrics.isolated.length ? insights.metrics.isolated.map(link) : "none"}</p>
          </section>
          <section className="rounded-xl border border-dashed border-focus/50 bg-lime/25 p-3">
            <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-focus">AI suggestions · not verified facts</p>
            {insights.narrative.key_clusters.length > 0 && (
              <>
                <p className="mt-1 text-sm font-medium">Research clusters</p>
                <ul className="ml-4 list-disc text-sm">{insights.narrative.key_clusters.map((item) => <li key={item}>{item}</li>)}</ul>
              </>
            )}
            <p className="mt-2 text-sm font-medium">Possible gaps or questions</p>
            {insights.narrative.potential_gaps.length ? (
              <ul className="ml-4 list-disc text-sm">{insights.narrative.potential_gaps.map((item) => <li key={item}>{item}</li>)}</ul>
            ) : (
              <p className="text-sm text-mute">Nothing the collected sources clearly point to.</p>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function ReportTab() {
  const { report, reportSources, reportData, busy, generateReport } = useAi();
  const nodes = useWorkspace((state) => state.nodes);
  const workspace = useWorkspace((state) => state.workspace);
  const edges = useWorkspace((state) => state.edges);
  const groups = useWorkspace((state) => state.groups);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const [copied, setCopied] = useState(false);
  const [ask, setAsk] = useState("");

  const graphUrl = (nodeId: string) => `${window.location.origin}/w/${workspace?.id}?focus=${nodeId}`;
  const citeIn = (n: number) => {
    const src = reportSources.find((s) => s.n === n);
    return src ? { href: graphUrl(src.node_id), onClick: () => focusOnNode(src.node_id) } : null;
  };
  const citeOut = (n: number) => {
    const src = reportSources.find((s) => s.n === n);
    return src ? { href: graphUrl(src.node_id) } : null;
  };
  const slug = (workspace?.name ?? "research").toLowerCase().replace(/[^a-z0-9]+/g, "-");

  const staticHtml = () =>
    renderToStaticMarkup(
      <div style={{ fontFamily: "system-ui, sans-serif", color: "#20261f", background: "#fff", padding: 24, maxWidth: 780 }}>
        <h1>{workspace?.name}</h1>
        {reportData && <ComparisonChart data={reportData} />}
        <ReportCharts pages={nodes} edges={edges} groups={groups} />
        <Markdown text={report} cite={citeOut} />
        <p style={{ fontSize: 11, color: "#626b60" }}>Footnote numbers link back to the source node in the Weave graph.</p>
      </div>,
    );
  const save = (blob: Blob, name: string) => {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
  };
  async function downloadPdf() {
    const holder = document.createElement("div");
    holder.innerHTML = staticHtml();
    const html2pdf = (await import("html2pdf.js")).default;
    await html2pdf().set({ margin: 10, filename: `${slug}-report.pdf`, image: { type: "jpeg", quality: 0.95 }, html2canvas: { scale: 2, useCORS: true }, jsPDF: { unit: "mm", format: "a4" } }).from(holder).save();
  }

  return (
    <div className="space-y-3 px-4 py-4">
      <label className="block text-xs text-mute" htmlFor="report-focus">Optional: ask the report to compare something (for example “compare WinRAR and OpenAI by profit”)</label>
      <input id="report-focus" className={fieldClass} value={ask} placeholder="Compare… (optional)" onChange={(e) => setAsk(e.target.value)} />
      <div className="flex flex-wrap gap-2">
        <button className={primaryClass} type="button" disabled={Boolean(busy) || nodes.length === 0} onClick={() => void generateReport(ask)}>
          <FileText className="h-4 w-4" />
          {busy === "report" ? "Writing report…" : report ? "Regenerate report" : "Generate report"}
        </button>
        {report && (
          <>
            <button className={buttonClass} type="button" onClick={() => { void navigator.clipboard.writeText(report).then(() => setCopied(true)); setTimeout(() => setCopied(false), 1500); }}>{copied ? "Copied" : "Copy"}</button>
            <button className={buttonClass} type="button" onClick={() => save(new Blob([report], { type: "text/markdown" }), `${slug}-report.md`)}><Download className="h-4 w-4" /> .md</button>
            <button className={buttonClass} type="button" onClick={() => save(new Blob([`<!doctype html><meta charset="utf-8"><title>${workspace?.name}</title><body style="background:#f4f5ef">${staticHtml()}</body>`], { type: "text/html" }), `${slug}-report.html`)}><Download className="h-4 w-4" /> .html</button>
            <button className={buttonClass} type="button" onClick={() => void downloadPdf()}><Download className="h-4 w-4" /> PDF</button>
          </>
        )}
      </div>
      {!report && <p className="text-sm text-mute">Builds a report from your sources, graph, notes, tags and topics. Footnotes link back to the source node in the graph.</p>}
      {reportData && reportData.series.length > 0 && (
        <div className="rounded-xl border border-line bg-white p-4"><ComparisonChart data={reportData} /></div>
      )}
      {(report || nodes.length > 0) && (
        <div className="rounded-xl border border-line bg-white p-4">
          <ReportCharts pages={nodes} edges={edges} groups={groups} />
        </div>
      )}
      {report && (
        <div className="rounded-xl border border-line bg-white p-4">
          <Markdown text={report} cite={citeIn} />
        </div>
      )}
    </div>
  );
}
