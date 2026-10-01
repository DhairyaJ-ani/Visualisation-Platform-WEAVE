from sqlalchemy.orm import Session

from app.ai.guard import complete_json
from app.ai.organize.clustering import cluster_vectors
from app.ai.organize.similarity import top_neighbor_pairs
from app.ai.providers.registry import effective_threshold, get_llm, get_vector_store
from app.ai.schemas import ClusterLabel, SuggestionReasons
from app.ai.tokens import clamp_words, log_tokens
from app.ai.jsonutil import dump_json, load_json
from app.models import Edge, Group, Node, Topic
from app.settings import get_settings


async def analyze_workspace(db: Session, workspace_id: str) -> dict[str, int]:
    settings = get_settings()
    vectors = await get_vector_store().get_node_vectors(workspace_id)
    nodes = {row.id: row for row in db.query(Node).filter(Node.workspace_id == workspace_id).all()}
    edges = db.query(Edge).filter(Edge.workspace_id == workspace_id).all()
    existing = {tuple(sorted((edge.source_id, edge.target_id))): edge for edge in edges}
    pairs = [
        pair
        for pair in top_neighbor_pairs(vectors, k=3, threshold=effective_threshold(settings))
        if pair[0] in nodes and pair[1] in nodes
    ]
    fresh = [pair for pair in pairs if tuple(sorted((pair[0], pair[1]))) not in existing]
    reasons = await _reasons(fresh, nodes) if fresh else {}
    created = 0
    for left, right, score in fresh:
        key = tuple(sorted((left, right)))
        if key in existing:
            continue
        reason, relation = reasons.get(key, ("These pages share a concept.", "related"))
        reason = clamp_words(reason, 25)
        db.add(
            Edge(
                workspace_id=workspace_id,
                source_id=key[0],
                target_id=key[1],
                relation=relation,
                label=reason[:160],
                origin="ai",
                status="suggested",
                reason=reason,
                score=score,
            )
        )
        created += 1

    candidate_keys = {tuple(sorted((left, right))) for left, right, _score in pairs}
    for edge in edges:
        key = tuple(sorted((edge.source_id, edge.target_id)))
        if edge.origin == "ai" and edge.status == "suggested" and key not in candidate_keys:
            db.delete(edge)

    groups = db.query(Group).filter(Group.workspace_id == workspace_id).all()
    linked: dict[str, list[str]] = {}
    for node in nodes.values():
        if node.group_id:
            linked.setdefault(node.group_id, []).append(node.id)
    blocked = set()
    for group in groups:
        members = load_json(group.member_ids, []) or linked.get(group.id, [])
        if group.origin == "ai" and group.status in {"dismissed", "active"}:
            blocked.add(frozenset(members))
        elif group.origin != "ai" and members:
            blocked.add(frozenset(members))
    for group in list(groups):
        if group.origin == "ai" and group.status == "suggested":
            db.delete(group)
    db.query(Topic).filter(Topic.workspace_id == workspace_id).delete(synchronize_session=False)

    clusters = cluster_vectors(vectors, distance_threshold=max(0.05, 1 - effective_threshold(settings)))
    topic_count = 0
    group_count = 0
    for members in clusters:
        member_set = frozenset(members)
        label = await _label(members, nodes)
        db.add(
            Topic(
                workspace_id=workspace_id,
                label=label.label,
                description=label.description,
                node_ids=dump_json(members),
            )
        )
        topic_count += 1
        if member_set in blocked:
            continue
        xs = [nodes[item].x for item in members if item in nodes]
        ys = [nodes[item].y for item in members if item in nodes]
        left = (min(xs) if xs else 40) - 28
        top = (min(ys) if ys else 40) - 58
        db.add(
            Group(
                workspace_id=workspace_id,
                name=label.label[:160] or "Topic",
                color="#e8f0fe",
                x=left,
                y=top,
                width=max(320, (max(xs) if xs else left) + 240 - left),
                height=max(220, (max(ys) if ys else top) + 180 - top),
                origin="ai",
                status="suggested",
                member_ids=dump_json(members),
            )
        )
        group_count += 1
    db.commit()
    return {"suggested_edges": created, "suggested_groups": group_count, "topics": topic_count}


async def _reasons(pairs: list[tuple[str, str, float]], nodes: dict[str, Node]) -> dict[tuple[str, str], tuple[str, str]]:
    lines = ["Name the shared concept for each pair in 25 words or fewer."]
    for left, right, _score in pairs:
        lines.append(f"PAIR {left} {right}")
        lines.append(f"A: {nodes[left].title}\n{_blurb(nodes[left])}")
        lines.append(f"B: {nodes[right].title}\n{_blurb(nodes[right])}")
    prompt = "\n".join(lines)
    log_tokens("suggestions", prompt)
    parsed = await complete_json(
        get_llm(),
        "Return JSON items with a, b, reason, and relation. reason names the shared concept in 25 words or fewer. relation is one of related, supports, reference.",
        [{"role": "user", "content": prompt}],
        SuggestionReasons,
    )
    allowed = {"related", "supports", "reference"}
    return {
        tuple(sorted((item.a, item.b))): (item.reason, item.relation if item.relation in allowed else "related")
        for item in parsed.items
    }


async def _label(members: list[str], nodes: dict[str, Node]) -> ClusterLabel:
    lines = ["Label this cluster."]
    for node_id in members:
        node = nodes.get(node_id)
        if node is None:
            continue
        lines.append(f"- {node.title}: {_blurb(node)[:280]}")
    prompt = "\n".join(lines)
    log_tokens("cluster-label", prompt)
    parsed = await complete_json(
        get_llm(),
        'Return JSON {"label": "2-4 words", "description": "1 sentence"}.',
        [{"role": "user", "content": prompt}],
        ClusterLabel,
    )
    words = parsed.label.split()
    label = " ".join(words[:4]) if words else "Shared Theme"
    return ClusterLabel(label=label, description=parsed.description)


def _blurb(node: Node) -> str:
    return (node.content_text or node.preview or node.notes or "")[:400]
