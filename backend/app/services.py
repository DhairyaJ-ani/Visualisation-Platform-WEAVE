import json
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import (
    Edge,
    Group,
    Node,
    ResearchSession,
    SessionEvent,
    Workspace,
    utcnow,
)

RELATIONS = {"related", "reference", "parent", "child", "supports", "custom"}
CATEGORIES = {
    "important",
    "reference",
    "background",
    "paper",
    "documentation",
    "question",
    "to-read",
}
RELATION_LABELS = {
    "related": "Related",
    "reference": "Reference",
    "parent": "Parent",
    "child": "Child",
    "supports": "Supports",
    "custom": "Custom",
}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def iso(value: datetime | None) -> str:
    if value is None:
        return utcnow().isoformat()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def normalize_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise HTTPException(400, "A URL is required")
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(400, "Only http and https pages can be added")
    return raw


def url_key(url: str) -> str:
    """Identity of a page inside a workspace: host and path without www, trailing slash, scheme or fragment."""
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    return f"{host}{path}{'?' + parsed.query if parsed.query else ''}"


def domain_of(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host.removeprefix("www.")


def clean_tags(tags: list[str] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for tag in tags or []:
        value = tag.strip().lstrip("#")
        key = value.lower()
        if not value or key in seen:
            continue
        seen.add(key)
        out.append(value[:40])
        if len(out) >= 24:
            break
    return out


def parse_tags(raw: str | None) -> list[str]:
    try:
        data = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [str(item) for item in data]


def touch(workspace: Workspace) -> None:
    workspace.updated_at = utcnow()


def workspace_out(db: Session, workspace: Workspace) -> dict:
    count = db.query(Node).filter(Node.workspace_id == workspace.id).count()
    edge_count = db.query(Edge).filter(Edge.workspace_id == workspace.id).count()
    group_count = db.query(Group).filter(Group.workspace_id == workspace.id).count()
    return {
        "id": workspace.id,
        "name": workspace.name,
        "description": workspace.description or "",
        "notes": workspace.notes or "",
        "color": workspace.color or "#d6ff4a",
        "created_at": iso(workspace.created_at),
        "updated_at": iso(workspace.updated_at),
        "node_count": count,
        "edge_count": edge_count,
        "group_count": group_count,
    }


def node_out(node: Node) -> dict:
    return {
        "id": node.id,
        "workspace_id": node.workspace_id,
        "group_id": node.group_id,
        "title": node.title,
        "url": node.url,
        "domain": node.domain or "",
        "favicon": node.favicon or "",
        "preview": node.preview or "",
        "category": node.category,
        "tags": parse_tags(node.tags_json),
        "notes": node.notes or "",
        "ai_status": node.ai_status or "none",
        "has_content": bool(node.content_text),
        "kind": node.kind or "webpage",
        "meta": _meta(node),
        "relevance": _json(node.relevance),
        "quotes": _quotes(node),
        "analysis": _analysis(node),
        "x": node.x,
        "y": node.y,
        "created_at": iso(node.created_at),
        "updated_at": iso(node.updated_at),
    }


def _quotes(node: Node) -> list:
    try:
        data = json.loads(node.quotes) if node.quotes else []
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def _json(raw):
    try:
        data = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _meta(node: Node):
    try:
        data = json.loads(node.meta) if node.meta else None
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _analysis(node: Node):
    try:
        data = json.loads(node.analysis) if node.analysis else None
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def edge_out(edge: Edge) -> dict:
    return {
        "id": edge.id,
        "workspace_id": edge.workspace_id,
        "source_id": edge.source_id,
        "target_id": edge.target_id,
        "relation": edge.relation,
        "label": edge.label or "",
        "origin": edge.origin or "user",
        "status": edge.status or "active",
        "reason": edge.reason,
        "score": edge.score,
        "created_at": iso(edge.created_at),
        "updated_at": iso(edge.updated_at),
    }


def group_out(group: Group) -> dict:
    return {
        "id": group.id,
        "workspace_id": group.workspace_id,
        "name": group.name,
        "color": group.color,
        "notes": group.notes or "",
        "x": group.x,
        "y": group.y,
        "width": group.width,
        "height": group.height,
        "origin": group.origin or "user",
        "status": group.status or "active",
        "member_ids": json.loads(group.member_ids or "[]") if group.member_ids else [],
        "background": {
            "enabled": bool(group.bg_enabled),
            "topic": group.bg_topic or "",
            "url": group.bg_image,
            "credit": _json(group.bg_credit),
        },
        "created_at": iso(group.created_at),
        "updated_at": iso(group.updated_at),
    }


def session_out(session: ResearchSession) -> dict:
    return {
        "id": session.id,
        "workspace_id": session.workspace_id,
        "tracking_enabled": session.tracking_enabled,
        "created_at": iso(session.created_at),
        "updated_at": iso(session.updated_at),
    }


def event_out(event: SessionEvent) -> dict:
    try:
        payload = json.loads(event.payload_json or "{}")
    except json.JSONDecodeError:
        payload = {}
    return {
        "id": event.id,
        "session_id": event.session_id,
        "type": event.type,
        "payload": payload,
        "created_at": iso(event.created_at),
    }


def get_workspace(db: Session, workspace_id: str) -> Workspace:
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise HTTPException(404, "Workspace not found")
    return workspace


def ensure_session(db: Session, workspace: Workspace) -> ResearchSession:
    if workspace.session is not None:
        return workspace.session
    existing = db.query(ResearchSession).filter(ResearchSession.workspace_id == workspace.id).one_or_none()
    if existing is not None:
        workspace.session = existing
        return existing
    session = ResearchSession(id=new_id(), workspace_id=workspace.id, tracking_enabled=True)
    db.add(session)
    workspace.session = session
    db.flush()
    return session


def log_event(
    db: Session,
    workspace: Workspace,
    event_type: str,
    payload: dict | None = None,
    *,
    force: bool = False,
) -> None:
    session = ensure_session(db, workspace)
    if not session.tracking_enabled and not force:
        return
    db.add(
        SessionEvent(
            id=new_id(),
            session_id=session.id,
            type=event_type,
            payload_json=json.dumps(payload or {}),
        )
    )


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()
    return slug or "workspace"


def next_position(index: int) -> tuple[float, float]:
    column = index % 4
    row = index // 4
    return 80 + column * 440, 80 + row * 320


def check_category(category: str) -> str:
    if category not in CATEGORIES:
        raise HTTPException(400, "Unknown category")
    return category


def check_relation(relation: str) -> str:
    if relation not in RELATIONS:
        raise HTTPException(400, "Unknown relationship type")
    return relation
