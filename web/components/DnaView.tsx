"use client";

import { useEffect, useMemo, useRef } from "react";
import { ExternalLink } from "lucide-react";
import { categoryMeta } from "@/lib/categories";
import { kindMeta, kindStat } from "@/lib/kinds";
import type { PageNode, ResearchGroup } from "@/lib/types";
import { useWorkspace } from "@/store/workspace";
import { Mark } from "./Mark";

const ROW = 158; // vertical space per page (one rung of the helix)
const HEAD = 150; // space for a sequence header
const HELIX_W = 260;

type Seq = { id: string; title: string; subtitle: string; synch: number; pages: PageNode[] };
type Row = { y: number; page?: PageNode; seq?: Seq; side: "l" | "r" };

/** Sources laid along an animated double helix, grouped into "sequences" (your groups), in the style of a DNA screen. */
export function DnaView({ pages, groups }: { pages: PageNode[]; groups: ResearchGroup[] }) {
  const edges = useWorkspace((s) => s.edges);
  const focusOnNode = useWorkspace((s) => s.focusOnNode);
  const canvas = useRef<HTMLCanvasElement>(null);

  const { rows, height } = useMemo(() => {
    const linked = new Set(edges.filter((e) => (e.status ?? "active") === "active").flatMap((e) => [e.source_id, e.target_id]));
    const seqs: Seq[] = [];
    for (const g of groups.filter((g) => (g.status ?? "active") === "active")) {
      const members = pages.filter((p) => p.group_id === g.id);
      if (members.length) seqs.push({ id: g.id, title: g.name, subtitle: "", synch: 0, pages: members });
    }
    const loose = pages.filter((p) => !seqs.some((s) => s.pages.includes(p)));
    if (loose.length) seqs.push({ id: "loose", title: "Unsorted", subtitle: "not in a group yet", synch: 0, pages: loose });
    seqs.forEach((s, i) => {
      s.synch = Math.round((s.pages.filter((p) => linked.has(p.id)).length / s.pages.length) * 100);
      s.subtitle = s.subtitle || `${s.pages.length} source${s.pages.length === 1 ? "" : "s"}`;
      s.title = s.title || `Sequence ${i + 1}`;
    });
    const out: Row[] = [];
    let y = 20;
    seqs.forEach((s, i) => {
      out.push({ y, seq: { ...s, id: `${i + 1}` }, side: "l" });
      y += HEAD;
      s.pages.forEach((p, k) => {
        out.push({ y, page: p, side: k % 2 === 0 ? "r" : "l" });
        y += ROW;
      });
      y += 30;
    });
    return { rows: out, height: y + 60 };
  }, [pages, groups, edges]);

  useEffect(() => {
    const el = canvas.current;
    if (!el) return;
    const ctx = el.getContext("2d");
    if (!ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    let t = 0;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    el.width = HELIX_W * dpr;
    el.height = height * dpr;
    const A = 80;
    const cx = HELIX_W / 2;
    const draw = () => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, HELIX_W, height);
      // rungs: one per page, plus faint ones between so it still reads as a helix
      for (let y = 6; y < height; y += 22) {
        const a = y * 0.03 + t;
        const x1 = cx + A * Math.sin(a);
        const x2 = cx - A * Math.sin(a);
        ctx.strokeStyle = `rgba(32,38,31,${0.07 + 0.08 * Math.abs(Math.cos(a))})`;
        ctx.beginPath();
        ctx.moveTo(x1, y);
        ctx.lineTo(x2, y);
        ctx.stroke();
      }
      for (const strand of [1, -1]) {
        for (let y = 0; y < height; y += 4) {
          const a = y * 0.03 + t;
          const depth = Math.cos(a) * strand; // >0 in front
          const x = cx + A * Math.sin(a) * strand;
          ctx.fillStyle = strand === 1 ? `rgba(82,107,24,${0.35 + 0.4 * (depth + 1) / 2})` : `rgba(32,38,31,${0.3 + 0.4 * (depth + 1) / 2})`;
          ctx.beginPath();
          ctx.arc(x, y, 1.6 + 1.6 * (depth + 1) / 2, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      for (const row of rows) {
        if (!row.page) continue;
        const y = row.y + 40;
        const a = y * 0.03 + t;
        const x1 = cx + A * Math.sin(a);
        const x2 = cx - A * Math.sin(a);
        ctx.strokeStyle = "rgba(166,83,34,0.85)";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(x1, y);
        ctx.lineTo(x2, y);
        ctx.stroke();
        ctx.lineWidth = 1;
        for (const x of [x1, x2]) {
          ctx.save();
          ctx.translate(x, y);
          ctx.rotate(Math.PI / 4);
          ctx.fillStyle = row.page.relevance?.status === "off_topic" ? "#a65322" : "#d6ff4a";
          ctx.strokeStyle = "#20261f";
          ctx.fillRect(-5, -5, 10, 10);
          ctx.strokeRect(-5, -5, 10, 10);
          ctx.restore();
        }
      }
      if (!reduce) {
        t += 0.012;
        raf = requestAnimationFrame(draw);
      }
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, [rows, height]);

  return (
    <div className="dna-scroll h-full overflow-auto">
      <div className="dna-stage relative mx-auto" style={{ height, maxWidth: 1100 }}>
        <canvas ref={canvas} className="absolute left-1/2 top-0 -translate-x-1/2" style={{ width: HELIX_W, height }} aria-hidden="true" />
        {rows.map((row) =>
          row.seq ? (
            <div key={`s${row.seq.id}`} className="absolute left-0 right-0" style={{ top: row.y }}>
              <div className="dna-seq">
                <div className="dna-synch" aria-label={`${row.seq.synch}% of sources linked`}>
                  <span className="dna-synch-bar" style={{ width: `${Math.max(6, row.seq.synch)}%` }} />
                  <span className="dna-synch-num">{row.seq.synch}<small>%</small><em>LINKED</em></span>
                </div>
                <div>
                  <h2 className="dna-seq-title">SEQUENCE {row.seq.id}</h2>
                  <p className="dna-seq-tag">{row.seq.title.toUpperCase()} · {row.seq.subtitle.toUpperCase()}</p>
                </div>
              </div>
            </div>
          ) : (
            <DnaCard key={row.page!.id} row={row} onOpen={() => focusOnNode(row.page!.id)} />
          ),
        )}
      </div>
    </div>
  );
}

function DnaCard({ row, onOpen }: { row: Row; onOpen: () => void }) {
  const page = row.page!;
  const category = categoryMeta(page.category);
  const kind = kindMeta(page.kind);
  const stat = kindStat(page);
  const off = page.relevance?.status === "off_topic";
  return (
    <div className={`dna-card ${row.side === "l" ? "dna-left" : "dna-right"}`} style={{ top: row.y }}>
      <span className="dna-link" aria-hidden="true" />
      <button type="button" className="dna-body" onClick={onOpen}>
        <span className="flex items-center gap-2">
          <Mark domain={page.domain} favicon={page.favicon} title={page.title} />
          <span className="dna-kicker" style={{ color: category.color }}>{category.label}</span>
          <span className="dna-chip">{kind.icon} {kind.noun}</span>
          {off && <span className="dna-chip dna-off">possibly off-topic</span>}
        </span>
        <span className="dna-title">{page.title}</span>
        <span className="dna-meta">{[stat, page.domain].filter(Boolean).join(" · ")}</span>
        {(page.analysis?.summary || page.preview) && <span className="dna-sum">{page.analysis?.summary || page.preview}</span>}
      </button>
      <a className="dna-open" href={page.url} target="_blank" rel="noreferrer" aria-label={`Open ${page.title}`}>
        <ExternalLink className="h-3.5 w-3.5" />
      </a>
    </div>
  );
}
