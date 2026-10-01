"""Automatic organisation: runs after pages are collected so the graph is not left as a flat pile.

It only touches pages that are not already in a group. It never edits or removes user groups, user
connections, notes or tags. Groups it creates are marked origin="ai" (the user can delete them; pages stay).
Connections are NOT auto-added: they stay as reviewable suggestions.
"""

import asyncio
import json
import math

from app.ai.agents.page_understanding import analyze_node
from app.ai.agents.tools import ToolContext, ensure_indexed
from app.ai.jsonutil import dump_json
from app.ai.organize.suggestions import analyze_workspace
from app.database import session
from app.models import Group, Node, Workspace

_lock = asyncio.Lock()

CATEGORY_FROM_TYPE = {"paper": "paper", "documentation": "documentation", "code repository": "documentation"}
BUCKET_LABEL = {
    "paper": "Research papers",
    "documentation": "Documentation",
    "video": "Videos",
    "code repository": "Code",
    "blog post": "Articles",
    "article": "Articles",
    "encyclopedia": "Reference",
}


def _page_type(node: Node) -> str:
    try:
        return (json.loads(node.analysis or "{}").get("page_type") or "").lower()
    except json.JSONDecodeError:
        return ""


def _layout(db, nodes_by_group: list[tuple[Group, list[Node]]], all_nodes: list[Node]) -> None:
    moving = {n.id for _g, members in nodes_by_group for n in members}
    rest = [n for n in all_nodes if n.id not in moving]
    x0 = (max((n.x for n in rest), default=-300) + 480) if rest else 80
    y0 = 60.0
    col_y = y0
    for group, members in nodes_by_group:
        cols = min(3, max(1, len(members)))
        rows = math.ceil(len(members) / cols)
        group.x, group.y = x0, col_y
        group.width, group.height = cols * 440 + 40, rows * 320 + 120
        for i, node in enumerate(members):
            node.x = x0 + 40 + (i % cols) * 440
            node.y = col_y + 70 + (i // cols) * 320
        col_y += group.height + 120
        if col_y > 2400:  # start a new column of groups
            col_y = y0
            x0 += group.width + 140


async def auto_organize(workspace_id: str) -> None:
    async with _lock:
        db = session()
        try:
            ctx = ToolContext(db=db, workspace_id=workspace_id)
            if db.get(Workspace, workspace_id) is None:
                return
            await ensure_indexed(ctx)
            nodes = db.query(Node).filter(Node.workspace_id == workspace_id).order_by(Node.created_at).all()
            for node in nodes[:40]:
                try:
                    await analyze_node(db, node)
                except Exception:
                    break  # AI down: keep the rest of the organisation going without analysis
            for node in nodes:
                mapped = CATEGORY_FROM_TYPE.get(_page_type(node))
                if mapped and node.category == "reference":
                    node.category = mapped
            db.commit()
            try:
                await analyze_workspace(db, workspace_id)
            except Exception:
                db.rollback()

            plans: list[tuple[Group, list[Node]]] = []
            claimed: set[str] = set()
            # 1) topic clusters proposed by the analyser, when every member is still ungrouped
            for group in db.query(Group).filter(Group.workspace_id == workspace_id, Group.origin == "ai", Group.status == "suggested").all():
                ids = json.loads(group.member_ids or "[]")
                members = [n for n in nodes if n.id in ids]
                if len(members) >= 2 and all(n.group_id is None for n in members):
                    group.status = "active"
                    plans.append((group, members))
                    claimed.update(n.id for n in members)
            # Pages judged off-topic stay ungrouped; type or domain alone never forms a group.
            for group, members in plans:
                for n in members:
                    n.group_id = group.id
                group.member_ids = dump_json([n.id for n in members])
            _layout(db, plans, nodes)
            db.commit()
        finally:
            db.close()
        from app.settings import auto_backgrounds_enabled

        if auto_backgrounds_enabled():
            from app.smart.wallpaper import ensure_backgrounds

            await ensure_backgrounds(workspace_id)


def _new_group(db, workspace_id: str, name: str, members: list[Node]) -> Group:
    group = Group(workspace_id=workspace_id, name=name[:160], color="#e3f4f1", origin="ai", status="active", member_ids="[]")
    db.add(group)
    db.flush()
    return group
