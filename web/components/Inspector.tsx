"use client";

import { useEffect, useState } from "react";
import { ExternalLink, FlaskConical, Trash2 } from "lucide-react";
import { CATEGORIES, GROUP_COLORS, RELATIONS, lightGroupColor } from "@/lib/categories";
import { AiNoteDraft } from "@/components/ai/AiNoteDraft";
import { RelevanceNotice } from "@/components/RelevanceNotice";
import { GroupBackground } from "@/components/GroupBackground";
import { CredibilityNotice, QuotesPanel, TextSource } from "@/components/SourceInfo";
import { KindDetails } from "@/components/KindDetails";
import { NodeAiActions } from "@/components/ai/NodeAiActions";
import { api } from "@/lib/api";
import { buttonClass, fieldClass, primaryClass } from "@/lib/ui";
import { useExperiments } from "@/store/experiments";
import { useWorkspace } from "@/store/workspace";

function TagEditor({ tags, onChange }: { tags: string[]; onChange: (tags: string[]) => void }) {
  const [draft, setDraft] = useState("");
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-1">
        {tags.map((tag) => (
          <button key={tag} type="button" className="rounded-full bg-ink px-2 py-0.5 text-xs text-paper" onClick={() => onChange(tags.filter((item) => item !== tag))}>
            #{tag} ×
          </button>
        ))}
      </div>
      <input
        className={fieldClass}
        value={draft}
        placeholder="Add a tag and press Enter"
        aria-label="Add tag"
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          const value = draft.trim().replace(/^#/, "");
          if (!value || tags.some((tag) => tag.toLowerCase() === value.toLowerCase())) {
            setDraft("");
            return;
          }
          onChange([...tags, value]);
          setDraft("");
        }}
      />
    </div>
  );
}

