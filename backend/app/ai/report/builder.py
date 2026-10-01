import re

from sqlalchemy.orm import Session

from app.ai.guard import complete_json
from app.ai.insights.metrics import compute_metrics, graph_hash
from app.ai.providers.registry import get_llm
from app.ai.schemas import ReportSynthesis, SectionBody
from app.ai.tokens import log_tokens
from app.ai.jsonutil import load_json
from app.models import Conversation, Edge, Message, Node, Report, Topic, Workspace

SECTION_SYSTEM = "Summarize these research notes in markdown sentences. Cite claims as [n] using the given source numbers. Return JSON {\"text\": \"...\"}."
SYNTH_SYSTEM = "Synthesize the section summaries. Cite claims as [n]. Return JSON with executive_summary, key_findings, open_questions, and conclusion."


def _source_line(node: Node, number: int, limit: int) -> str:
    body = (node.content_text or node.preview or node.notes or "")[:limit]
    extra = ""
    if node.notes and node.content_text:
        extra += f"\nResearcher note: {node.notes[:200]}"
    tags = ", ".join(load_json(node.tags_json, []))
    if tags:
        extra += f"\nTags: {tags}"
    return f"[{number}] {node.title}\n{body}{extra}"


def _insight_lines(nodes: list[Node], edges: list[Edge], titles: dict[str, str]) -> str:
    metrics = compute_metrics([n.id for n in nodes], [(e.source_id, e.target_id) for e in edges])
    lines = []
    if metrics["hubs"]:
        lines.append("- Most connected sources: " + ", ".join(titles[i] for i in metrics["hubs"] if i in titles))
    if metrics["isolated"]:
        lines.append("- Not yet connected to anything: " + ", ".join(titles[i] for i in metrics["isolated"][:6] if i in titles))
    groups = [c for c in metrics["components"] if len(c) > 1]
    if groups:
        lines.append(f"- {len(groups)} connected cluster(s) in the researcher's graph")
    return "\n".join(lines) or "- The graph has no connections yet, so no structural insights are available."


async def build_report(db: Session, workspace_id: str):
    digest = graph_hash(db, workspace_id)
    cached = (
        db.query(Report)
        .filter(Report.workspace_id == workspace_id, Report.graph_hash == digest)
        .order_by(Report.created_at.desc())
        .first()
    )
    if cached is not None:
        yield cached.markdown
        return

    workspace = db.get(Workspace, workspace_id)
    nodes = db.query(Node).filter(Node.workspace_id == workspace_id).order_by(Node.title.asc()).all()
    numbered = {node.id: index for index, node in enumerate(nodes, start=1)}
    topics = db.query(Topic).filter(Topic.workspace_id == workspace_id).all()
    edges = db.query(Edge).filter(Edge.workspace_id == workspace_id, Edge.status == "active").all()
    titles = {node.id: node.title for node in nodes}
    urls = {node.id: node.url for node in nodes}

    objective = (workspace.description or "").strip() if workspace else ""
    if not objective:
        conversation_ids = [
            row.id for row in db.query(Conversation.id).filter(Conversation.workspace_id == workspace_id).all()
        ]
        last_user = None
        if conversation_ids:
            last_user = (
                db.query(Message)
                .filter(Message.conversation_id.in_(conversation_ids), Message.role == "user")
                .order_by(Message.created_at.desc())
                .first()
            )
        objective = last_user.content if last_user else "Add a workspace description to set the research objective."

    topic_bits = []
    if topics:
        for topic in topics:
            member_lines = []
            for node_id in load_json(topic.node_ids, []):
                node = next((item for item in nodes if item.id == node_id), None)
                if node is None:
                    continue
                member_lines.append(_source_line(node, numbered[node.id], 500))
            prompt = f"Topic: {topic.label}\n" + "\n".join(member_lines)
            log_tokens("report-section", prompt)
            body = await complete_json(get_llm(), SECTION_SYSTEM, [{"role": "user", "content": prompt}], SectionBody)
            topic_bits.append((topic.label, body.text))
    elif nodes:
        prompt = "\n".join(_source_line(node, numbered[node.id], 400) for node in nodes)
        log_tokens("report-section", prompt)
        body = await complete_json(get_llm(), SECTION_SYSTEM, [{"role": "user", "content": prompt}], SectionBody)
        topic_bits.append(("Collected sources", body.text))

    synthesis_prompt = "\n\n".join(f"## {label}\n{text}" for label, text in topic_bits) or "No sources."
    log_tokens("report-synthesis", synthesis_prompt)
    synthesis = await complete_json(get_llm(), SYNTH_SYSTEM, [{"role": "user", "content": synthesis_prompt}], ReportSynthesis)

    relationships = []
    for edge in edges:
        reason = f" — {edge.reason}" if edge.reason else ""
        relationships.append(f"- {titles.get(edge.source_id, edge.source_id)} → {titles.get(edge.target_id, edge.target_id)}{reason}")
    if not relationships:
        relationships.append("- No active connections yet.")

    major = "\n".join(f"### {label}\n\n{text}" for label, text in topic_bits) or "No topics yet."
    questions = "\n".join(f"- {item}" for item in synthesis.open_questions) or "- None yet."
    draft = "\n".join(
        [
            f"# {workspace.name if workspace else 'Research report'}",
            "",
            "## Research Objective",
            "",
            objective,
            "",
            "## Executive Summary",
            "",
            synthesis.executive_summary,
            "",
            "## Major Topics",
            "",
            major,
            "",
            "## Key Findings",
            "",
            synthesis.key_findings,
            "",
            "## Source Relationships",
            "",
            "\n".join(relationships),
            "",
            "## Research Insights",
            "",
            _insight_lines(nodes, edges, titles),
            "",
            "## Open Questions",
            "",
            questions,
            "",
            "## Conclusion",
            "",
            synthesis.conclusion,
            "",
        ]
    )
    cited = []
    for number in re.findall(r"\[(\d+)\]", draft):
        value = int(number)
        if value not in cited and any(index == value for index in numbered.values()):
            cited.append(value)
    by_number = {index: node for node, index in numbered.items()}
    reference_lines = []
    for number in cited:
        node_id = by_number[number]
        url = urls.get(node_id) or ""
        reference_lines.append(f"[{number}] {titles.get(node_id, node_id)}" + (f" — {url}" if url else ""))
    markdown = draft + "## References\n\n" + ("\n".join(reference_lines) if reference_lines else "None cited.")
    # Drop citations that do not map to a node. References are built only from surviving numbers.
    def _keep(match: re.Match) -> str:
        value = int(match.group(1))
        return match.group(0) if value in cited else ""

    markdown = re.sub(r"\[(\d+)\]", _keep, markdown)
    import json as _json

    sources = [{"n": n, "node_id": nid, "title": titles.get(nid, nid), "url": urls.get(nid, "")} for nid, n in numbered.items()]
    db.add(Report(workspace_id=workspace_id, markdown=markdown, sources=_json.dumps(sources), graph_hash=digest))
    db.commit()
    yield markdown
