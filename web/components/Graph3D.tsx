"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import SpriteText from "three-spritetext";
import { ExternalLink } from "lucide-react";
import { categoryMeta, relationLabel } from "@/lib/categories";
import { kindMeta, kindStat } from "@/lib/kinds";
import { buttonClass } from "@/lib/ui";
import { useWorkspace } from "@/store/workspace";

const ForceGraph3D = dynamic(() => import("react-force-graph-3d"), { ssr: false });

const PALETTE = ["#526b12", "#2b7bb9", "#7c3aed", "#be185d", "#b7791f", "#0f766e"];

type N = { id: string; name: string; color: string; val: number; group: string };
type L = { id: string; source: string; target: string; label: string; suggested: boolean };

/** Pages as neurons floating in space, connections as signal paths. Click a neuron to read its data. */
export function Graph3D() {
  const pages = useWorkspace((s) => s.nodes);
  const edges = useWorkspace((s) => s.edges);
  const groups = useWorkspace((s) => s.groups);
  const focusOnNode = useWorkspace((s) => s.focusOnNode);
  const setView = useWorkspace((s) => s.setView);
  const [picked, setPicked] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 800, h: 600 });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const obs = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }));
    obs.observe(el);
    setSize({ w: el.clientWidth, h: el.clientHeight });
    return () => obs.disconnect();
  }, []);
  const ref = useRef<{ cameraPosition: (p: object, l?: object, ms?: number) => void } | null>(null);

  const data = useMemo(() => {
    const degree = new Map<string, number>();
    const links: L[] = edges
      .filter((e) => e.status !== "dismissed")
      .map((e) => ({ id: e.id, source: e.source_id, target: e.target_id, label: e.label || relationLabel(e.relation), suggested: e.status === "suggested" }));
    for (const l of links) {
      degree.set(l.source, (degree.get(l.source) ?? 0) + 1);
      degree.set(l.target, (degree.get(l.target) ?? 0) + 1);
    }
    const nodes: N[] = pages.map((p) => ({
      id: p.id,
      name: p.title,
      color: p.relevance?.status === "off_topic" ? "#a65322" : p.group_id ? PALETTE[groups.findIndex((g) => g.id === p.group_id) % PALETTE.length] : categoryMeta(p.category).color,
      val: 3 + (degree.get(p.id) ?? 0) * 2,
      group: groups.find((g) => g.id === p.group_id)?.name ?? "",
    }));
    return { nodes, links };
  }, [pages, edges, groups]);

  const page = pages.find((p) => p.id === picked);
  const linked = page ? edges.filter((e) => e.source_id === page.id || e.target_id === page.id) : [];

  return (
    <div ref={box} className="relative h-full w-full overflow-hidden bg-[#f4f5ef]">
      <ForceGraph3D
        ref={ref as never}
        width={size.w}
        height={size.h}
        graphData={data}
        backgroundColor="#f4f5ef"
        nodeColor={(n: object) => (n as N).color}
        nodeVal={(n: object) => (n as N).val}
        nodeOpacity={0.92}
        nodeResolution={20}
        nodeLabel={(n: object) => `${(n as N).name}${(n as N).group ? ` · ${(n as N).group}` : ""}`}
        nodeThreeObjectExtend
        nodeThreeObject={(n: object) => {
          const sprite = new SpriteText((n as N).name.slice(0, 28), 3.2, "#20261f");
          sprite.backgroundColor = "rgba(255,255,255,0.8)";
          sprite.padding = 1.2;
          sprite.borderRadius = 2;
          sprite.position.y = 9;
          return sprite;
        }}
        linkColor={(l: object) => ((l as L).suggested ? "#526b12" : "#8a947f")}
        linkOpacity={0.55}
        linkWidth={(l: object) => ((l as L).suggested ? 0.4 : 1)}
        linkDirectionalParticles={2}
        linkDirectionalParticleWidth={1.6}
        linkDirectionalParticleSpeed={0.006}
        linkDirectionalParticleColor={() => "#d6ff4a"}
        linkLabel={(l: object) => (l as L).label}
        onNodeClick={(n: object) => {
          const node = n as N & { x: number; y: number; z: number };
          setPicked(node.id);
          const d = 90 / Math.hypot(node.x, node.y, node.z || 1) + 1;
          ref.current?.cameraPosition({ x: node.x * d, y: node.y * d, z: node.z * d }, node, 900);
        }}
        onBackgroundClick={() => setPicked(null)}
      />
      <p className="pointer-events-none absolute left-3 top-3 rounded-full border border-line bg-white/90 px-3 py-1 text-xs text-mute">
        Drag to orbit · scroll to zoom · click a neuron for its data
      </p>
      {page && (
        <aside className="absolute right-3 top-3 max-h-[85%] w-80 overflow-auto rounded-2xl border border-line bg-white p-4 text-sm shadow-card" aria-label="Page data">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-mute">
            {kindMeta(page.kind).noun} · {categoryMeta(page.category).label}
          </p>
          <h3 className="mt-1 font-serif text-xl leading-tight">{page.title}</h3>
          <p className="text-mute">{[kindStat(page), page.domain].filter(Boolean).join(" · ")}</p>
          {page.relevance?.status === "off_topic" && <p className="mt-2 rounded-lg bg-[#fdeee3] p-2 text-clay">Possibly off-topic: {page.relevance.reason}</p>}
          {(page.analysis?.summary || page.preview) && <p className="mt-2">{page.analysis?.summary || page.preview}</p>}
          {page.analysis?.keywords?.length ? <p className="mt-2 text-mute">{page.analysis.keywords.join(" · ")}</p> : null}
          {page.tags.length > 0 && <p className="mt-2 text-mute">{page.tags.map((t) => `#${t}`).join(" ")}</p>}
          {page.notes && <p className="mt-2 whitespace-pre-wrap rounded-lg bg-subtle p-2">{page.notes}</p>}
          {linked.length > 0 && (
            <div className="mt-3">
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-mute">Connections</p>
              <ul className="space-y-1">
                {linked.map((e) => {
                  const other = pages.find((p) => p.id === (e.source_id === page.id ? e.target_id : e.source_id));
                  return (
                    <li key={e.id}>
                      <button type="button" className="text-left text-focus hover:underline" onClick={() => other && setPicked(other.id)}>
                        {other?.title}
                      </button>
                      <span className="block text-xs text-mute">{e.label || relationLabel(e.relation)}{e.status === "suggested" ? " (suggested)" : ""}</span>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          <div className="mt-3 flex gap-2">
            <a className={buttonClass} href={page.url} target="_blank" rel="noreferrer"><ExternalLink className="h-3.5 w-3.5" /> Open page</a>
            <button className={buttonClass} type="button" onClick={() => { setView("graph"); focusOnNode(page.id); }}>Show in graph</button>
          </div>
        </aside>
      )}
    </div>
  );
}
