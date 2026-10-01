/** Edge routing and label placement. Pure functions so they can be unit tested and memoised. */

export type Rect = { x: number; y: number; w: number; h: number };
export type Side = "t" | "r" | "b" | "l";
export type EdgeInput = { id: string; source: string; target: string; text: string };
export type Geometry = {
  sx: number;
  sy: number;
  tx: number;
  ty: number;
  cx: number;
  cy: number;
  sourceHandle: Side;
  targetHandle: Side;
};

export const LABEL_MAX_W = 160;
export const LABEL_H = 22;
const SLOT = 18; // spacing between edges leaving the same side of a node
const LANE = 44; // curvature step between edges joining the same two nodes

export function labelWidth(text: string) {
  return Math.min(LABEL_MAX_W, Math.round(text.length * 6.4 + 20));
}

function sideOf(from: Rect, to: Rect): Side {
  const dx = to.x + to.w / 2 - (from.x + from.w / 2);
  const dy = to.y + to.h / 2 - (from.y + from.h / 2);
  return Math.abs(dx) * from.h > Math.abs(dy) * from.w ? (dx > 0 ? "r" : "l") : dy > 0 ? "b" : "t";
}

function anchor(rect: Rect, side: Side, shift: number) {
  const cx = rect.x + rect.w / 2;
  const cy = rect.y + rect.h / 2;
  if (side === "t") return { x: cx + shift, y: rect.y };
  if (side === "b") return { x: cx + shift, y: rect.y + rect.h };
  if (side === "l") return { x: rect.x, y: cy + shift };
  return { x: rect.x + rect.w, y: cy + shift };
}

/** Route every edge: side per end, a slot along the side, and a curvature lane so parallel edges separate. */
export function routeEdges(edges: EdgeInput[], rects: Map<string, Rect>): Map<string, Geometry> {
  const usable = edges.filter((e) => rects.has(e.source) && rects.has(e.target) && e.source !== e.target);
  const sides = new Map<string, { s: Side; t: Side }>();
  const slots = new Map<string, string[]>();
  for (const e of usable) {
    const a = rects.get(e.source)!;
    const b = rects.get(e.target)!;
    const s = sideOf(a, b);
    const t = sideOf(b, a);
    sides.set(e.id, { s, t });
    for (const key of [`${e.source}:${s}`, `${e.target}:${t}`]) slots.set(key, [...(slots.get(key) ?? []), e.id]);
  }
  const lanes = new Map<string, string[]>();
  for (const e of usable) {
    const key = [e.source, e.target].sort().join("|");
    lanes.set(key, [...(lanes.get(key) ?? []), e.id]);
  }
  const out = new Map<string, Geometry>();
  for (const e of usable) {
    const { s, t } = sides.get(e.id)!;
    const a = rects.get(e.source)!;
    const b = rects.get(e.target)!;
    const slotFor = (node: string, side: Side) => {
      const list = slots.get(`${node}:${side}`)!;
      return (list.indexOf(e.id) - (list.length - 1) / 2) * SLOT;
    };
    const p = anchor(a, s, slotFor(e.source, s));
    const q = anchor(b, t, slotFor(e.target, t));
    const lane = lanes.get([e.source, e.target].sort().join("|"))!;
    const k = (lane.indexOf(e.id) - (lane.length - 1) / 2) * LANE;
    const mx = (p.x + q.x) / 2;
    const my = (p.y + q.y) / 2;
    const len = Math.hypot(q.x - p.x, q.y - p.y) || 1;
    // Even a lone edge bows a little so edges from neighbouring pairs do not lie on one straight corridor.
    const bow = k + (lane.length === 1 ? 14 : 0);
    out.set(e.id, {
      sx: p.x, sy: p.y, tx: q.x, ty: q.y,
      cx: mx + (-(q.y - p.y) / len) * bow * 2,
      cy: my + ((q.x - p.x) / len) * bow * 2,
      sourceHandle: s, targetHandle: t,
    });
  }
  return out;
}

export function pointOn(g: Geometry, t: number) {
  const u = 1 - t;
  return { x: u * u * g.sx + 2 * u * t * g.cx + t * t * g.tx, y: u * u * g.sy + 2 * u * t * g.cy + t * t * g.ty };
}

export function pathOf(g: Geometry) {
  return `M ${g.sx} ${g.sy} Q ${g.cx} ${g.cy} ${g.tx} ${g.ty}`;
}

const hit = (a: Rect, b: Rect, pad = 0) => a.x < b.x + b.w + pad && a.x + a.w + pad > b.x && a.y < b.y + b.h + pad && a.y + a.h + pad > b.y;
const overlapArea = (a: Rect, b: Rect) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

const T_CANDIDATES = [0.5, 0.4, 0.6, 0.3, 0.7, 0.22, 0.78, 0.15, 0.85];
const NUDGES = [0, -16, 16, -32, 32];

/**
 * Pick a label centre per edge along its curve (not always at 50%), staggering away from labels already placed
 * and from node boxes. Deterministic: edges are processed in id order.
 */
export function placeLabels(
  edges: EdgeInput[],
  geoms: Map<string, Geometry>,
  nodeRects: Rect[],
): Map<string, { x: number; y: number; w: number }> {
  const placed: Rect[] = [];
  const out = new Map<string, { x: number; y: number; w: number }>();
  for (const e of [...edges].sort((a, b) => a.id.localeCompare(b.id))) {
    const g = geoms.get(e.id);
    if (!g || !e.text.trim()) continue;
    const w = labelWidth(e.text);
    let best: { x: number; y: number; cost: number } | null = null;
    search: for (const t of T_CANDIDATES) {
      const p = pointOn(g, t);
      for (const n of NUDGES) {
        const box: Rect = { x: p.x - w / 2, y: p.y - LABEL_H / 2 + n, w, h: LABEL_H };
        const cost =
          placed.reduce((s, r) => s + (hit(box, r, 4) ? 1000 + overlapArea(box, r) : 0), 0) +
          nodeRects.reduce((s, r) => s + (hit(box, r, 2) ? 1500 + overlapArea(box, r) : 0), 0) +
          Math.abs(t - 0.5) * 30 + Math.abs(n) * 0.5;
        if (!best || cost < best.cost) best = { x: box.x + w / 2, y: box.y + LABEL_H / 2, cost };
        if (cost < 40) break search; // collision free and close to the middle: good enough
      }
    }
    const spot = best!;
    placed.push({ x: spot.x - w / 2, y: spot.y - LABEL_H / 2, w, h: LABEL_H });
    out.set(e.id, { x: spot.x, y: spot.y, w });
  }
  return out;
}
