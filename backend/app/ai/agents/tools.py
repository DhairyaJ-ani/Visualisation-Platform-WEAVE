"""Tools the agents call. Every tool reads or writes through the existing models.

Tools that change the graph only ever create *suggestions* (origin="ai", status="suggested") or
AI notes. Nothing here edits what the user made.
"""

import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.ai.agents.page_understanding import analyze_node, source_text
from app.ai.errors import AIUnavailable
from app.ai.ingest.pipeline import _blocked, index_page
from app.ai.jsonutil import dump_json, load_json
from app.ai.notes.generator import generate_group_notes, generate_node_notes, generate_workspace_notes
from app.ai.organize.suggestions import analyze_workspace
from app.ai.providers.registry import get_embedding_client, get_vector_store
from app.ai.report.builder import build_report
from app.models import AiNote, Edge, Group, Node, Workspace
from app.services import edge_out, get_workspace, group_out, node_out, workspace_out


@dataclass
class ToolContext:
    db: Session
    workspace_id: str
    trace: list[dict] = field(default_factory=list)
    changed: bool = False


@dataclass
class Tool:
    name: str
    description: str
    fn: Callable[..., Awaitable[Any]]


TOOLS: dict[str, Tool] = {}


def tool(description: str):
    def wrap(fn):
        TOOLS[fn.__name__] = Tool(fn.__name__, description, fn)
        return fn

    return wrap


async def call_tool(ctx: ToolContext, name: str, **args) -> Any:
    entry = TOOLS[name]
    started = time.perf_counter()
    record = {"tool": name, "args": {key: _brief(value) for key, value in args.items()}}
    try:
        result = await entry.fn(ctx, **args)
        record["ok"] = True
        return result
    except Exception as exc:
        record["ok"] = False
        record["error"] = "ai_unavailable" if isinstance(exc, AIUnavailable) else str(exc)[:200]
        raise
    finally:
        record["ms"] = int((time.perf_counter() - started) * 1000)
        ctx.trace.append(record)


def _brief(value: Any) -> Any:
    if isinstance(value, str):
        return value[:80]
    if isinstance(value, list):
        return f"{len(value)} items"
    return value


def _node(ctx: ToolContext, node_id: str) -> Node:
    node = ctx.db.get(Node, node_id)
    if node is None or node.workspace_id != ctx.workspace_id:
        raise LookupError(f"page {node_id} is not in this workspace")
    return node


def _card(node: Node, groups: dict[str, str]) -> dict:
    out = node_out(node)
    analysis = out.get("analysis") or {}
    return {
        "id": node.id,
        "title": node.title,
        "url": node.url,
        "domain": node.domain,
        "category": node.category,
        "tags": out["tags"],
        "notes": node.notes or "",
        "preview": node.preview or "",
        "group": groups.get(node.group_id or ""),
        "topic": analysis.get("main_topic"),
        "keywords": analysis.get("keywords", []),
        "summary": analysis.get("summary"),
        "has_content": out["has_content"],
    }


@tool("Workspace name, description, notes and counts.")
async def get_workspace_info(ctx: ToolContext) -> dict:
    return workspace_out(ctx.db, get_workspace(ctx.db, ctx.workspace_id))


@tool("List pages (nodes) with title, url, tags, notes, group and AI analysis. Optional node_ids filter.")
async def get_nodes(ctx: ToolContext, node_ids: list[str] | None = None) -> list[dict]:
    groups = {g.id: g.name for g in ctx.db.query(Group).filter(Group.workspace_id == ctx.workspace_id).all()}
    query = ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id)
    if node_ids:
        query = query.filter(Node.id.in_(node_ids))
    return [_card(node, groups) for node in query.order_by(Node.created_at).all()]


@tool("List relationships between pages. Suggested (AI) edges are excluded unless include_suggested is true.")
async def get_edges(ctx: ToolContext, include_suggested: bool = False) -> list[dict]:
    rows = ctx.db.query(Edge).filter(Edge.workspace_id == ctx.workspace_id).all()
    return [edge_out(e) for e in rows if e.status == "active" or (include_suggested and e.status == "suggested")]


@tool("List the user's groups and their member page ids.")
async def get_groups(ctx: ToolContext) -> list[dict]:
    rows = ctx.db.query(Group).filter(Group.workspace_id == ctx.workspace_id, Group.status == "active").all()
    out = []
    for group in rows:
        item = group_out(group)
        item["member_ids"] = item["member_ids"] or [n.id for n in ctx.db.query(Node).filter(Node.group_id == group.id).all()]
        out.append(item)
    return out


@tool("All notes: the user's own page/workspace notes, plus AI-generated notes (flagged origin=ai).")
async def get_notes(ctx: ToolContext) -> dict:
    workspace = get_workspace(ctx.db, ctx.workspace_id)
    pages = [
        {"node_id": n.id, "title": n.title, "notes": n.notes, "origin": "user"}
        for n in ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id).all()
        if (n.notes or "").strip()
    ]
    ai = [
        {"id": n.id, "node_id": n.node_id, "group_id": n.group_id, "content": n.content, "origin": "ai"}
        for n in ctx.db.query(AiNote).filter(AiNote.workspace_id == ctx.workspace_id).all()
    ]
    return {"workspace_notes": workspace.notes or "", "page_notes": pages, "ai_notes": ai}


@tool("Semantic + keyword search over the workspace's captured page text and notes. Returns snippets with node ids.")
async def search_research(ctx: ToolContext, query: str, k: int = 8) -> list[dict]:
    await ensure_indexed(ctx)
    vector = (await get_embedding_client().embed([query]))[0]
    hits = await get_vector_store().query(vector, ctx.workspace_id, k, None)
    return [{"node_id": h.node_id, "title": h.title, "url": h.url, "snippet": h.text[:300], "score": round(h.score, 3)} for h in hits]


