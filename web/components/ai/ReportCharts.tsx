import { categoryMeta } from "@/lib/categories";
import { kindMeta } from "@/lib/kinds";
import type { GraphEdge, PageNode, ResearchGroup } from "@/lib/types";

type Bar = { label: string; value: number; color?: string };

function count<T>(items: T[], key: (item: T) => string) {
  const m = new Map<string, number>();
  items.forEach((i) => m.set(key(i), (m.get(key(i)) ?? 0) + 1));
  return [...m.entries()].map(([label, value]) => ({ label, value }));
}

/** Horizontal bar chart in plain SVG so it renders on screen and in the downloaded HTML report. */
export function BarChart({ title, bars, unit = "", max }: { title: string; bars: Bar[]; unit?: string; max?: number }) {
  const rows = bars.slice(0, 8);
  const top = max ?? Math.max(1, ...rows.map((b) => b.value));
  const H = 24;
  return (
    <figure style={{ margin: 0 }}>
      <figcaption style={{ fontSize: 12, fontWeight: 600, color: "#626b60", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 6 }}>{title}</figcaption>
      {rows.length === 0 ? (
        <p style={{ fontSize: 12, color: "#626b60" }}>No data yet.</p>
      ) : (
        <svg viewBox={`0 0 420 ${rows.length * H + 4}`} width="100%" role="img" aria-label={title}>
          {rows.map((b, i) => (
            <g key={b.label} transform={`translate(0 ${i * H})`}>
              <text x="0" y="15" fontSize="11" fill="#20261f">{b.label.length > 22 ? `${b.label.slice(0, 21)}…` : b.label}</text>
              <rect x="150" y="3" width={Math.max(3, (b.value / top) * 220)} height="15" rx="3" fill={b.color ?? "#526b12"} />
              <text x={150 + Math.max(3, (b.value / top) * 220) + 6} y="15" fontSize="11" fill="#20261f">{Number.isInteger(b.value) ? b.value : b.value.toFixed(2)}{unit}</text>
            </g>
          ))}
        </svg>
      )}
    </figure>
  );
}

/** Charts computed from the workspace itself: no numbers come from a model. */
export function ReportCharts({ pages, edges, groups }: { pages: PageNode[]; edges: GraphEdge[]; groups: ResearchGroup[] }) {
  const active = edges.filter((e) => (e.status ?? "active") === "active");
  const degree = new Map<string, number>();
  active.forEach((e) => {
    degree.set(e.source_id, (degree.get(e.source_id) ?? 0) + 1);
    degree.set(e.target_id, (degree.get(e.target_id) ?? 0) + 1);
  });
  const byKind = count(pages, (p) => kindMeta(p.kind).noun).map((b) => ({ ...b, color: "#526b12" }));
  const byCategory = count(pages, (p) => categoryMeta(p.category).label).map((b) => ({ ...b, color: "#a65322" }));
  const byDomain = count(pages, (p) => p.domain || "unknown").sort((a, b) => b.value - a.value);
  const links = pages.map((p) => ({ label: p.title, value: degree.get(p.id) ?? 0 })).sort((a, b) => b.value - a.value);
  const sizes = groups
    .filter((g) => (g.status ?? "active") === "active")
    .map((g) => ({ label: g.name, value: pages.filter((p) => p.group_id === g.id).length }))
    .sort((a, b) => b.value - a.value);
  const rel = pages
    .filter((p) => typeof p.relevance?.score === "number" && p.relevance.status !== "unknown")
    .map((p) => ({ label: p.title, value: p.relevance!.score!, color: p.relevance!.status === "off_topic" ? "#a65322" : "#526b12" }))
    .sort((a, b) => b.value - a.value);
  const linked = pages.filter((p) => degree.has(p.id)).length;

  return (
    <div style={{ display: "grid", gap: 18, gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))" }}>
      <div style={{ gridColumn: "1 / -1", display: "flex", gap: 24, flexWrap: "wrap", fontSize: 13 }}>
        {[["Sources", pages.length], ["Connections", active.length], ["Groups", sizes.length], ["Linked sources", `${linked}/${pages.length}`]].map(([k, v]) => (
          <div key={String(k)}><div style={{ fontSize: 26, fontWeight: 600 }}>{v}</div><div style={{ color: "#626b60" }}>{k}</div></div>
        ))}
      </div>
      <BarChart title="Sources by type" bars={byKind} />
      <BarChart title="Sources by category" bars={byCategory} />
      <BarChart title="Top domains" bars={byDomain} />
      <BarChart title="Most connected sources" bars={links} />
      <BarChart title="Group sizes" bars={sizes} />
      <BarChart title="Relevance to the workspace topic" bars={rel} max={1} />
    </div>
  );
}
