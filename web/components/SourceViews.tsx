"use client";

import { ExternalLink } from "lucide-react";
import { categoryMeta } from "@/lib/categories";
import { kindMeta, kindStat } from "@/lib/kinds";
import { pageMatches } from "@/lib/search";
import { useWorkspace } from "@/store/workspace";
import { Mark } from "./Mark";

export function SourceViews() {
  const pages = useWorkspace((state) => state.nodes);
  const groups = useWorkspace((state) => state.groups);
  const view = useWorkspace((state) => state.view);
  const query = useWorkspace((state) => state.query);
  const categoryFilter = useWorkspace((state) => state.categoryFilter);
  const kindFilter = useWorkspace((state) => state.kindFilter);
  const focusOnNode = useWorkspace((state) => state.focusOnNode);
  const visible = pages.filter((page) =>
    pageMatches(page, query, categoryFilter, groups.find((group) => group.id === page.group_id)?.name ?? "", kindFilter),
  );

  if (visible.length === 0) {
    return (
      <div className="grid h-full place-items-center px-6 text-center">
        <p className="max-w-sm text-mute">{pages.length === 0 ? "No pages yet." : "Nothing in this view matches the current search."}</p>
      </div>
    );
  }

  if (view === "list") {
    return (
      <div className="h-full overflow-auto">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="sticky top-0 bg-ink text-xs uppercase tracking-wide text-mute">
            <tr>
              <th className="px-4 py-3 font-medium">Source</th>
              <th className="px-4 py-3 font-medium">Type</th>
              <th className="px-4 py-3 font-medium">Category</th>
              <th className="px-4 py-3 font-medium">Group</th>
              <th className="px-4 py-3 font-medium">Tags</th>
              <th className="px-4 py-3 font-medium" />
            </tr>
          </thead>
          <tbody>
            {visible.map((page) => {
              const category = categoryMeta(page.category);
              const group = groups.find((item) => item.id === page.group_id);
              return (
                <tr key={page.id} className="border-t border-line">
                  <td className="px-4 py-3">
                    <button type="button" className="flex items-start gap-2 text-left" onClick={() => focusOnNode(page.id)}>
                      <Mark domain={page.domain} favicon={page.favicon} title={page.title} />
                      <span>
                        <span className="block font-medium">{page.title}</span>
                        <span className="text-xs text-mute">{page.domain}</span>
                      </span>
                    </button>
                  </td>
                  <td className="px-4 py-3 text-mute">
                    <span className="block text-paper">{kindMeta(page.kind).noun}</span>
                    <span className="text-xs">{kindStat(page)}</span>
                  </td>
                  <td className="px-4 py-3" style={{ color: category.color }}>
                    {category.label}
                  </td>
                  <td className="px-4 py-3 text-mute">{group?.name ?? "—"}</td>
                  <td className="px-4 py-3 text-mute">{page.tags.map((tag) => `#${tag}`).join(" ")}</td>
                  <td className="px-4 py-3 text-right">
                    <a className="inline-flex items-center gap-1 text-focus" href={page.url} target="_blank" rel="noreferrer">
                      Open <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="grid h-full content-start gap-3 overflow-auto p-4 sm:grid-cols-2 xl:grid-cols-3">
      {visible.map((page) => {
        const category = categoryMeta(page.category);
        return (
          <article key={page.id} className="rounded-2xl border border-line bg-card p-3">
            <button type="button" className="w-full text-left" onClick={() => focusOnNode(page.id)}>
              <div className="mb-2 h-1 rounded-full" style={{ background: category.color }} />
              <div className="flex gap-2">
                <Mark domain={page.domain} favicon={page.favicon} title={page.title} />
                <span>
                  <span className="line-clamp-2 font-medium">{page.title}</span>
                  <span className="text-xs text-mute">{page.domain}</span>
                </span>
              </div>
              {(page.notes || page.preview) && <p className="mt-2 line-clamp-3 text-sm text-paper/80">{page.notes || page.preview}</p>}
            </button>
            <div className="mt-3 flex items-center justify-between gap-2">
              <span className="text-[11px] uppercase tracking-wide" style={{ color: category.color }}>
                {category.label}
              </span>
              <a className="text-sm text-focus" href={page.url} target="_blank" rel="noreferrer">
                Open
              </a>
            </div>
          </article>
        );
      })}
    </div>
  );
}
