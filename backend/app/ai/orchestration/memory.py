"""Persistent Research Memory storage and offline-capable retrieval.

Distinguishes verified empirical outcomes and researcher feedback from
AI-generated suggestions so unverified AI claims are never stored as established
scientific knowledge.
"""

import re
from typing import Any

from sqlalchemy.orm import Session

from app.ai.jsonutil import dump_json, load_json
from app.ai.orchestration.models import ResearchMemory

VALID_MEMORY_TYPES = {
    "experiment_config",
    "error",
    "fix",
    "dataset",
    "research_direction",
    "task_outcome",
    "researcher_feedback",
}

VALID_VERIFICATION_STATUSES = {"verified", "ai_suggestion", "unverified"}

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _tokens(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall((text or "").lower()) if len(t) > 1}


def memory_out(row: ResearchMemory) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "task_id": row.task_id,
        "experiment_id": row.experiment_id,
        "kind": row.memory_type,
        "memory_type": row.memory_type,
        "title": row.title,
        "detail": row.content,
        "content": row.content,
        "tags": load_json(row.tags_json, []),
        "metadata": load_json(row.metadata_json, {}),
        "verification_status": row.verification_status,
        "verified": row.verification_status == "verified",
        "source_agent": row.source_agent,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def save_memory(
    db: Session,
    *,
    memory_type: str,
    title: str,
    content: str,
    workspace_id: str | None = None,
    task_id: str | None = None,
    experiment_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
    verification_status: str = "ai_suggestion",
    source_agent: str = "orchestrator",
) -> ResearchMemory:
    """Persist a research memory entry.

    Only empirical execution outcomes or explicit researcher feedback should use
    verification_status='verified'. AI-generated hypotheses or interpretations
    must use 'ai_suggestion' or 'unverified'.
    """
    if memory_type not in VALID_MEMORY_TYPES:
        raise ValueError(f"Unsupported memory_type: {memory_type}")
    if verification_status not in VALID_VERIFICATION_STATUSES:
        raise ValueError(f"Unsupported verification_status: {verification_status}")

    row = ResearchMemory(
        workspace_id=workspace_id,
        task_id=task_id,
        experiment_id=experiment_id,
        memory_type=memory_type,
        title=title.strip()[:240],
        content=content.strip()[:8000],
        tags_json=dump_json(tags or []),
        metadata_json=dump_json(metadata or {}),
        verification_status=verification_status,
        source_agent=source_agent,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def search_memory(
    db: Session,
    *,
    query: str = "",
    workspace_id: str | None = None,
    memory_type: str | None = None,
    verification_status: str | None = None,
    include_global: bool = True,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Retrieve and rank research memory entries by relevance and verification status."""
    q = db.query(ResearchMemory)
    if workspace_id is not None:
        if include_global:
            q = q.filter((ResearchMemory.workspace_id == workspace_id) | (ResearchMemory.workspace_id.is_(None)))
        else:
            q = q.filter(ResearchMemory.workspace_id == workspace_id)
    if memory_type:
        q = q.filter(ResearchMemory.memory_type == memory_type)
    if verification_status:
        q = q.filter(ResearchMemory.verification_status == verification_status)

    rows = q.order_by(ResearchMemory.created_at.desc()).limit(250).all()
    if not query.strip():
        return [memory_out(r) for r in rows[:limit]]

    q_tokens = _tokens(query)
    scored: list[tuple[float, ResearchMemory]] = []
    for row in rows:
        tags = load_json(row.tags_json, [])
        doc_text = f"{row.title} {row.content} {' '.join(tags)} {row.memory_type}"
        d_tokens = _tokens(doc_text)
        overlap = len(q_tokens & d_tokens)
        if overlap == 0 and query.lower() not in doc_text.lower():
            continue
        score = overlap / max(len(q_tokens), 1)
        if row.workspace_id == workspace_id and workspace_id is not None:
            score += 0.25
        if row.verification_status == "verified":
            score += 0.35
        scored.append((score, row))

    scored.sort(key=lambda item: (item[0], item[1].created_at), reverse=True)
    return [{**memory_out(r), "relevance_score": round(score, 3)} for score, r in scored[:limit]]
