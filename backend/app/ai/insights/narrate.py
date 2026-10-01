import json

from sqlalchemy.orm import Session

from app.ai.guard import complete_json
from app.ai.insights.metrics import compute_metrics, graph_hash
from app.ai.providers.registry import get_llm
from app.ai.schemas import InsightsNarrative
from app.ai.tokens import log_tokens
from app.ai.jsonutil import load_json
from app.models import Edge, Insight, Node, Topic

NARRATE_SYSTEM = (
    "Narrate the graph metrics. Return JSON with key_clusters, hub_sources, isolated_sources, and potential_gaps. "
    "Gaps are suggested, not facts."
)


async def load_insights(db: Session, workspace_id: str) -> dict:
    digest = graph_hash(db, workspace_id)
    cached = (
        db.query(Insight)
        .filter(Insight.workspace_id == workspace_id, Insight.graph_hash == digest)
        .order_by(Insight.created_at.desc())
        .first()
    )
    if cached is not None:
        payload = json.loads(cached.payload)
        payload["cached"] = True
        return payload

    nodes = db.query(Node).filter(Node.workspace_id == workspace_id).all()
    edges = db.query(Edge).filter(Edge.workspace_id == workspace_id, Edge.status == "active").all()
    titles = {node.id: node.title for node in nodes}
    metrics = compute_metrics([node.id for node in nodes], [(edge.source_id, edge.target_id) for edge in edges])
    topics = db.query(Topic).filter(Topic.workspace_id == workspace_id).all()
    prompt = _prompt(metrics, titles, topics)
    log_tokens("insights", prompt)
    narrative = await complete_json(get_llm(), NARRATE_SYSTEM, [{"role": "user", "content": prompt}], InsightsNarrative)
    payload = {
        "metrics": metrics,
        "narrative": narrative.model_dump(),
        "graph_hash": digest,
        "cached": False,
    }
    db.add(Insight(workspace_id=workspace_id, payload=json.dumps(payload), graph_hash=digest))
    db.commit()
    return payload


def _prompt(metrics: dict, titles: dict[str, str], topics: list[Topic]) -> str:
    lines = ["Graph metrics and titles. Do not invent sources that are not listed."]
    lines.append("HUBS " + ", ".join(titles.get(node, node) for node in metrics["hubs"]))
    lines.append("ISOLATED " + ", ".join(titles.get(node, node) for node in metrics["isolated"]))
    lines.append("BRIDGES " + ", ".join(titles.get(node, node) for node in metrics["bridge_nodes"]))
    for topic in topics:
        members = ", ".join(titles.get(node_id, node_id) for node_id in load_json(topic.node_ids, []))
        lines.append(f"TOPIC {topic.label}: {members}")
    return "\n".join(lines)