export function Inspector({ open }: { open: boolean }) {
  const selection = useWorkspace((state) => state.selection);
  const pages = useWorkspace((state) => state.nodes);
  const edges = useWorkspace((state) => state.edges);
  const groups = useWorkspace((state) => state.groups);
  const workspace = useWorkspace((state) => state.workspace);
  const updateNode = useWorkspace((state) => state.updateNode);
  const duplicateNode = useWorkspace((state) => state.duplicateNode);
  const deleteNode = useWorkspace((state) => state.deleteNode);
  const updateEdge = useWorkspace((state) => state.updateEdge);
  const deleteEdge = useWorkspace((state) => state.deleteEdge);
  const updateGroup = useWorkspace((state) => state.updateGroup);
  const deleteGroup = useWorkspace((state) => state.deleteGroup);

  const page = selection.nodeIds.length === 1 ? pages.find((item) => item.id === selection.nodeIds[0]) : undefined;
  const edge = !page && selection.edgeIds.length === 1 ? edges.find((item) => item.id === selection.edgeIds[0]) : undefined;
  const group =
    !page && !edge && selection.groupIds.length === 1 ? groups.find((item) => item.id === selection.groupIds[0]) : undefined;

  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [preview, setPreview] = useState("");
  const [notes, setNotes] = useState("");
  const [groupName, setGroupName] = useState("");
  const [groupNotes, setGroupNotes] = useState("");
  const [edgeLabel, setEdgeLabel] = useState("");

  useEffect(() => {
    setTitle(page?.title ?? "");
    setUrl(page?.url ?? "");
    setPreview(page?.preview ?? "");
    setNotes(page?.notes ?? "");
  }, [page?.id]);

  useEffect(() => {
    setGroupName(group?.name ?? "");
    setGroupNotes(group?.notes ?? "");
  }, [group?.id, group?.name, group?.notes]);

  useEffect(() => {
    setEdgeLabel(edge?.label ?? "");
  }, [edge?.id, edge?.label]);

  useEffect(() => {
    if (!page || notes === page.notes) return;
    const pageId = page.id;
    const timer = window.setTimeout(() => {
      void updateNode(pageId, { notes });
    }, 450);
    return () => window.clearTimeout(timer);
  }, [notes, page, updateNode]);

  return (
    <aside className={`inspector overflow-auto border-l border-line bg-panel px-4 py-4 ${open ? "is-open" : ""}`}>
      <p className="text-[11px] uppercase tracking-[0.16em] text-mute">Details</p>
      {!page && !edge && !group && selection.nodeIds.length > 1 && (
        <div className="mt-4">
          <p className="font-serif text-2xl">{selection.nodeIds.length} pages selected</p>
          <p className="mt-2 text-sm text-mute">Group them from the toolbar, or press Delete to remove the selection.</p>
          {workspace && (
            <div className="mt-4">
              <AiNoteDraft
                scope={`sel-${selection.nodeIds.join("-")}`}
                label="Generate note for selection"
                generate={() => api.generateWorkspaceNote(workspace.id, selection.nodeIds)}
              />
            </div>
          )}
        </div>
      )}
      {!page && !edge && !group && selection.nodeIds.length <= 1 && (
        <p className="mt-4 text-sm leading-relaxed text-mute">Select a page, connection, or group. Notes and tags stay on the map.</p>
      )}
      {page && (
        <div className="mt-4 space-y-3">
          <RelevanceNotice page={page} />
          <KindDetails page={page} />
          <TextSource page={page} />
          <CredibilityNotice page={page} />
          <QuotesPanel page={page} />
          <label className="block text-xs text-mute" htmlFor="node-title">Title</label>
          <input
            id="node-title"
            className={fieldClass}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            onBlur={() => title.trim() && title !== page.title && void updateNode(page.id, { title: title.trim() })}
          />
          <label className="block text-xs text-mute" htmlFor="node-url">URL</label>
          <input
            id="node-url"
            className={fieldClass}
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            onBlur={() => url.trim() && url !== page.url && void updateNode(page.id, { url: url.trim() })}
          />
          <a className={`${buttonClass} w-full`} href={page.url} target="_blank" rel="noreferrer">
            <ExternalLink className="h-4 w-4" />
            Open original page
          </a>
          <label className="block text-xs text-mute" htmlFor="node-category">Category</label>
          <select
            id="node-category"
            className={fieldClass}
            value={page.category}
            onChange={(event) => void updateNode(page.id, { category: event.target.value })}
          >
            {CATEGORIES.map((category) => (
              <option key={category.id} value={category.id}>
                {category.label}
              </option>
            ))}
          </select>
          <label className="block text-xs text-mute" htmlFor="node-preview">Preview</label>
          <input
            id="node-preview"
            className={fieldClass}
            value={preview}
            onChange={(event) => setPreview(event.target.value)}
            onBlur={() => preview !== page.preview && void updateNode(page.id, { preview })}
          />
          <label className="block text-xs text-mute" htmlFor="node-notes">Notes</label>
          <textarea id="node-notes" className={`${fieldClass} min-h-28 resize-none`} value={notes} onChange={(event) => setNotes(event.target.value)} />
          <NodeAiActions page={page} />
          {page.kind !== "experiment" && page.kind !== "result" && (
            <button
              className={`${buttonClass} w-full`}
              type="button"
              onClick={() => useExperiments.getState().openPanel({ createFromNodeIds: [page.id] })}
            >
              <FlaskConical className="h-4 w-4 text-focus" />
              Create experiment from this node
            </button>
          )}
          <div>
            <p className="mb-1 text-xs text-mute">Tags</p>
            <TagEditor tags={page.tags} onChange={(tags) => void updateNode(page.id, { tags })} />
          </div>
          {page.group_id && (
            <button className={buttonClass} type="button" onClick={() => void updateNode(page.id, { clear_group: true })}>
              Remove from group
            </button>
          )}
          <div className="flex gap-2">
            <button className={buttonClass} type="button" onClick={() => void duplicateNode(page.id)}>
              Duplicate
            </button>
            <button className={`${buttonClass} text-clay`} type="button" onClick={() => void deleteNode(page.id)}>
              <Trash2 className="h-4 w-4" />
              Delete
            </button>
          </div>
        </div>
      )}
      {edge && (
        <div className="mt-4 space-y-3">
          <p className="font-serif text-2xl">Connection</p>
          {edge.origin === "ai" && (
            <p className="rounded-lg bg-subtle p-2 text-sm">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-mute">Suggested by AI</span>
              <span className="block">{edge.reason}</span>
              {typeof edge.score === "number" && <span className="text-xs text-mute">Similarity score {edge.score.toFixed(2)}</span>}
            </p>
          )}
          <label className="block text-xs text-mute" htmlFor="edge-relation">Relationship</label>
          <select
            id="edge-relation"
            className={fieldClass}
            value={edge.relation}
            onChange={(event) => void updateEdge(edge.id, { relation: event.target.value })}
          >
            {RELATIONS.map((relation) => (
              <option key={relation.id} value={relation.id}>
                {relation.label}
              </option>
            ))}
          </select>
          <label className="block text-xs text-mute" htmlFor="edge-label">Label</label>
          <input
            id="edge-label"
            className={fieldClass}
            value={edgeLabel}
            placeholder="Optional"
            onChange={(event) => setEdgeLabel(event.target.value)}
            onBlur={() => edgeLabel !== edge.label && void updateEdge(edge.id, { label: edgeLabel })}
          />
          <label className="block text-xs text-mute" htmlFor="edge-source">From</label>
          <select
            id="edge-source"
            className={fieldClass}
            value={edge.source_id}
            onChange={(event) => void updateEdge(edge.id, { source_id: event.target.value })}
          >
            {pages.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title}
              </option>
            ))}
          </select>
          <label className="block text-xs text-mute" htmlFor="edge-target">To</label>
          <select
            id="edge-target"
            className={fieldClass}
            value={edge.target_id}
            onChange={(event) => void updateEdge(edge.id, { target_id: event.target.value })}
          >
            {pages.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title}
              </option>
            ))}
          </select>
          <button className={`${buttonClass} text-clay`} type="button" onClick={() => void deleteEdge(edge.id)}>
            <Trash2 className="h-4 w-4" />
            Delete connection
          </button>
        </div>
      )}
      {group && (
        <div className="mt-4 space-y-3">
          <label className="block text-xs text-mute" htmlFor="group-name">Group</label>
          <input
            id="group-name"
            className={fieldClass}
            value={groupName}
            onChange={(event) => setGroupName(event.target.value)}
            onBlur={() => groupName.trim() && groupName !== group.name && void updateGroup(group.id, { name: groupName.trim() })}
          />
          <div className="flex gap-1">
            {GROUP_COLORS.map((color) => (
              <button
                key={color}
                type="button"
                aria-label={`Group color ${color}`}
                className={`h-7 w-7 rounded-full border ${lightGroupColor(group.color) === color ? "border-focus" : "border-transparent"}`}
                style={{ background: color }}
                onClick={() => void updateGroup(group.id, { color })}
              />
            ))}
          </div>
          <label className="block text-xs text-mute" htmlFor="group-notes">Group notes</label>
          <textarea
            id="group-notes"
            className={`${fieldClass} min-h-28 resize-none`}
            value={groupNotes}
            onChange={(event) => setGroupNotes(event.target.value)}
            onBlur={() => groupNotes !== group.notes && void updateGroup(group.id, { notes: groupNotes })}
          />
          <GroupBackground group={group} />
          {workspace && <AiNoteDraft scope={group.id} label="Generate group note" generate={() => api.generateGroupNote(workspace.id, group.id)} />}
          <button className={primaryClass} type="button" onClick={() => void deleteGroup(group.id)}>
            Remove group
          </button>
          <p className="text-xs text-mute">Removing a group keeps its pages on the map.</p>
        </div>
      )}
    </aside>
  );
}
