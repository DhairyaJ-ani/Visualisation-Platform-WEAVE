from sqlalchemy.orm import Session

from app.ai.guard import complete_json
from app.ai.providers.registry import get_llm, get_vector_store
from app.ai.schemas import GeneratedNotes, SectionBody
from app.ai.tokens import clamp_words, estimate_tokens, log_tokens
from app.ai.jsonutil import dump_json, load_json
from app.models import AiNote, Group, Node
from app.settings import get_settings

class NoContent(Exception):
    """The page has no text to write notes from."""


NOTES_SYSTEM = (
    "Write research notes from the supplied sources only. "
    "Return JSON with summary, key_points, evidence, related_topics, and open_questions. "
    "Each evidence quote is 25 words or fewer and includes the node id."
)


def render_notes(parsed: GeneratedNotes) -> str:
    lines = [parsed.summary, "", "## Key points"]
    lines += [f"- {point}" for point in parsed.key_points]
    lines += ["", "## Evidence"]
    for item in parsed.evidence:
        lines.append(f'- "{item.quote}" ({item.node_id})')
    lines += ["", "## Related topics"]
    lines += [f"- {topic}" for topic in parsed.related_topics]
    lines += ["", "## Open questions"]
    lines += [f"- {question}" for question in parsed.open_questions]
    return "\n".join(lines)


def _clamp_notes(parsed: GeneratedNotes) -> GeneratedNotes:
    parsed.evidence = [
        item.model_copy(update={"quote": clamp_words(item.quote, 25)}) for item in parsed.evidence
    ]
    return parsed


async def generate_node_notes(db: Session, node_id: str) -> AiNote:
    node = db.get(Node, node_id)
    if node is None:
        raise LookupError(node_id)
    chunks = await get_vector_store().list_chunks(node.workspace_id, [node.id])
    context = "\n\n".join(chunk.text for chunk in chunks if chunk.kind == "page") or (node.content_text or "")
    if len(context.strip()) < 40:
        context = "\n".join(p for p in (node.preview, node.notes) if p and p.strip())
    if len(context.strip()) < 40:
        # Nothing was captured with this page. Try reading the public page once before giving up.
        from app.ai.ingest.pipeline import fetch_and_index

        await fetch_and_index(node.id)
        db.refresh(node)
        context = node.content_text or ""
    if len(context.strip()) < 40:
        raise NoContent("No readable text was captured for this page, so there is nothing to write notes from. Open it and use the extension's “Save readable page text”, or add your own notes.")
    parsed = await _notes_from_context(context, [node.id])
    return _replace_ai_note(db, node.workspace_id, parsed, node_id=node.id, group_id=None, refs=[node.id])


async def generate_group_notes(db: Session, group_id: str) -> AiNote:
    group = db.get(Group, group_id)
    if group is None:
        raise LookupError(group_id)
    node_ids = load_json(group.member_ids, [])
    if not node_ids:
        node_ids = [row.id for row in db.query(Node).filter(Node.group_id == group.id).all()]
    nodes = db.query(Node).filter(Node.id.in_(node_ids)).all() if node_ids else []
    store = get_vector_store()
    chunks = await store.list_chunks(group.workspace_id, node_ids) if node_ids else []
    by_node: dict[str, str] = {}
    for chunk in chunks:
        if chunk.kind != "page":
            continue
        by_node[chunk.node_id] = (by_node.get(chunk.node_id, "") + "\n" + chunk.text).strip()
    for node in nodes:
        by_node.setdefault(node.id, node.content_text or "")
    combined = "\n\n".join(f"NODE {node_id}\n{text}" for node_id, text in by_node.items())
    budget = get_settings().max_context_tokens
    if estimate_tokens(combined) > budget:
        partials = []
        for node_id, text in by_node.items():
            log_tokens("group-note-map", text)
            section = await complete_json(
                get_llm(),
                "Summarize this source in one paragraph and cite it as [1] only if needed. Return JSON {\"text\": \"...\"}.",
                [{"role": "user", "content": f"NODE {node_id}\n{text[: budget * 4]}"}],
                SectionBody,
            )
            partials.append(f"NODE {node_id}\n{section.text}")
        combined = "\n\n".join(partials)
    parsed = await _notes_from_context(combined, node_ids)
    return _replace_ai_note(db, group.workspace_id, parsed, node_id=None, group_id=group.id, refs=node_ids)


async def generate_workspace_notes(db: Session, workspace_id: str, node_ids: list[str] | None = None) -> AiNote:
    """Notes for the whole workspace, or for an explicit selection of pages."""
    query = db.query(Node).filter(Node.workspace_id == workspace_id)
    if node_ids:
        query = query.filter(Node.id.in_(node_ids))
    nodes = query.order_by(Node.created_at).all()
    budget_chars = get_settings().max_context_tokens * 3
    per_node = max(300, budget_chars // max(1, len(nodes)))
    combined = "\n\n".join(
        f"NODE {node.id} ({node.title})\n{(node.content_text or node.preview or node.notes or '')[:per_node]}" for node in nodes
    )
    ids = [node.id for node in nodes]
    parsed = await _notes_from_context(combined, ids)
    return _replace_ai_note(db, workspace_id, parsed, node_id=None, group_id=None, refs=ids, scope="workspace" if not node_ids else "selection")


async def _notes_from_context(context: str, node_ids: list[str]) -> GeneratedNotes:
    primary = node_ids[0] if node_ids else "unknown"
    prompt = f"NODE {primary}\n{context}"
    log_tokens("notes", prompt)
    parsed = await complete_json(
        get_llm(),
        NOTES_SYSTEM,
        [{"role": "user", "content": prompt}],
        GeneratedNotes,
    )
    return _clamp_notes(parsed)


def _replace_ai_note(
    db: Session,
    workspace_id: str,
    parsed: GeneratedNotes,
    *,
    node_id: str | None,
    group_id: str | None,
    refs: list[str],
    scope: str = "",
) -> AiNote:
    query = db.query(AiNote).filter(AiNote.workspace_id == workspace_id)
    if node_id:
        query = query.filter(AiNote.node_id == node_id)
    elif group_id:
        query = query.filter(AiNote.group_id == group_id)
    elif scope == "workspace":
        query = query.filter(AiNote.node_id.is_(None), AiNote.group_id.is_(None))
    else:
        query = query.filter(AiNote.id == "")  # a selection note is kept alongside others
    query.delete(synchronize_session=False)
    row = AiNote(
        workspace_id=workspace_id,
        node_id=node_id,
        group_id=group_id,
        content=render_notes(parsed),
        source_refs=dump_json(refs),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
