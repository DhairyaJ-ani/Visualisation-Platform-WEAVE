import json

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.agents import graph_organization, orchestrator
from app.ai.agents.page_understanding import analyze_node
from app.ai.agents.tools import ToolContext
from app.ai.errors import AIUnavailable
from app.ai.ingest.pipeline import content_hash, fetch_and_index, index_page
from app.ai.insights.narrate import load_insights
from app.ai.jsonutil import dump_json, load_json
from app.ai.notes.generator import NoContent, generate_group_notes, generate_node_notes, generate_workspace_notes
from app.ai.organize.suggestions import analyze_workspace
from app.ai.providers.registry import embed_configured, get_vector_store, llm_configured, resolve_provider
from app.ai.rag.chat import prepare_chat, stream_answer
from app.ai.ratelimit import limit_ai
from app.ai.report.builder import build_report
from app.ai.schemas import AgentIn, ChatIn, ContentIn, NotePatch, PrivacyIn, WorkspaceNoteIn
from app.database import get_db
from app.models import AiNote, Conversation, Edge, Group, Message, Node, Report, Workspace
from app.services import get_workspace, group_out
from app.settings import ai_enabled, get_settings

router = APIRouter(dependencies=[Depends(limit_ai)])


def require_ai() -> None:
    if not ai_enabled():
        raise HTTPException(404, "AI is off")


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _note_out(row: AiNote) -> dict:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "node_id": row.node_id,
        "group_id": row.group_id,
        "content": row.content,
        "origin": "ai",
        "source_refs": load_json(row.source_refs, []),
    }


def _edge_suggestion(edge: Edge) -> dict:
    return {
        "id": edge.id,
        "workspace_id": edge.workspace_id,
        "source_id": edge.source_id,
        "target_id": edge.target_id,
        "origin": edge.origin,
        "status": edge.status,
        "reason": edge.reason,
        "score": edge.score,
        "label": edge.label,
        "relation": edge.relation,
    }


def _titled(db: Session, row: dict) -> dict:
    a, b = db.get(Node, row["source_id"]), db.get(Node, row["target_id"])
    return {**row, "source_title": a.title if a else row["source_id"], "target_title": b.title if b else row["target_id"]}


@router.get("/ai/health")
async def health(request: Request):
    require_ai()
    settings = get_settings()
    store_ok = True
    try:
        store_ok = await get_vector_store().ping()
    except Exception:
        store_ok = False
    return {
        "enabled": bool(getattr(request.app.state, "ai_enabled", settings.ai_enabled)),
        "llm_ok": llm_configured(settings),
        "llm_mode": resolve_provider(settings),
        "offline": resolve_provider(settings) in {"offline", "fake"},
        "embed_ok": embed_configured(settings),
        "store_ok": store_ok,
    }


