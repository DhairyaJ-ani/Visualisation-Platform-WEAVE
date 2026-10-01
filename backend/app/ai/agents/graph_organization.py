"""Graph Organization Agent: proposes related pages, topics, clusters and relationship types.

Everything it produces is stored as a suggestion (origin="ai", status="suggested") for the user to accept or reject.
"""

from app.ai.agents.tools import ToolContext, call_tool, ensure_indexed
from app.ai.guard import complete_json
from app.ai.jsonutil import load_json
from app.ai.organize.similarity import top_neighbor_pairs
from app.ai.organize.suggestions import _reasons
from app.ai.providers.registry import effective_threshold, get_vector_store
from app.models import Edge, Group, Node, Topic
from app.settings import get_settings


def suggestion_items(ctx: ToolContext) -> dict:
    nodes = {n.id: n for n in ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id).all()}
    edges = ctx.db.query(Edge).filter(Edge.workspace_id == ctx.workspace_id, Edge.origin == "ai", Edge.status == "suggested").all()
    groups = ctx.db.query(Group).filter(Group.workspace_id == ctx.workspace_id, Group.origin == "ai", Group.status == "suggested").all()
    return {
        "edges": [
            {
                "id": e.id,
                "source_id": e.source_id,
                "target_id": e.target_id,
                "source_title": nodes[e.source_id].title if e.source_id in nodes else e.source_id,
                "target_title": nodes[e.target_id].title if e.target_id in nodes else e.target_id,
                "relation": e.relation,
                "reason": e.reason or e.label,
                "score": e.score,
            }
            for e in edges
        ],
        "groups": [
            {
                "id": g.id,
                "name": g.name,
                "member_ids": load_json(g.member_ids, []),
                "member_titles": [nodes[i].title for i in load_json(g.member_ids, []) if i in nodes],
            }
            for g in groups
        ],
        "topics": [
            {"label": t.label, "description": t.description, "node_ids": load_json(t.node_ids, [])}
            for t in ctx.db.query(Topic).filter(Topic.workspace_id == ctx.workspace_id).all()
        ],
    }


async def run(ctx: ToolContext) -> dict:
    counts = await call_tool(ctx, "organize_graph")
    items = suggestion_items(ctx)
    n = len(items["edges"])
    summary = (
        f"Found {n} suggested connection{'s' if n != 1 else ''} and {len(items['groups'])} suggested group"
        f"{'s' if len(items['groups']) != 1 else ''} across {counts['topics']} topic{'s' if counts['topics'] != 1 else ''}. "
        "Review them in the Suggestions tab; nothing has been added to your graph yet."
    )
    return {"summary": summary, "suggestions": items, "counts": counts}


async def related_for_node(ctx: ToolContext, node_id: str, limit: int = 3) -> dict:
    """'Find Related' for one page: its closest neighbours that are not already connected."""
    await ensure_indexed(ctx)
    vectors = await get_vector_store().get_node_vectors(ctx.workspace_id)
    if node_id not in vectors:
        return {"summary": "This page has no readable text to compare yet.", "suggestions": {"edges": [], "groups": [], "topics": []}}
    threshold = max(0.12, effective_threshold(get_settings()) - 0.1)
    pairs = [p for p in top_neighbor_pairs(vectors, k=limit + 2, threshold=threshold) if node_id in p[:2]]
    pairs.sort(key=lambda p: -p[2])
    nodes = {n.id: n for n in ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id).all()}
    reasons = await _reasons(pairs[: limit + 2], nodes) if pairs else {}
    made = 0
    for left, right, _score in pairs:
        if made >= limit:
            break
        other = right if left == node_id else left
        reason, relation = reasons.get(tuple(sorted((left, right))), ("These pages share a concept.", "related"))
        result = await call_tool(ctx, "suggest_relationship", source_id=node_id, target_id=other, reason=reason, relation=relation)
        made += 0 if result.get("skipped") else 1
    items = suggestion_items(ctx)
    mine = [e for e in items["edges"] if node_id in (e["source_id"], e["target_id"])]
    return {
        "summary": f"{len(mine)} related page{'s' if len(mine) != 1 else ''} suggested for review." if mine else "No new related pages found.",
        "suggestions": {"edges": mine, "groups": [], "topics": []},
    }
