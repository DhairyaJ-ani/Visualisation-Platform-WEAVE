import type { PageNode } from "./types";

export const KINDS = [
  { id: "webpage", label: "Web", noun: "Webpage", icon: "🌐" },
  { id: "youtube", label: "Videos", noun: "YouTube video", icon: "▶" },
  { id: "pdf", label: "PDFs", noun: "PDF", icon: "📄" },
  { id: "github", label: "Repos", noun: "GitHub repo", icon: "⌥" },
  { id: "arxiv", label: "Papers", noun: "arXiv paper", icon: "∑" },
] as const;

export function kindMeta(id?: string) {
  return KINDS.find((item) => item.id === id) ?? KINDS[0];
}

type Meta = Record<string, unknown> | null | undefined;

const compact = (n: unknown) => (typeof n === "number" ? (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n)) : null);

/** The one key fact per type, taken only from fetched data. Empty when nothing was fetched. */
export function kindStat(page: Pick<PageNode, "kind" | "meta">): string {
  const m = (page.meta ?? {}) as Record<string, unknown>;
  switch (page.kind) {
    case "github":
      return [compact(m.stars) && `★ ${compact(m.stars)}`, m.language].filter(Boolean).join(" · ");
    case "arxiv": {
      const authors = (m.authors as string[] | undefined) ?? [];
      if (!authors.length) return m.arxiv_id ? `arXiv:${m.arxiv_id}` : "";
      const last = (name: string) => name.split(" ").slice(-1)[0];
      return authors.length > 1 ? `${last(authors[0])} et al.` : last(authors[0]);
    }
    case "youtube":
      return (m.channel as string) ?? "";
    case "pdf":
      return typeof m.pages === "number" ? `${m.pages} pages` : "";
    default:
      return "";
  }
}

export function kindMatches(page: Pick<PageNode, "kind">, kind: string | null) {
  return !kind || (page.kind ?? "webpage") === kind;
}
