import json
from datetime import datetime, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.ai.errors import AIUnavailable
from app.database import get_db, init_db
from app.hooks import emit_node_deleted, emit_node_updated
from app.settings import ai_enabled, reset_settings
from app.exporters import markdown_export
from app.models import Edge, Group, Node, ResearchSession, SessionEvent, Workspace, utcnow
from app.sample import create_sample
from app.services import (
    CATEGORIES,
    RELATIONS,
    check_category,
    check_relation,
    clean_tags,
    domain_of,
    edge_out,
    ensure_session,
    event_out,
    get_workspace,
    group_out,
    iso,
    log_event,
    new_id,
    next_position,
    node_out,
    normalize_url,
    parse_tags,
    session_out,
    slugify,
    touch,
    workspace_out,
)

app = FastAPI(title="Poyon Research", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.on_event("startup")
def _startup() -> None:
    init_db()
    reset_settings()
    app.state.ai_enabled = ai_enabled()
    if app.state.ai_enabled and not getattr(app.state, "ai_mounted", False):
        from app.ai.hooks import register_hooks
        from app.ai.routers import router as ai_router

        register_hooks()
        app.include_router(ai_router)
        app.state.ai_mounted = True


@app.exception_handler(AIUnavailable)
async def ai_unavailable(_request, _exc):
    return JSONResponse(status_code=503, content={"error": "ai_unavailable"})


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    color: str = "#d6ff4a"


class WorkspacePatch(BaseModel):
    name: str | None = None
    description: str | None = None
    notes: str | None = None
    color: str | None = None


class NodeIn(BaseModel):
    title: str = ""
    url: str
    favicon: str = ""
    preview: str = ""
    category: str = "reference"
    tags: list[str] = []
    notes: str = ""
    x: float | None = None
    y: float | None = None
    group_id: str | None = None


class BulkIn(BaseModel):
    pages: list[NodeIn]


class NodePatch(BaseModel):
    title: str | None = None
    url: str | None = None
    favicon: str | None = None
    preview: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    notes: str | None = None
    x: float | None = None
    y: float | None = None
    group_id: str | None = None
    clear_group: bool = False


class EdgeIn(BaseModel):
    source_id: str
    target_id: str
    relation: str = "related"
    label: str = ""


class EdgePatch(BaseModel):
    source_id: str | None = None
    target_id: str | None = None
    relation: str | None = None
    label: str | None = None


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    color: str = "#243028"
    notes: str = ""
    x: float = 40
    y: float = 40
    width: float = 480
    height: float = 320
    node_ids: list[str] = []


class GroupPatch(BaseModel):
    name: str | None = None
    color: str | None = None
    notes: str | None = None
    x: float | None = None
    y: float | None = None
    width: float | None = None
    height: float | None = None


class LayoutNode(BaseModel):
    id: str
    x: float
    y: float
    group_id: str | None = None
    update_group: bool = True


class LayoutGroup(BaseModel):
    id: str
    x: float
    y: float
    width: float
    height: float


class LayoutIn(BaseModel):
    nodes: list[LayoutNode] = []
    groups: list[LayoutGroup] = []


class SessionPatch(BaseModel):
    tracking_enabled: bool


def _detail(workspace: Workspace, db: Session) -> dict:
    session = ensure_session(db, workspace)
    events = (
        db.query(SessionEvent)
        .filter(SessionEvent.session_id == session.id)
        .order_by(SessionEvent.created_at.desc())
        .limit(40)
        .all()
    )
    return {
        "workspace": workspace_out(db, workspace),
        "nodes": [node_out(node) for node in workspace.nodes],
        "edges": [edge_out(edge) for edge in workspace.edges],
        "groups": [group_out(group) for group in workspace.groups],
        "session": session_out(session),
        "events": [event_out(event) for event in events],
    }


def _node_for(db: Session, workspace_id: str, node_id: str) -> Node:
    node = db.get(Node, node_id)
    if node is None or node.workspace_id != workspace_id:
        raise HTTPException(404, "Page not found")
    return node


def _apply_node_fields(node: Node, data: NodeIn, x: float, y: float) -> None:
    url = normalize_url(data.url)
    title = data.title.strip() or domain_of(url) or url
    node.title = title[:300]
    node.url = url
    node.domain = domain_of(url)
    node.favicon = (data.favicon or "")[:1000]
    node.preview = (data.preview or "")[:500]
    node.category = check_category(data.category)
    node.tags_json = json.dumps(clean_tags(data.tags))
    node.notes = (data.notes or "")[:8000]
    node.x = x
    node.y = y
    node.group_id = data.group_id
    node.updated_at = utcnow()


@app.get("/health")
def health():
    return {"ok": True, "ai": ai_enabled(), "storage": "sqlite", "version": "2.0.0"}


@app.get("/meta")
def meta():
    return {"categories": sorted(CATEGORIES), "relations": sorted(RELATIONS)}


@app.get("/workspaces")
def list_workspaces(db: Session = Depends(get_db)):
    rows = db.query(Workspace).order_by(Workspace.updated_at.desc()).all()
    return [workspace_out(db, row) for row in rows]


@app.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceIn, db: Session = Depends(get_db)):
    workspace = Workspace(
        id=new_id(),
        name=body.name.strip(),
        description=body.description.strip()[:2000],
        notes="",
        color=body.color[:16] or "#d6ff4a",
    )
    db.add(workspace)
    db.flush()
    ensure_session(db, workspace)
    db.commit()
    db.refresh(workspace)
    return workspace_out(db, workspace)


