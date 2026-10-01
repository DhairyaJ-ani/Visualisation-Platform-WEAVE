import type { PageNode, ResearchGroup } from "./types";

export function pageMatches(page: PageNode, query: string, category: string | null, groupName = "") {
  if (category && page.category !== category) return false;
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
