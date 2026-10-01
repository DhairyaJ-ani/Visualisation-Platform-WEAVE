import json

from sqlalchemy.orm import Session

from app.ai.guard import complete_json
from app.ai.organize.relevance import candidate_pairs, page_text, score_relevance, topic_clusters
from app.ai.providers.registry import get_llm, get_vector_store, resolve_provider
from app.ai.schemas import ClusterLabel, RelevanceCheck, SuggestionReasons
from app.ai.tokens import clamp_words, log_tokens
from app.ai.jsonutil import dump_json, load_json
from app.models import Edge, Group, Node, Topic, Workspace
from app.settings import get_settings


async def assess_relevance(db: Session, workspace: Workspace, nodes: list[Node], edges: list[Edge]) -> dict[str, dict]:
    """Score every page against the workspace topic and store the verdict. User decisions are never overridden."""
    scored = score_relevance(nodes, workspace.name, workspace.description or "", workspace.notes or "", edges)
    hosted = resolve_provider(get_settings()) in {"openai", "anthropic", "ollama", "gemini"}
    verdicts: dict[str, dict] = {}
    for node in nodes:
        previous = load_json(node.relevance, {})
        if previous.get("decided") == "user":
            verdicts[node.id] = previous
            continue
        result = scored[node.id]
        verdict = result.as_dict()
        if hosted and result.borderline and result.status != "unknown":
            try:
                title, body = page_text(node)
                check = await complete_json(
                    get_llm(),
                    'Decide if a page belongs in a research workspace. Return JSON {"relevant": true|false, "reason": "<one sentence>"}.',
                    [{"role": "user", "content": f"Workspace: {workspace.name}\nTopic words: {', '.join(result.shared_terms[:8]) or 'none'}\nPage: {title}\n{body[:600]}"}],
                    RelevanceCheck,
                )
                verdict["status"] = "relevant" if check.relevant else "off_topic"
                verdict["reason"] = check.reason[:240]
                verdict["method"] = "llm"
            except Exception:
                pass
        verdict["decided"] = "auto"
        node.relevance = json.dumps(verdict)
        verdicts[node.id] = verdict
    db.commit()
    return verdicts


def is_on_topic(verdict: dict | None) -> bool:
    return (verdict or {}).get("status") in {None, "relevant", "unknown", "kept"}


async def analyze_workspace(db: Session, workspace_id: str) -> dict[str, int]:
    workspace = db.get(Workspace, workspace_id)
    all_nodes = db.query(Node).filter(Node.workspace_id == workspace_id).all()
    edges = db.query(Edge).filter(Edge.workspace_id == workspace_id).all()
    verdicts = await assess_relevance(db, workspace, all_nodes, edges)
    nodes = {row.id: row for row in all_nodes if is_on_topic(verdicts.get(row.id))}
    existing = {tuple(sorted((edge.source_id, edge.target_id))): edge for edge in edges}

    vectors = None
    if get_settings().embed_provider != "hash":
        vectors = await get_vector_store().get_node_vectors(workspace_id)
    pairs = candidate_pairs(list(nodes.values()), vectors)
    created = 0
    keep_keys = set()
    for pair in pairs:
        key = tuple(sorted((pair.a, pair.b)))
        keep_keys.add(key)
        if key in existing:
            continue
        db.add(
            Edge(
                workspace_id=workspace_id, source_id=key[0], target_id=key[1], relation="related", label=pair.label[:160],
                origin="ai", status="suggested", reason=pair.reason, score=pair.score,
            )
        )
        created += 1
    for edge in edges:
        key = tuple(sorted((edge.source_id, edge.target_id)))
        if edge.origin == "ai" and edge.status == "suggested" and key not in keep_keys:
            db.delete(edge)

    groups = db.query(Group).filter(Group.workspace_id == workspace_id).all()
    linked: dict[str, list[str]] = {}
    for node in all_nodes:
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

    topic_count = group_count = 0
    for label, members in topic_clusters(list(nodes.values()), pairs):
        db.add(Topic(workspace_id=workspace_id, label=label, description=f"Pages about {label.lower()}.", node_ids=dump_json(members)))
        topic_count += 1
        if frozenset(members) in blocked:
            continue
        xs = [nodes[i].x for i in members]
        ys = [nodes[i].y for i in members]
        left, top = min(xs) - 28, min(ys) - 58
        db.add(
            Group(
                workspace_id=workspace_id, name=label[:160], color="#e8f0fe", x=left, y=top, width=max(320, max(xs) + 240 - left),
                height=max(220, max(ys) + 180 - top), origin="ai", status="suggested", member_ids=dump_json(members),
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