@router.post("/nodes/{page_id}/content")
async def post_content(page_id: str, body: ContentIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    require_ai()
    node = db.get(Node, page_id)
    if node is None:
        raise HTTPException(404, "Page not found")
    digest = content_hash(body.text)
    if node.content_hash == digest and node.ai_status == "indexed":
        return {"ai_status": "indexed", "skipped": True}
    node.content_text = body.text
    node.content_hash = digest
    node.ai_status = "pending"
    node.ai_error = None
    if body.title:
        node.title = body.title[:300]
    db.commit()
    background.add_task(index_page, page_id)
    return {"ai_status": "pending", "skipped": False}


@router.post("/ai/workspaces/{workspace_id}/reindex")
async def reindex(workspace_id: str, background: BackgroundTasks, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    nodes = db.query(Node).filter(Node.workspace_id == workspace_id).all()
    queued = 0
    for node in nodes:
        node.ai_status = "pending"
        if node.content_text or node.preview or node.notes or node.title:
            background.add_task(index_page, node.id)
        elif node.url:
            background.add_task(fetch_and_index, node.id)
        else:
            node.ai_status = "failed"
            node.ai_error = "no content"
            continue
        queued += 1
    db.commit()
    return {"queued": queued}


@router.patch("/ai/workspaces/{workspace_id}/privacy")
def update_privacy(workspace_id: str, body: PrivacyIn, db: Session = Depends(get_db)):
    require_ai()
    workspace = get_workspace(db, workspace_id)
    if body.ai_excluded is not None:
        workspace.ai_excluded = body.ai_excluded
    if body.block_domains is not None:
        workspace.ai_block_domains = dump_json(body.block_domains)
    db.commit()
    return {"id": workspace.id, "ai_excluded": workspace.ai_excluded, "block_domains": load_json(workspace.ai_block_domains, [])}


@router.post("/ai/workspaces/{workspace_id}/chat")
async def chat(workspace_id: str, body: ChatIn, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    try:
        prepared = await prepare_chat(
            db,
            workspace_id,
            body.message,
            conversation_id=body.conversation_id,
            node_ids=body.node_ids,
            group_id=body.group_id,
        )
        generator = stream_answer(db, prepared)
        first_event, first_data = await generator.__anext__()
    except AIUnavailable:
        raise

    async def events():
        yield _sse(first_event, first_data)
        async for event, data in generator:
            yield _sse(event, data)

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/ai/workspaces/{workspace_id}/conversations")
def list_conversations(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    rows = db.query(Conversation).filter(Conversation.workspace_id == workspace_id).all()
    return [{"id": row.id, "created_at": row.created_at.isoformat()} for row in rows]


@router.get("/ai/workspaces/{workspace_id}/conversations/{conversation_id}")
def get_conversation(workspace_id: str, conversation_id: str, db: Session = Depends(get_db)):
    require_ai()
    row = db.get(Conversation, conversation_id)
    if row is None or row.workspace_id != workspace_id:
        raise HTTPException(404, "conversation not found")
    messages = db.query(Message).filter(Message.conversation_id == conversation_id).order_by(Message.created_at.asc()).all()
    return {
        "id": row.id,
        "messages": [
            {"id": message.id, "role": message.role, "content": message.content, "citations": load_json(message.citations, [])}
            for message in messages
        ],
    }


@router.post("/ai/workspaces/{workspace_id}/analyze")
async def analyze(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    return await analyze_workspace(db, workspace_id)


@router.get("/ai/workspaces/{workspace_id}/suggestions")
def suggestions(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    edges = db.query(Edge).filter(Edge.workspace_id == workspace_id, Edge.origin == "ai", Edge.status == "suggested").all()
    groups = db.query(Group).filter(Group.workspace_id == workspace_id, Group.origin == "ai", Group.status == "suggested").all()
    out_groups = []
    for group in groups:
        item = group_out(group)
        item["member_titles"] = [n.title for n in (db.get(Node, i) for i in item["member_ids"]) if n]
        out_groups.append(item)
    return {"edges": [_titled(db, _edge_suggestion(edge)) for edge in edges], "groups": out_groups}


def _suggestion(db: Session, suggestion_id: str):
    edge = db.get(Edge, suggestion_id)
    if edge is not None:
        if edge.origin != "ai":
            raise HTTPException(400, "not a suggestion")
        return "edge", edge
    group = db.get(Group, suggestion_id)
    if group is not None:
        if group.origin != "ai":
            raise HTTPException(400, "not a suggestion")
        return "group", group
    raise HTTPException(404, "suggestion not found")


async def _backdrops(workspace_id: str) -> None:
    from app.settings import auto_backgrounds_enabled

    if auto_backgrounds_enabled():
        from app.smart.wallpaper import ensure_backgrounds

        await ensure_backgrounds(workspace_id)


def _accept(db: Session, kind: str, row) -> None:
    row.status = "active"
    if kind == "group":
        for node_id in load_json(row.member_ids, []):
            node = db.get(Node, node_id)
            if node is not None and node.workspace_id == row.workspace_id:
                node.group_id = row.id


@router.post("/ai/suggestions/{suggestion_id}/accept")
def accept_suggestion(suggestion_id: str, background: BackgroundTasks, db: Session = Depends(get_db)):
    require_ai()
    kind, row = _suggestion(db, suggestion_id)
    _accept(db, kind, row)
    db.commit()
    if kind == "group":
        background.add_task(_backdrops, row.workspace_id)
    return {"kind": kind, "id": row.id, "status": row.status}


@router.post("/ai/workspaces/{workspace_id}/suggestions/accept-all")
def accept_all(workspace_id: str, background: BackgroundTasks, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    count = 0
    for edge in db.query(Edge).filter(Edge.workspace_id == workspace_id, Edge.origin == "ai", Edge.status == "suggested").all():
        _accept(db, "edge", edge)
        count += 1
    for group in db.query(Group).filter(Group.workspace_id == workspace_id, Group.origin == "ai", Group.status == "suggested").all():
        _accept(db, "group", group)
        count += 1
    db.commit()
    background.add_task(_backdrops, workspace_id)
    return {"accepted": count}


@router.post("/ai/workspaces/{workspace_id}/suggestions/dismiss-all")
def dismiss_all(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    count = 0
    for model in (Edge, Group):
        for row in db.query(model).filter(model.workspace_id == workspace_id, model.origin == "ai", model.status == "suggested").all():
            row.status = "dismissed"
            count += 1
    db.commit()
    return {"dismissed": count}


@router.post("/ai/suggestions/{suggestion_id}/dismiss")
def dismiss_suggestion(suggestion_id: str, db: Session = Depends(get_db)):
    require_ai()
    kind, row = _suggestion(db, suggestion_id)
    row.status = "dismissed"
    db.commit()
    return {"kind": kind, "id": row.id, "status": row.status}


@router.post("/ai/nodes/{node_id}/notes/generate")
async def generate_notes(node_id: str, db: Session = Depends(get_db)):
    require_ai()
    if db.get(Node, node_id) is None:
        raise HTTPException(404, "Page not found")
    try:
        return _note_out(await generate_node_notes(db, node_id))
    except NoContent as exc:
        raise HTTPException(422, str(exc))


@router.post("/ai/groups/{group_id}/notes/generate")
async def generate_group(group_id: str, db: Session = Depends(get_db)):
    require_ai()
    if db.get(Group, group_id) is None:
        raise HTTPException(404, "Group not found")
    return _note_out(await generate_group_notes(db, group_id))


@router.get("/ai/nodes/{node_id}/notes")
def list_ai_notes(node_id: str, db: Session = Depends(get_db)):
    require_ai()
    rows = db.query(AiNote).filter(AiNote.node_id == node_id).all()
    return [_note_out(row) for row in rows]


@router.get("/ai/workspaces/{workspace_id}/insights")
async def insights(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    return await load_insights(db, workspace_id)


@router.post("/ai/workspaces/{workspace_id}/report")
async def report(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    try:
        generator = build_report(db, workspace_id)
        markdown = await generator.__anext__()
    except AIUnavailable:
        raise

    async def events():
        step = 240
        for start in range(0, len(markdown), step):
            yield _sse("token", {"text": markdown[start : start + step]})
        yield _sse("done", {})

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/ai/workspaces/{workspace_id}/report/latest")
def latest_report(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    row = db.query(Report).filter(Report.workspace_id == workspace_id).order_by(Report.created_at.desc()).first()
    if row is None:
        raise HTTPException(404, "report not found")
    return {"id": row.id, "markdown": row.markdown, "graph_hash": row.graph_hash, "sources": load_json(row.sources, [])}


@router.get("/ai/agents")
def agents_catalog():
    require_ai()
    return orchestrator.tool_catalog()


@router.post("/ai/workspaces/{workspace_id}/agent")
async def run_agent(workspace_id: str, body: AgentIn, db: Session = Depends(get_db)):
    """Research Orchestrator entry point: plans, runs agents over workspace tools, returns a structured result."""
    require_ai()
    get_workspace(db, workspace_id)
    if not body.message.strip():
        raise HTTPException(400, "Ask a question or describe what to do")
    return await orchestrator.run(
        db, workspace_id, body.message.strip(), conversation_id=body.conversation_id, node_ids=body.node_ids
    )


@router.post("/ai/nodes/{node_id}/analyze")
async def analyze_node_route(node_id: str, force: bool = False, db: Session = Depends(get_db)):
    require_ai()
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(404, "Page not found")
    return await analyze_node(db, node, force=force)


@router.post("/ai/nodes/{node_id}/related")
async def related_route(node_id: str, db: Session = Depends(get_db)):
    require_ai()
    node = db.get(Node, node_id)
    if node is None:
        raise HTTPException(404, "Page not found")
    return await graph_organization.related_for_node(ToolContext(db=db, workspace_id=node.workspace_id), node_id)


@router.post("/ai/workspaces/{workspace_id}/notes/generate")
async def generate_workspace_note(workspace_id: str, body: WorkspaceNoteIn | None = None, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    if body and body.group_id:
        group = db.get(Group, body.group_id)
        if group is None or group.workspace_id != workspace_id:
            raise HTTPException(404, "Group not found")
        return _note_out(await generate_group_notes(db, body.group_id))
    return _note_out(await generate_workspace_notes(db, workspace_id, body.node_ids if body else None))


@router.get("/ai/workspaces/{workspace_id}/notes")
def list_workspace_notes(workspace_id: str, db: Session = Depends(get_db)):
    require_ai()
    get_workspace(db, workspace_id)
    rows = db.query(AiNote).filter(AiNote.workspace_id == workspace_id, AiNote.node_id.is_(None)).all()
    return [_note_out(row) for row in rows]


@router.patch("/ai/notes/{note_id}")
def edit_note(note_id: str, body: NotePatch, db: Session = Depends(get_db)):
    require_ai()
    row = db.get(AiNote, note_id)
    if row is None:
        raise HTTPException(404, "Note not found")
    row.content = body.content[:20000]
    db.commit()
    return _note_out(row)


@router.post("/ai/notes/{note_id}/accept")
def accept_note(note_id: str, db: Session = Depends(get_db)):
    """Copy the (possibly edited) AI note into the user's own notes, then drop the AI copy."""
    require_ai()
    row = db.get(AiNote, note_id)
    if row is None:
        raise HTTPException(404, "Note not found")
    block = f"## AI note\n{row.content.strip()}"
    if row.node_id:
        target = db.get(Node, row.node_id)
        target.notes = ((target.notes + "\n\n") if target.notes else "") + block
        target.notes = target.notes[:8000]
        saved = {"node_id": target.id, "notes": target.notes}
    elif row.group_id:
        target = db.get(Group, row.group_id)
        target.notes = ((target.notes + "\n\n") if target.notes else "") + block
        saved = {"group_id": target.id, "notes": target.notes}
    else:
        target = db.get(Workspace, row.workspace_id)
        target.notes = ((target.notes + "\n\n") if target.notes else "") + block
        saved = {"workspace_id": target.id, "notes": target.notes}
    db.delete(row)
    db.commit()
    return saved


@router.delete("/ai/notes/{note_id}", status_code=204)
def discard_note(note_id: str, db: Session = Depends(get_db)):
    require_ai()
    row = db.get(AiNote, note_id)
    if row is not None:
        db.delete(row)
        db.commit()


@router.post("/ai/workspaces/{workspace_id}/report/data")
async def report_data(workspace_id: str, body: AgentIn, db: Session = Depends(get_db)):
    """Figures for a comparison chart (e.g. profit of two companies), each with its source and quote."""
    require_ai()
    get_workspace(db, workspace_id)
    from app.ai.report.metrics import gather

    return await gather(db, workspace_id, body.message)
