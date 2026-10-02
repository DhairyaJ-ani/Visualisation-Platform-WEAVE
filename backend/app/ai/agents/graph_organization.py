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


async def related_for_node(ctx: ToolContext, node_id: str, limit: int = 4) -> dict:
    """'Find Related' for one page: its best evidence-based matches (similarity plus shared terms/entities) that are not yet connected."""
    from app.ai.organize.relevance import candidate_pairs
    from app.ai.organize.suggestions import is_on_topic
    from app.ai.jsonutil import load_json

    await ensure_indexed(ctx)
    nodes = ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id).all()
    usable = [n for n in nodes if n.id == node_id or is_on_topic(load_json(n.relevance, {}))]
    vectors = None
    if get_settings().embed_provider != "hash":
        vectors = await get_vector_store().get_node_vectors(ctx.workspace_id)
    pairs = [p for p in candidate_pairs(usable, vectors, only=node_id)][:limit]
    for p in pairs:
        other = p.b if p.a == node_id else p.a
        await call_tool(ctx, "suggest_relationship", source_id=node_id, target_id=other, reason=p.reason, relation="related")
    items = suggestion_items(ctx)
    mine = [e for e in items["edges"] if node_id in (e["source_id"], e["target_id"])]
    if mine:
        summary = f"{len(mine)} related page{'s' if len(mine) != 1 else ''} suggested for review."
    else:
        summary = "No related pages found: no other page shares enough specific terms or names with this one. Add more sources on this topic, or connect pages yourself."
    return {"summary": summary, "suggestions": {"edges": mine, "groups": [], "topics": []}}
