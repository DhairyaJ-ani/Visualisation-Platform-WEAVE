"""Research Assistant Agent: answers questions grounded in the workspace (RAG + graph + notes)."""

import re

from app.ai.agents.tools import ToolContext, call_tool, ensure_indexed
from app.ai.errors import AIUnavailable
from app.ai.rag.chat import map_citations, prepare_chat, stream_answer
from app.ai.store.vector_store import StoredChunk
from app.models import Node


_BROAD = re.compile(r"topic|summari|overview|main|compare|missing|gap|theme|about", re.I)


def _cards(nodes: list[dict], edges: list[dict], notes: dict) -> list[StoredChunk]:
    """One short factual card per page: topic, keywords, tags, the user's notes and graph links."""
    titles = {n["id"]: n["title"] for n in nodes}
    links: dict[str, list[str]] = {}
    for edge in edges:
        label = edge.get("label") or edge["relation"]
        links.setdefault(edge["source_id"], []).append(f"{titles.get(edge['target_id'], '?')} ({label})")
        links.setdefault(edge["target_id"], []).append(f"{titles.get(edge['source_id'], '?')} ({label})")
    ai_notes = {n["node_id"]: n["content"] for n in notes.get("ai_notes", []) if n.get("node_id")}
    cards = []
    for node in nodes:
        parts = [f"Workspace card for '{node['title']}' ({node['domain']})."]
        if node.get("topic"):
            parts.append(f"Topic: {node['topic']}.")
        if node.get("keywords"):
            parts.append("Keywords: " + ", ".join(node["keywords"]) + ".")
        if node.get("summary"):
            parts.append(f"Summary: {node['summary']}")
        if node["tags"]:
            parts.append("User tags: " + ", ".join(node["tags"]) + ".")
        if node.get("group"):
            parts.append(f"In group '{node['group']}'.")
        if node["notes"].strip():
            parts.append(f"User notes: {node['notes'].strip()[:400]}")
        if node["id"] in links:
            parts.append("Connected to: " + "; ".join(links[node["id"]][:5]) + ".")
        if node["id"] in ai_notes:
            parts.append("AI note (unreviewed): " + ai_notes[node["id"]][:300])
        cards.append(
            StoredChunk(id=f"card:{node['id']}", workspace_id="", node_id=node["id"], chunk_idx=999, url=node["url"], title=node["title"], text=" ".join(parts), hash="", kind="page")
        )
    return cards


async def run(ctx: ToolContext, question: str, *, conversation_id: str | None = None, node_ids: list[str] | None = None) -> dict:
    count = ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id).count()
    if count == 0:
        return {"summary": "This workspace has no pages yet. Add pages with the extension, then ask again.", "answer": "This workspace has no pages yet.", "citations": [], "conversation_id": conversation_id}
    await ensure_indexed(ctx)
    nodes = await call_tool(ctx, "get_nodes", node_ids=node_ids)
    if _BROAD.search(question):
        # Broad questions need each page's topic: run Page Understanding on pages that lack it.
        try:
            for node in [n for n in nodes if not n.get("topic")][:12]:
                await call_tool(ctx, "analyze_page", node_id=node["id"])
            nodes = await call_tool(ctx, "get_nodes", node_ids=node_ids)
        except AIUnavailable:
            raise
        except Exception:
            pass
    edges = await call_tool(ctx, "get_edges")
    notes = await call_tool(ctx, "get_notes")
    await call_tool(ctx, "search_research", query=question)
    prepared = await prepare_chat(
        ctx.db, ctx.workspace_id, question, conversation_id=conversation_id, node_ids=node_ids, group_id=None,
        extra_chunks=_cards(nodes, edges, notes),
    )
    text = ""
    citations: list[dict] = []
    conv = prepared.conversation_id
    async for event, data in stream_answer(ctx.db, prepared):
        if event == "token":
            text += data["text"]
        elif event == "citations":
            citations = data["citations"]
        elif event == "done":
            conv = data.get("conversation_id", conv)
    text = text.strip()
    if not citations:
        citations = map_citations(text, prepared.sources)
    return {"summary": text, "answer": text, "citations": citations, "conversation_id": conv}