@app.post("/sample-workspace", status_code=201)
def sample_workspace(db: Session = Depends(get_db)):
    workspace = create_sample(db)
    return workspace_out(db, workspace)


@app.get("/workspaces/{workspace_id}")
def read_workspace(workspace_id: str, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    db.commit()
    return _detail(workspace, db)


@app.patch("/workspaces/{workspace_id}")
def patch_workspace(workspace_id: str, body: WorkspacePatch, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(400, "Name is required")
        workspace.name = name[:160]
    if body.description is not None:
        workspace.description = body.description.strip()[:2000]
    if body.notes is not None:
        workspace.notes = body.notes[:8000]
    if body.color is not None:
        workspace.color = body.color[:16]
    touch(workspace)
    db.commit()
    db.refresh(workspace)
    return workspace_out(db, workspace)


@app.delete("/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: str, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    db.delete(workspace)
    db.commit()


@app.post("/workspaces/{workspace_id}/nodes", status_code=201)
def add_node(workspace_id: str, body: NodeIn, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    count = db.query(Node).filter(Node.workspace_id == workspace_id).count()
    fallback_x, fallback_y = next_position(count)
    node = Node(id=new_id(), workspace_id=workspace_id, title="", url="")
    _apply_node_fields(node, body, body.x if body.x is not None else fallback_x, body.y if body.y is not None else fallback_y)
    if body.group_id:
        group = db.get(Group, body.group_id)
        if group is None or group.workspace_id != workspace_id:
            raise HTTPException(400, "Group not found")
    db.add(node)
    log_event(db, workspace, "page_added", {"title": node.title, "url": node.url, "node_id": node.id})
    touch(workspace)
    db.commit()
    db.refresh(node)
    return node_out(node)


@app.post("/workspaces/{workspace_id}/nodes/bulk", status_code=201)
def add_nodes(workspace_id: str, body: BulkIn, db: Session = Depends(get_db)):
    if not body.pages:
        raise HTTPException(400, "Choose at least one page")
    workspace = get_workspace(db, workspace_id)
    count = db.query(Node).filter(Node.workspace_id == workspace_id).count()
    created = []
    for offset, page in enumerate(body.pages):
        x, y = next_position(count + offset)
        node = Node(id=new_id(), workspace_id=workspace_id, title="", url="")
        _apply_node_fields(
            node,
            page,
            page.x if page.x is not None else x,
            page.y if page.y is not None else y,
        )
        db.add(node)
        log_event(db, workspace, "page_added", {"title": node.title, "url": node.url, "node_id": node.id})
        created.append(node)
    touch(workspace)
    db.commit()
    for node in created:
        db.refresh(node)
    return [node_out(node) for node in created]


@app.patch("/nodes/{node_id}")
def patch_node(node_id: str, body: NodePatch, background: BackgroundTasks, db: Session = Depends(get_db)):
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(404, "Page not found")
    workspace = get_workspace(db, node.workspace_id)
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(400, "Title is required")
        node.title = title[:300]
    if body.url is not None:
        node.url = normalize_url(body.url)
        node.domain = domain_of(node.url)
    if body.favicon is not None:
        node.favicon = body.favicon[:1000]
    if body.preview is not None:
        node.preview = body.preview[:500]
    if body.category is not None:
        node.category = check_category(body.category)
    if body.tags is not None:
        node.tags_json = json.dumps(clean_tags(body.tags))
    if body.notes is not None:
        node.notes = body.notes[:8000]
    if body.x is not None:
        node.x = body.x
    if body.y is not None:
        node.y = body.y
    if body.clear_group:
        node.group_id = None
    elif body.group_id is not None:
        group = db.get(Group, body.group_id)
        if group is None or group.workspace_id != node.workspace_id:
            raise HTTPException(400, "Group not found")
        node.group_id = body.group_id
    node.updated_at = utcnow()
    touch(workspace)
    db.commit()
    db.refresh(node)
    if ai_enabled():
        background.add_task(emit_node_updated, node.id)
    return node_out(node)


@app.post("/nodes/{node_id}/duplicate", status_code=201)
def duplicate_node(node_id: str, db: Session = Depends(get_db)):
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(404, "Page not found")
    workspace = get_workspace(db, node.workspace_id)
    copy = Node(
        id=new_id(),
        workspace_id=node.workspace_id,
        group_id=node.group_id,
        title=node.title,
        url=node.url,
        domain=node.domain,
        favicon=node.favicon,
        preview=node.preview,
        category=node.category,
        tags_json=node.tags_json,
        notes=node.notes,
        x=node.x + 36,
        y=node.y + 36,
    )
    db.add(copy)
    log_event(db, workspace, "page_added", {"title": copy.title, "url": copy.url, "node_id": copy.id})
    touch(workspace)
    db.commit()
    db.refresh(copy)
    return node_out(copy)


@app.delete("/nodes/{node_id}", status_code=204)
def delete_node(node_id: str, background: BackgroundTasks, db: Session = Depends(get_db)):
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(404, "Page not found")
    workspace = get_workspace(db, node.workspace_id)
    log_event(db, workspace, "page_removed", {"title": node.title, "url": node.url, "node_id": node.id})
    db.query(Edge).filter(or_(Edge.source_id == node.id, Edge.target_id == node.id)).delete(
        synchronize_session=False
    )
    removed_id = node.id
    db.delete(node)
    touch(workspace)
    db.commit()
    if ai_enabled():
        background.add_task(emit_node_deleted, removed_id)


@app.post("/workspaces/{workspace_id}/edges", status_code=201)
def add_edge(workspace_id: str, body: EdgeIn, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    if body.source_id == body.target_id:
        raise HTTPException(400, "A page cannot connect to itself")
    _node_for(db, workspace_id, body.source_id)
    _node_for(db, workspace_id, body.target_id)
    relation = check_relation(body.relation)
    existing = (
        db.query(Edge)
        .filter(
            Edge.workspace_id == workspace_id,
            Edge.source_id == body.source_id,
            Edge.target_id == body.target_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(409, "Those pages are already connected")
    edge = Edge(
        id=new_id(),
        workspace_id=workspace_id,
        source_id=body.source_id,
        target_id=body.target_id,
        relation=relation,
        label=(body.label or "")[:160],
    )
    db.add(edge)
    touch(workspace)
    db.commit()
    db.refresh(edge)
    return edge_out(edge)


@app.patch("/edges/{edge_id}")
def patch_edge(edge_id: str, body: EdgePatch, db: Session = Depends(get_db)):
    edge = db.get(Edge, edge_id)
    if edge is None:
        raise HTTPException(404, "Connection not found")
    workspace = get_workspace(db, edge.workspace_id)
    source = body.source_id or edge.source_id
    target = body.target_id or edge.target_id
    if source == target:
        raise HTTPException(400, "A page cannot connect to itself")
    _node_for(db, edge.workspace_id, source)
    _node_for(db, edge.workspace_id, target)
    if body.relation is not None:
        edge.relation = check_relation(body.relation)
    if body.label is not None:
        edge.label = body.label[:160]
    edge.source_id = source
    edge.target_id = target
    edge.updated_at = utcnow()
    touch(workspace)
    db.commit()
    db.refresh(edge)
    return edge_out(edge)


@app.delete("/edges/{edge_id}", status_code=204)
def delete_edge(edge_id: str, db: Session = Depends(get_db)):
    edge = db.get(Edge, edge_id)
    if edge is None:
        raise HTTPException(404, "Connection not found")
    workspace = get_workspace(db, edge.workspace_id)
    db.delete(edge)
    touch(workspace)
    db.commit()


@app.post("/workspaces/{workspace_id}/groups", status_code=201)
def add_group(workspace_id: str, body: GroupIn, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    group = Group(
        id=new_id(),
        workspace_id=workspace_id,
        name=body.name.strip(),
        color=body.color[:16] or "#243028",
        notes=body.notes[:8000],
        x=body.x,
        y=body.y,
        width=max(280, body.width),
        height=max(180, body.height),
    )
    db.add(group)
    db.flush()
    for node_id in body.node_ids:
        node = _node_for(db, workspace_id, node_id)
        node.group_id = group.id
        node.updated_at = utcnow()
    touch(workspace)
    db.commit()
    db.refresh(group)
    return group_out(group)


@app.patch("/groups/{group_id}")
def patch_group(group_id: str, body: GroupPatch, db: Session = Depends(get_db)):
    group = db.get(Group, group_id)
    if group is None:
        raise HTTPException(404, "Group not found")
    workspace = get_workspace(db, group.workspace_id)
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(400, "Name is required")
        group.name = name[:160]
    if body.color is not None:
        group.color = body.color[:16]
    if body.notes is not None:
        group.notes = body.notes[:8000]
    if body.x is not None:
        group.x = body.x
    if body.y is not None:
        group.y = body.y
    if body.width is not None:
        group.width = max(280, body.width)
    if body.height is not None:
        group.height = max(180, body.height)
    group.updated_at = utcnow()
    touch(workspace)
    db.commit()
    db.refresh(group)
    return group_out(group)


@app.delete("/groups/{group_id}", status_code=204)
def delete_group(group_id: str, db: Session = Depends(get_db)):
    group = db.get(Group, group_id)
    if group is None:
        raise HTTPException(404, "Group not found")
    workspace = get_workspace(db, group.workspace_id)
    for node in group.nodes:
        node.group_id = None
    db.delete(group)
    touch(workspace)
    db.commit()


@app.post("/workspaces/{workspace_id}/layout")
def save_layout(workspace_id: str, body: LayoutIn, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    for item in body.groups:
        group = db.get(Group, item.id)
        if group is None or group.workspace_id != workspace_id:
            continue
        group.x = item.x
        group.y = item.y
        group.width = max(280, item.width)
        group.height = max(180, item.height)
        group.updated_at = utcnow()
    for item in body.nodes:
        node = db.get(Node, item.id)
        if node is None or node.workspace_id != workspace_id:
            continue
        node.x = item.x
        node.y = item.y
        if item.update_group:
            if item.group_id:
                group = db.get(Group, item.group_id)
                if group is None or group.workspace_id != workspace_id:
                    continue
            node.group_id = item.group_id
        node.updated_at = utcnow()
    touch(workspace)
    db.commit()
    return {"ok": True}


@app.patch("/workspaces/{workspace_id}/session")
def patch_session(workspace_id: str, body: SessionPatch, db: Session = Depends(get_db)):
    workspace = get_workspace(db, workspace_id)
    session = ensure_session(db, workspace)
    session.tracking_enabled = body.tracking_enabled
    session.updated_at = utcnow()
    log_event(
        db,
        workspace,
        "tracking_resumed" if body.tracking_enabled else "tracking_paused",
        {"tracking_enabled": body.tracking_enabled},
        force=True,
    )
    touch(workspace)
    db.commit()
    db.refresh(session)
    return session_out(session)


def _like(term: str):
    return f"%{term.lower()}%"


@app.get("/search")
def search_all(q: str = "", db: Session = Depends(get_db)):
    term = q.strip()
    if len(term) < 1:
        return []
    like = _like(term)
    hits = []
    workspaces = (
        db.query(Workspace)
        .filter(or_(func.lower(Workspace.name).like(like), func.lower(Workspace.notes).like(like)))
        .limit(12)
        .all()
    )
    for workspace in workspaces:
        hits.append(
            {
                "kind": "workspace",
                "id": workspace.id,
                "workspace_id": workspace.id,
                "title": workspace.name,
                "subtitle": "Workspace",
            }
        )
    nodes = (
        db.query(Node)
        .filter(
            or_(
                func.lower(Node.title).like(like),
                func.lower(Node.url).like(like),
                func.lower(Node.domain).like(like),
                func.lower(Node.notes).like(like),
                func.lower(Node.preview).like(like),
                func.lower(Node.tags_json).like(like),
                func.lower(Node.category).like(like),
            )
        )
        .limit(30)
        .all()
    )
    for node in nodes:
        hits.append(
            {
                "kind": "node",
                "id": node.id,
                "workspace_id": node.workspace_id,
                "title": node.title,
                "subtitle": node.domain or node.url,
            }
        )
    groups = (
        db.query(Group)
        .filter(or_(func.lower(Group.name).like(like), func.lower(Group.notes).like(like)))
        .limit(12)
        .all()
    )
    for group in groups:
        hits.append(
            {
                "kind": "group",
                "id": group.id,
                "workspace_id": group.workspace_id,
                "title": group.name,
                "subtitle": "Group",
            }
        )
    return hits


@app.post("/import", status_code=201)
def import_workspace(body: dict, db: Session = Depends(get_db)):
    raw_workspace = body.get("workspace") if isinstance(body.get("workspace"), dict) else {}
    name = str(raw_workspace.get("name") or "Imported workspace").strip()[:160] or "Imported workspace"
    workspace = Workspace(
        id=new_id(),
        name=name,
        description=str(raw_workspace.get("description") or "")[:2000],
        notes=str(raw_workspace.get("notes") or "")[:8000],
        color=str(raw_workspace.get("color") or "#d6ff4a")[:16] or "#d6ff4a",
    )
    db.add(workspace)
    db.flush()
    ensure_session(db, workspace)

    group_ids: dict[str, str] = {}
    for raw in body.get("groups") or []:
        if not isinstance(raw, dict):
            continue
        group = Group(
            id=new_id(),
            workspace_id=workspace.id,
            name=str(raw.get("name") or "Group").strip()[:160] or "Group",
            color=str(raw.get("color") or "#243028")[:16],
            notes=str(raw.get("notes") or "")[:8000],
            x=float(raw.get("x") or 0),
            y=float(raw.get("y") or 0),
            width=max(280, float(raw.get("width") or 480)),
            height=max(180, float(raw.get("height") or 320)),
        )
        group_ids[str(raw.get("id"))] = group.id
        db.add(group)
    db.flush()

    node_ids: dict[str, str] = {}
    for raw in body.get("nodes") or []:
        if not isinstance(raw, dict) or not raw.get("url"):
            continue
        try:
            url = normalize_url(str(raw.get("url")))
        except HTTPException:
            continue
        category = str(raw.get("category") or "reference")
        if category not in CATEGORIES:
            category = "reference"
        old_group = str(raw.get("group_id") or "")
        node = Node(
            id=new_id(),
            workspace_id=workspace.id,
            group_id=group_ids.get(old_group),
            title=str(raw.get("title") or domain_of(url) or url)[:300],
            url=url,
            domain=domain_of(url),
            favicon=str(raw.get("favicon") or "")[:1000],
            preview=str(raw.get("preview") or "")[:500],
            category=category,
            tags_json=json.dumps(clean_tags([str(tag) for tag in raw.get("tags") or []] if isinstance(raw.get("tags"), list) else [])),
            notes=str(raw.get("notes") or "")[:8000],
            x=float(raw.get("x") or 80),
            y=float(raw.get("y") or 80),
        )
        node_ids[str(raw.get("id"))] = node.id
        db.add(node)
    db.flush()

    seen_pairs: set[tuple[str, str]] = set()
    for raw in body.get("edges") or []:
        if not isinstance(raw, dict):
            continue
        source = node_ids.get(str(raw.get("source_id")))
        target = node_ids.get(str(raw.get("target_id")))
        if not source or not target or source == target:
            continue
        pair = (source, target)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        relation = str(raw.get("relation") or "related")
        if relation not in RELATIONS:
            relation = "related"
        db.add(
            Edge(
                id=new_id(),
                workspace_id=workspace.id,
                source_id=source,
                target_id=target,
                relation=relation,
                label=str(raw.get("label") or "")[:160],
            )
        )
    touch(workspace)
    db.commit()
    db.refresh(workspace)
    return workspace_out(db, workspace)


@app.get("/workspaces/{workspace_id}/export/{fmt}")
def export_workspace(workspace_id: str, fmt: str, db: Session = Depends(get_db)):
    if fmt not in {"json", "md"}:
        raise HTTPException(400, "Export format must be json or md")
    workspace = get_workspace(db, workspace_id)
    session = ensure_session(db, workspace)
    events = (
        db.query(SessionEvent)
        .filter(SessionEvent.session_id == session.id)
        .order_by(SessionEvent.created_at.asc())
        .all()
    )
    log_event(db, workspace, "exported", {"format": fmt})
    touch(workspace)
    db.commit()
    filename = slugify(workspace.name)
    if fmt == "json":
        document = {
            "version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "workspace": workspace_out(db, workspace),
            "nodes": [node_out(node) for node in workspace.nodes],
            "edges": [edge_out(edge) for edge in workspace.edges],
            "groups": [group_out(group) for group in workspace.groups],
            "session": session_out(session),
            "events": [event_out(event) for event in events],
        }
        body = json.dumps(document, indent=2)
        media = "application/json"
        filename = f"{filename}.json"
    else:
        body = markdown_export(
            workspace,
            list(workspace.nodes),
            list(workspace.edges),
            list(workspace.groups),
            events,
            session.tracking_enabled,
        )
        media = "text/markdown; charset=utf-8"
        filename = f"{filename}.md"
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
