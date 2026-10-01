import assert from "node:assert/strict";
import { test } from "node:test";
import { LABEL_H, placeLabels, pointOn, routeEdges, type EdgeInput, type Rect } from "./labels.ts";

const R = (x: number, y: number): Rect => ({ x, y, w: 240, h: 140 });
const overlap = (a: Rect, b: Rect) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;

test("labels of edges sharing a corridor do not overlap each other or nodes", () => {
  const rects = new Map([["a", R(0, 0)], ["b", R(500, 0)], ["c", R(500, 220)], ["d", R(0, 220)]]);
  const edges: EdgeInput[] = [
    { id: "e1", source: "a", target: "b", text: "Both about Hsin" },
    { id: "e2", source: "a", target: "b", text: "Both about Wuthering Waves, Resonator" },
    { id: "e3", source: "a", target: "c", text: "Both about banners and pity" },
    { id: "e4", source: "d", target: "b", text: "Both about Hsin" },
    { id: "e5", source: "a", target: "d", text: "Both about gacha" },
  ];
  const geoms = routeEdges(edges, rects);
  const placed = placeLabels(edges, geoms, [...rects.values()]);
  const boxes = edges.map((e) => {
    const p = placed.get(e.id)!;
    return { x: p.x - p.w / 2, y: p.y - LABEL_H / 2, w: p.w, h: LABEL_H };
  });
  boxes.forEach((a, i) => {
    boxes.slice(i + 1).forEach((b) => assert.equal(overlap(a, b), false, "labels overlap"));
    [...rects.values()].forEach((n) => assert.equal(overlap(a, n), false, "label overlaps a node"));
  });
});

test("parallel edges between the same nodes get different curves and the label is not always at 50%", () => {
  const rects = new Map([["a", R(0, 0)], ["b", R(500, 0)]]);
  const edges: EdgeInput[] = [
    { id: "e1", source: "a", target: "b", text: "one" },
    { id: "e2", source: "a", target: "b", text: "two" },
    { id: "e3", source: "a", target: "b", text: "three" },
  ];
  const g = routeEdges(edges, rects);
  const mids = edges.map((e) => Math.round(pointOn(g.get(e.id)!, 0.5).y));
  assert.equal(new Set(mids).size, 3);
  const placed = placeLabels(edges, g, [...rects.values()]);
  assert.equal(new Set([...placed.values()].map((p) => `${Math.round(p.x)},${Math.round(p.y)}`)).size, 3);
});

test("edges to missing nodes are skipped and labels are deterministic", () => {
  const rects = new Map([["a", R(0, 0)], ["b", R(500, 0)]]);
  const edges: EdgeInput[] = [{ id: "x", source: "a", target: "zzz", text: "ghost" }, { id: "y", source: "a", target: "b", text: "ok" }];
  const g = routeEdges(edges, rects);
  assert.equal(g.has("x"), false);
  assert.deepEqual(placeLabels(edges, g, []), placeLabels([...edges].reverse(), g, []));
});
