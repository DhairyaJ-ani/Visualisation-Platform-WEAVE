"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { Bot, Box, Download, FlaskConical, LayoutGrid, Link2, List, MousePointer2, Network, Plus, Rows3, Search, Image as ImageIcon, Shapes, Sparkles } from "lucide-react";
import { CATEGORIES, GROUP_COLORS } from "@/lib/categories";
import { KINDS } from "@/lib/kinds";
import { api, downloadExport } from "@/lib/api";
import { useAgents } from "@/store/agents";
import { useAi } from "@/store/ai";
import { useExperiments } from "@/store/experiments";
import { groupMatches, pageMatches } from "@/lib/search";
import { buttonClass, fieldClass, primaryClass } from "@/lib/ui";
import { useWorkspace } from "@/store/workspace";

export function Toolbar({
  onOpenSidebar,
  onOpenInspector,
}: {
  onOpenSidebar: () => void;
  onOpenInspector: () => void;
}) {
  const workspace = useWorkspace((state) => state.workspace);
  const pages = useWorkspace((state) => state.nodes);
  const groups = useWorkspace((state) => state.groups);
  const query = useWorkspace((state) => state.query);
  const setQuery = useWorkspace((state) => state.setQuery);
  const categoryFilter = useWorkspace((state) => state.categoryFilter);
  const setCategoryFilter = useWorkspace((state) => state.setCategoryFilter);
  const kindFilter = useWorkspace((state) => state.kindFilter);
  const setKindFilter = useWorkspace((state) => state.setKindFilter);
  const view = useWorkspace((state) => state.view);
  const setView = useWorkspace((state) => state.setView);
  const selectMode = useWorkspace((state) => state.selectMode);
  const setSelectMode = useWorkspace((state) => state.setSelectMode);
  const arrange = useWorkspace((state) => state.arrange);
  const edges = useWorkspace((state) => state.edges);
  const focusGroupId = useWorkspace((state) => state.focusGroupId);
  const setFocusGroup = useWorkspace((state) => state.setFocusGroup);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const focusOnGroup = useWorkspace((state) => state.focusOnGroup);
  const selection = useWorkspace((state) => state.selection);
  const createGroup = useWorkspace((state) => state.createGroup);
  const addPage = useWorkspace((state) => state.addPage);
  const linkCount = edges.filter((edge) => (edge.status ?? "active") === "active").length;
  const groupCount = groups.filter((group) => (group.status ?? "active") === "active").length;
  const [grouping, setGrouping] = useState(false);
  const [groupName, setGroupName] = useState("Group");
  const [groupColor, setGroupColor] = useState(GROUP_COLORS[0]);
  const [adding, setAdding] = useState(false);
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [newCategory, setNewCategory] = useState("reference");
  const [searchOpen, setSearchOpen] = useState(false);

  const aiEnabled = useAi((state) => state.enabled);
  const openAssistant = useAi((state) => state.openPanel);
  const pendingSuggestions = useAi((state) => state.suggestions.edges.length + state.suggestions.groups.length);
  const openExperiments = useExperiments((state) => state.openPanel);
  const experimentCount = useExperiments((state) => state.experiments.length);
  const openAgents = useAgents((state) => state.openPanel);
  const pendingApprovals = useAgents((state) => state.tasks.filter((t) => t.status === "awaiting_approval" || t.requires_approval).length);
  const [contentHits, setContentHits] = useState<{ id: string; title: string; subtitle: string }[]>([]);

  // Captured page text and AI topics live on the server; search them there and merge with the instant local matches.
  useEffect(() => {
    const term = query.trim();
    if (!term || !workspace) {
      setContentHits([]);
      return;
    }
    let live = true;
    const timer = window.setTimeout(() => {
      api
        .search(term)
        .then((rows) => {
          if (live) setContentHits(rows.filter((row) => row.kind === "node" && row.workspace_id === workspace.id));
        })
        .catch(() => undefined);
    }, 250);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [query, workspace]);

  const hits = useMemo(() => {
    if (!query.trim()) return [];
    const pageHits = pages
      .filter((page) => pageMatches(page, query, null, groups.find((group) => group.id === page.group_id)?.name ?? ""))
      .slice(0, 6)
      .map((page) => ({ kind: "node" as const, id: page.id, title: page.title, subtitle: page.domain }));
    const groupHits = groups
      .filter((group) => groupMatches(group, query))
      .slice(0, 3)
      .map((group) => ({ kind: "group" as const, id: group.id, title: group.name, subtitle: "Group" }));
    const seen = new Set(pageHits.map((hit) => hit.id));
    const extra = contentHits
      .filter((hit) => !seen.has(hit.id) && pages.some((page) => page.id === hit.id))
      .slice(0, 6)
      .map((hit) => ({ kind: "node" as const, id: hit.id, title: hit.title, subtitle: hit.subtitle }));
    return [...groupHits, ...pageHits, ...extra];
  }, [contentHits, groups, pages, query]);

  async function onCreateGroup(event: FormEvent) {
    event.preventDefault();
    const selected = pages.filter((page) => selection.nodeIds.includes(page.id));
    if (selected.length === 0) return;
    const minX = Math.min(...selected.map((page) => page.x));
    const minY = Math.min(...selected.map((page) => page.y));
    const maxX = Math.max(...selected.map((page) => page.x));
    const maxY = Math.max(...selected.map((page) => page.y));
    const x = minX - 28;
    const y = minY - 58;
    await createGroup({
      name: groupName.trim() || "Group",
      color: groupColor,
      nodeIds: selected.map((page) => page.id),
      x,
      y,
      width: Math.max(320, maxX + 240 + 28 - x),
      height: Math.max(220, maxY + 170 + 36 - y),
    });
    setGrouping(false);
    setGroupName("Group");
  }

  async function onAddPage(event: FormEvent) {
    event.preventDefault();
    if (!url.trim()) return;
    const created = await addPage({ url: url.trim(), title: title.trim(), category: newCategory });
    if (created) {
      setUrl("");
      setTitle("");
      setNewCategory("reference");
      setAdding(false);
    }
  }

  async function onExport(format: "json" | "md" | "obsidian" | "bibtex" | "apa") {
    if (!workspace) return;
    try {
      await downloadExport(workspace.id, format, workspace.name);
    } catch (error) {
      useWorkspace.setState({ error: error instanceof Error ? error.message : "Export failed" });
    }
  }

  return (
    <header className="toolbar relative z-20 flex flex-wrap items-center gap-2 border-b border-line bg-ink/95 px-3 py-2">
      <button className={`${buttonClass} min-[1081px]:hidden`} onClick={onOpenSidebar} type="button">
        Maps
      </button>
      <div className="relative min-w-[200px] flex-1">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-mute" />
        <input
          className={`${fieldClass} pl-8`}
          value={query}
          placeholder="Search titles, notes, tags, topics, page text"
          aria-label="Search this workspace"
          onChange={(event) => {
            setQuery(event.target.value);
            setSearchOpen(true);
          }}
          onFocus={() => setSearchOpen(true)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && hits[0]) {
              event.preventDefault();
              if (hits[0].kind === "group") focusOnGroup(hits[0].id);
              else focusOnNode(hits[0].id);
              setSearchOpen(false);
            }
            if (event.key === "Escape") setSearchOpen(false);
          }}
        />
        {searchOpen && query.trim() && (
          <div className="absolute left-0 right-0 top-full z-30 mt-1 overflow-hidden rounded-xl border border-line bg-panel shadow-card">
            {hits.length === 0 && <p className="px-3 py-2 text-sm text-mute">Nothing matches.</p>}
            {hits.map((hit) => (
              <button
                key={`${hit.kind}-${hit.id}`}
                className="block w-full px-3 py-2 text-left hover:bg-card"
                type="button"
                onClick={() => {
                  if (hit.kind === "group") focusOnGroup(hit.id);
                  else focusOnNode(hit.id);
                  setSearchOpen(false);
                }}
              >
                <span className="block text-sm">{hit.title}</span>
                <span className="text-xs text-mute">{hit.subtitle}</span>
              </button>
            ))}
          </div>
        )}
      </div>
      <select
        className={fieldClass}
        style={{ width: "auto" }}
        aria-label="Filter by type"
        value={kindFilter ?? ""}
        onChange={(event) => setKindFilter(event.target.value || null)}
      >
        <option value="">All types</option>
        {KINDS.map((item) => (
          <option key={item.id} value={item.id}>
            {item.label}
          </option>
        ))}
      </select>
      <select
        className={fieldClass}
        style={{ width: "auto" }}
        aria-label="Filter by category"
        value={categoryFilter ?? ""}
        onChange={(event) => setCategoryFilter(event.target.value || null)}
      >
        <option value="">All categories</option>
        {CATEGORIES.map((category) => (
          <option key={category.id} value={category.id}>
            {category.label}
          </option>
        ))}
      </select>
      <select
        className={fieldClass}
        style={{ width: "auto" }}
        aria-label="Focus a group"
        value={focusGroupId ?? ""}
        onChange={(event) => {
          const value = event.target.value;
          if (!value) setFocusGroup(null);
          else focusOnGroup(value);
        }}
      >
        <option value="">Entire map</option>
        {groups.filter((group) => group.status !== "suggested" && group.status !== "dismissed").map((group) => (
          <option key={group.id} value={group.id}>
            {group.name}
          </option>
        ))}
      </select>
      <div className="flex rounded-lg border border-line p-0.5">
        {(
          [
            ["graph", Network, "Graph"],
            ["3d", Box, "3D neurons"],
            ["list", List, "List"],
            ["grid", LayoutGrid, "Grid"],
          ] as const
        ).map(([id, Icon, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={view === id}
            title={label}
            className={`rounded-md px-2 py-1.5 ${view === id ? "bg-accent text-onaccent" : "text-mute hover:text-paper"}`}
            onClick={() => setView(id)}
          >
            <Icon className="h-4 w-4" aria-hidden="true" />
            <span className="sr-only">{label}</span>
          </button>
        ))}
      </div>
      {grouping ? (
        <form className="flex flex-wrap items-center gap-1.5" onSubmit={onCreateGroup}>
          <input className={fieldClass} style={{ width: 140 }} value={groupName} aria-label="Group name" onChange={(event) => setGroupName(event.target.value)} />
          <div className="flex gap-1" aria-label="Group color">
            {GROUP_COLORS.map((color) => (
              <button
                key={color}
                type="button"
                aria-label={`Use color ${color}`}
                className={`h-6 w-6 rounded-full border ${groupColor === color ? "border-lime" : "border-transparent"}`}
                style={{ background: color }}
                onClick={() => setGroupColor(color)}
              />
            ))}
          </div>
          <button className={primaryClass} type="submit">
            Create
          </button>
          <button className={buttonClass} type="button" onClick={() => setGrouping(false)}>
            Cancel
          </button>
        </form>
      ) : (
        <button className={buttonClass} type="button" disabled={selection.nodeIds.length === 0} onClick={() => setGrouping(true)}>
          <Shapes className="h-4 w-4" />
          Group
        </button>
      )}
      <button
        className={`${buttonClass} ${selectMode ? "border-lime text-focus" : ""}`}
        type="button"
        aria-pressed={selectMode}
        onClick={() => setSelectMode(!selectMode)}
      >
        <MousePointer2 className="h-4 w-4" />
        Select
      </button>
      <button
        className={buttonClass}
        type="button"
        disabled={groups.length === 0}
        title="Find themed backdrops for groups that have none"
        onClick={async () => {
          if (!workspace) return;
          useWorkspace.setState({ status: "Searching for backdrops…" });
          const r = await api.fillBackgrounds(workspace.id).catch(() => ({ added: 0 }));
          await useWorkspace.getState().refresh();
          useWorkspace.setState({ status: r.added ? `Added ${r.added} backdrop(s)` : "No new backdrops found" });
        }}
      >
        <ImageIcon className="h-4 w-4" />
        Backdrops
      </button>
      <button className={buttonClass} type="button" disabled={pages.length === 0} onClick={() => void arrange()}>
        <Rows3 className="h-4 w-4" />
        Arrange
      </button>
      <span className="hidden text-xs text-mute xl:inline">
        {pages.length} {pages.length === 1 ? "page" : "pages"} · {linkCount} {linkCount === 1 ? "link" : "links"} · {groupCount}{" "}
        {groupCount === 1 ? "group" : "groups"}
      </span>
      <div className="relative">
        <button className={primaryClass} type="button" onClick={() => setAdding((open) => !open)}>
          <Plus className="h-4 w-4" />
          Add page
        </button>
        {adding && (
          <form className="absolute right-0 top-full z-30 mt-2 w-80 rounded-xl border border-line bg-panel p-3 shadow-card" onSubmit={onAddPage}>
            <label className="mb-1 block text-xs text-mute" htmlFor="page-url">
              URL
            </label>
            <input id="page-url" className={fieldClass} value={url} placeholder="https://" onChange={(event) => setUrl(event.target.value)} required />
            <label className="mb-1 mt-2 block text-xs text-mute" htmlFor="page-title">
              Title
            </label>
            <input id="page-title" className={fieldClass} value={title} placeholder="Optional" onChange={(event) => setTitle(event.target.value)} />
            <label className="mb-1 mt-2 block text-xs text-mute" htmlFor="page-category">
              Category
            </label>
            <select id="page-category" className={fieldClass} value={newCategory} onChange={(event) => setNewCategory(event.target.value)}>
              {CATEGORIES.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.label}
                </option>
              ))}
            </select>
            <button className={`${primaryClass} mt-3 w-full`} type="submit">
              Add to map
            </button>
          </form>
        )}
      </div>
      <button className={buttonClass} type="button" onClick={() => onExport("json")}>
        <Download className="h-4 w-4" />
        JSON
      </button>
      <button className={buttonClass} type="button" onClick={() => onExport("md")}>
        <Download className="h-4 w-4" />
        Markdown
      </button>
      <details className="relative">
        <summary className={`${buttonClass} cursor-pointer list-none`}>
          <Download className="h-4 w-4" />
          Export
        </summary>
        <div className="absolute right-0 top-full z-30 mt-1 w-56 rounded-xl border border-line bg-panel p-1 shadow-card">
          {([["obsidian", "Obsidian vault (.zip)"], ["bibtex", "BibTeX citations"], ["apa", "APA citations"]] as const).map(([f, label]) => (
            <button key={f} type="button" className="block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-subtle" onClick={(e) => { void onExport(f); (e.currentTarget.closest("details") as HTMLDetailsElement).open = false; }}>
              {label}
            </button>
          ))}
          <button
            type="button"
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-subtle"
            onClick={(e) => {
              if (typeof window !== "undefined" && navigator.clipboard) {
                void navigator.clipboard.writeText(window.location.href);
                useWorkspace.setState({ status: "Workspace link copied to clipboard" });
              }
              (e.currentTarget.closest("details") as HTMLDetailsElement).open = false;
            }}
          >
            <Link2 className="h-3.5 w-3.5" />
            Copy workspace link
          </button>
        </div>
      </details>
      <button className={buttonClass} type="button" onClick={() => openExperiments()}>
        <FlaskConical className="h-4 w-4 text-focus" />
        Experiments{experimentCount > 0 ? ` · ${experimentCount}` : ""}
      </button>
      <button className={buttonClass} type="button" onClick={() => openAgents()}>
        <Bot className="h-4 w-4 text-focus" />
        Agents{pendingApprovals > 0 ? ` · ${pendingApprovals}` : ""}
      </button>
      {aiEnabled && (
        <button className={buttonClass} type="button" onClick={() => openAssistant()}>
          <Sparkles className="h-4 w-4 text-focus" />
          Assistant{pendingSuggestions > 0 ? ` · ${pendingSuggestions}` : ""}
        </button>
      )}
      <button className={`${buttonClass} min-[1081px]:hidden`} onClick={onOpenInspector} type="button">
        Details
      </button>
    </header>
  );
}