@tool("Return the captured readable text of one page (truncated).")
async def get_page_content(ctx: ToolContext, node_id: str, max_chars: int = 4000) -> dict:
    node = _node(ctx, node_id)
    workspace = ctx.db.get(Workspace, ctx.workspace_id)
    blocked = _blocked(workspace, node.url) if workspace else None
    if blocked:
        return {"node_id": node.id, "title": node.title, "blocked": blocked, "text": ""}
    return {"node_id": node.id, "title": node.title, "url": node.url, "text": source_text(node, max_chars)}


@tool("Page Understanding: extract topic, keywords, page type, summary, concepts and entities for one page.")
async def analyze_page(ctx: ToolContext, node_id: str, force: bool = False) -> dict:
    node = _node(ctx, node_id)
    workspace = ctx.db.get(Workspace, ctx.workspace_id)
    if workspace and _blocked(workspace, node.url):
        raise LookupError("this page is excluded from AI by the workspace privacy settings")
    return await analyze_node(ctx.db, node, force=force)


@tool("Create ONE suggested relationship between two pages. Never overrides an existing user connection.")
async def suggest_relationship(ctx: ToolContext, source_id: str, target_id: str, reason: str, relation: str = "related") -> dict:
    a, b = _node(ctx, source_id), _node(ctx, target_id)
    if a.id == b.id:
        raise ValueError("a page cannot relate to itself")
    key = {a.id, b.id}
    for edge in ctx.db.query(Edge).filter(Edge.workspace_id == ctx.workspace_id).all():
        if {edge.source_id, edge.target_id} == key and edge.status in {"active", "suggested"}:
            return {"skipped": True, "edge_id": edge.id, "why": "connection already exists"}
    edge = Edge(
        workspace_id=ctx.workspace_id,
        source_id=a.id,
        target_id=b.id,
        relation=relation if relation in {"related", "supports", "reference"} else "related",
        label=reason[:160],
        origin="ai",
        status="suggested",
        reason=reason[:500],
    )
    ctx.db.add(edge)
    ctx.db.commit()
    ctx.changed = True
    return {"skipped": False, "edge_id": edge.id}


@tool("Create a SUGGESTED group of pages. The user must accept it before it appears on the graph.")
async def create_group(ctx: ToolContext, name: str, node_ids: list[str]) -> dict:
    nodes = [_node(ctx, node_id) for node_id in node_ids]
    if len(nodes) < 2:
        raise ValueError("a group needs at least two pages")
    xs, ys = [n.x for n in nodes], [n.y for n in nodes]
    left, top = min(xs) - 28, min(ys) - 58
    group = Group(
        workspace_id=ctx.workspace_id,
        name=name[:160] or "Topic",
        color="#e8f0fe",
        x=left,
        y=top,
        width=max(320, max(xs) + 240 - left),
        height=max(220, max(ys) + 180 - top),
        origin="ai",
        status="suggested",
        member_ids=dump_json([n.id for n in nodes]),
    )
    ctx.db.add(group)
    ctx.db.commit()
    ctx.changed = True
    return {"group_id": group.id}


@tool("Alias of create_group: propose a cluster of related pages as a suggestion.")
async def suggest_cluster(ctx: ToolContext, name: str, node_ids: list[str]) -> dict:
    return await create_group(ctx, name=name, node_ids=node_ids)


@tool("Run the graph organiser: finds related pages, topics and clusters, stored as suggestions.")
async def organize_graph(ctx: ToolContext) -> dict:
    await ensure_indexed(ctx)
    counts = await analyze_workspace(ctx.db, ctx.workspace_id)
    ctx.changed = True
    return counts


@tool("Save an AI note (editable by the user) on a page, a group, or the workspace.")
async def create_note(ctx: ToolContext, content: str, node_id: str | None = None, group_id: str | None = None) -> dict:
    if node_id:
        _node(ctx, node_id)
    row = AiNote(workspace_id=ctx.workspace_id, node_id=node_id, group_id=group_id, content=content[:20000], source_refs=dump_json([node_id] if node_id else []))
    ctx.db.add(row)
    ctx.db.commit()
    return {"note_id": row.id}


@tool("Generate structured notes (Summary, Key Points, Evidence, Related Topics, Open Questions) for a page, group or the workspace.")
async def generate_notes(ctx: ToolContext, node_id: str | None = None, group_id: str | None = None, node_ids: list[str] | None = None) -> dict:
    await ensure_indexed(ctx)
    if node_id:
        _node(ctx, node_id)
        row = await generate_node_notes(ctx.db, node_id)
    elif group_id:
        row = await generate_group_notes(ctx.db, group_id)
    else:
        row = await generate_workspace_notes(ctx.db, ctx.workspace_id, node_ids)
    return {"note_id": row.id, "content": row.content}


@tool("Generate the full research report (markdown) from sources, graph, notes and topics.")
async def generate_report(ctx: ToolContext) -> str:
    await ensure_indexed(ctx)
    generator = build_report(ctx.db, ctx.workspace_id)
    return await generator.__anext__()


async def ensure_indexed(ctx: ToolContext, cap: int = 60) -> int:
    """Index pages missing from the vector store (new captures, or a restart of the in-memory store)."""
    store = get_vector_store()
    present = set((await store.get_node_vectors(ctx.workspace_id)).keys())
    nodes = ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id).all()
    todo = [n for n in nodes if n.id not in present and n.ai_status != "failed"][:cap]
    for node in todo:
        await index_page(node.id)
    if todo:
        ctx.db.expire_all()
    return len(todo)


def describe_tools() -> list[dict]:
    return [{"name": t.name, "description": t.description} for t in TOOLS.values()]
