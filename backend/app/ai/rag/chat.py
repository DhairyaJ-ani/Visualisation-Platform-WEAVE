import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.ai.errors import AIUnavailable
from app.ai.guard import call_with_resilience, stream_with_resilience
from app.ai.providers.registry import get_llm
from app.ai.rag.graph_expand import expand
from app.ai.rag.memory import history_text
from app.ai.rag.prompt import RAG_SYSTEM, REWRITE_SYSTEM, answer_prompt
from app.ai.rag.retriever import retrieve
from app.ai.store.vector_store import StoredChunk
from app.ai.tokens import estimate_tokens, log_tokens
from app.ai.jsonutil import dump_json, load_json
from app.models import Conversation, Group, Message, Node
from app.settings import get_settings


@dataclass
class Source:
    n: int
    node_id: str
    title: str
    url: str
    snippet: str
    kind: str


@dataclass
class PreparedChat:
    conversation_id: str
    question: str
    sources: list[Source]
    history: str


def parse_citation_numbers(text: str) -> list[int]:
    return [int(value) for value in re.findall(r"\[(\d+)\]", text)]


def map_citations(text: str, sources: list[Source]) -> list[dict]:
    by_number = {source.n: source for source in sources}
    found = []
    seen: set[int] = set()
    for number in parse_citation_numbers(text):
        source = by_number.get(number)
        if source is None or number in seen:
            continue
        seen.add(number)
        found.append(
            {
                "n": number,
                "node_id": source.node_id,
                "title": source.title,
                "url": source.url,
                "snippet": source.snippet[:240],
            }
        )
    return found


def pack_sources(chunks: list[StoredChunk], max_tokens: int) -> list[Source]:
    grouped: dict[tuple[str, str], list[StoredChunk]] = {}
    order: list[tuple[str, str]] = []
    for chunk in chunks:
        key = (chunk.node_id, chunk.kind)
        if key not in grouped:
            order.append(key)
            grouped[key] = []
        grouped[key].append(chunk)
    sources: list[Source] = []
    used = 0
    for key in order:
        rows = grouped[key]
        snippet = "\n\n".join(row.text for row in rows)
        cost = estimate_tokens(snippet)
        if sources and used + cost > max_tokens:
            remaining = max(0, (max_tokens - used) * 4)
            snippet = snippet[:remaining]
            cost = estimate_tokens(snippet)
            if not snippet.strip():
                break
        if not sources and cost > max_tokens:
            snippet = snippet[: max_tokens * 4]
            cost = estimate_tokens(snippet)
        used += cost
        first = rows[0]
        sources.append(
            Source(
                n=len(sources) + 1,
                node_id=first.node_id,
                title=first.title,
                url=first.url,
                snippet=snippet,
                kind=first.kind,
            )
        )
        if used >= max_tokens:
            break
    return sources


async def prepare_chat(
    db: Session,
    workspace_id: str,
    message: str,
    *,
    conversation_id: str | None,
    node_ids: list[str] | None,
    group_id: str | None,
    extra_chunks: list[StoredChunk] | None = None,
) -> PreparedChat:
    if conversation_id:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None or conversation.workspace_id != workspace_id:
            conversation = Conversation(workspace_id=workspace_id)
            db.add(conversation)
            db.flush()
    else:
        conversation = Conversation(workspace_id=workspace_id)
        db.add(conversation)
        db.flush()
    prior = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    history = history_text(prior)
    rewrite_input = f"{history}\nQuestion: {message}".strip()
    log_tokens("chat-rewrite", rewrite_input)
    try:
        standalone = await call_with_resilience(
            lambda: get_llm().complete(REWRITE_SYSTEM, [{"role": "user", "content": rewrite_input}], max_tokens=200)
        )
    except AIUnavailable:
        from app.settings import ai_fallback_enabled

        if not ai_fallback_enabled():
            raise
        standalone = message  # the question rewrite is optional; retrieval still works with the original wording
    standalone = str(standalone).strip() or message
    allowed = node_ids
    if group_id:
        group = db.get(Group, group_id)
        allowed = load_json(group.member_ids, []) if group is not None else []
        if group is not None and not allowed:
            allowed = [row.id for row in db.query(Node).filter(Node.group_id == group.id).all()]
    hits = await retrieve(workspace_id, standalone, node_ids=allowed)
    expanded = await expand(db, workspace_id, hits)
    if extra_chunks:
        expanded = [*expanded, *[chunk for chunk in extra_chunks if not allowed or chunk.node_id in allowed]]
    budget = max(200, get_settings().max_context_tokens - 400)
    sources = pack_sources(expanded, budget)
    db.add(Message(conversation_id=conversation.id, role="user", content=message))
    db.commit()
    return PreparedChat(conversation_id=conversation.id, question=standalone, sources=sources, history=history)


async def stream_answer(db: Session, prepared: PreparedChat):
    if not prepared.sources:
        text = "Not found in this workspace."
        _save_assistant(db, prepared.conversation_id, text, [])
        yield "token", {"text": text}
        yield "citations", {"citations": []}
        yield "done", {"conversation_id": prepared.conversation_id}
        return
    prompt = answer_prompt(prepared.question, prepared.sources, prepared.history)
    log_tokens("chat-answer", prompt)
    messages = [{"role": "user", "content": prompt}]
    parts: list[str] = []
    try:
        async for token in stream_with_resilience(get_llm(), RAG_SYSTEM, messages, max_tokens=800):
            parts.append(token)
            yield "token", {"text": token}
    except AIUnavailable:
        if not parts:
            raise
        parts.append("\n\n[answer truncated: ai_unavailable]")
    text = "".join(parts).strip()
    citations = map_citations(text, prepared.sources)
    _save_assistant(db, prepared.conversation_id, text, citations)
    yield "citations", {"citations": citations}
    yield "done", {"conversation_id": prepared.conversation_id}


def _save_assistant(db: Session, conversation_id: str, text: str, citations: list[dict]) -> None:
    db.add(
        Message(
            conversation_id=conversation_id,
            role="assistant",
            content=text,
            citations=dump_json(citations),
        )
    )
    db.commit()
