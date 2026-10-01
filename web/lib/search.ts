import type { PageNode, ResearchGroup } from "./types";

export function pageMatches(page: PageNode, query: string, category: string | null, groupName = "", kind: string | null = null) {
  if (category && page.category !== category) return false;
  if (kind && (page.kind ?? "webpage") !== kind) return false;
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (terms.length === 0) return true;
  const haystack = [
    page.title,
    page.url,
    page.domain,
    page.notes,
    page.preview,
    page.category,
    page.tags.join(" "),
    groupName,
    page.analysis?.main_topic ?? "",
    page.analysis?.keywords.join(" ") ?? "",
    page.analysis?.summary ?? "",
    page.kind ?? "",
    page.meta ? JSON.stringify(page.meta).slice(0, 4000) : "",
  ]
    .join("\n")
    .toLowerCase();
  return terms.every((term) => haystack.includes(term));
}

export function groupMatches(group: ResearchGroup, query: string) {
  const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (terms.length === 0) return false;
  const haystack = `${group.name}\n${group.notes}`.toLowerCase();
  return terms.every((term) => haystack.includes(term));
}
