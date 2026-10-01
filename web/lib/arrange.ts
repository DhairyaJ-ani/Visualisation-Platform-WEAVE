import type { LayoutPayload, PageNode, ResearchGroup } from "./types";

// Generous gaps so connection lines and their labels stay readable between cards.
const COLUMN = 420;
const ROW = 310;
const PAD_X = 48;
const PAD_TOP = 64;

export function tidyLayout(pages: PageNode[], groups: ResearchGroup[]): LayoutPayload {
  const nextGroups = groups.map((group) => {
    const members = pages.filter((page) => page.group_id === group.id);
    const columns = Math.min(3, Math.max(1, members.length));
    const rows = Math.max(1, Math.ceil(members.length / columns));
    return {
      ...group,
      width: Math.max(320, PAD_X * 2 + columns * COLUMN - 180),
      height: Math.max(220, PAD_TOP + rows * ROW + 28),
    };
  });

  const placed = new Map<string, { x: number; y: number }>();
  for (const group of nextGroups) {
    const members = pages.filter((page) => page.group_id === group.id);
    const columns = Math.min(3, Math.max(1, members.length));
    members.forEach((page, index) => {
      const column = index % columns;
      const row = Math.floor(index / columns);
      placed.set(page.id, {
        x: group.x + PAD_X + column * COLUMN,
        y: group.y + PAD_TOP + row * ROW,
      });
    });
  }

  const free = pages.filter((page) => !page.group_id);
  const originX = nextGroups.reduce((max, group) => Math.max(max, group.x + group.width), 40) + 140;
  const columns = Math.max(2, Math.ceil(Math.sqrt(Math.max(free.length, 1))));
  free.forEach((page, index) => {
    placed.set(page.id, {
      x: originX + (index % columns) * 460,
      y: 72 + Math.floor(index / columns) * 340,
    });
  });

  return {
    nodes: pages.map((page) => ({
      id: page.id,
      x: placed.get(page.id)?.x ?? page.x,
      y: placed.get(page.id)?.y ?? page.y,
      group_id: page.group_id,
      update_group: false,
    })),
    groups: nextGroups.map((group) => ({
      id: group.id,
      x: group.x,
      y: group.y,
      width: group.width,
      height: group.height,
    })),
  };
}
