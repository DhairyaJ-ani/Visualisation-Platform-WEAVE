"""Dedicated FastAPI router for the AI Agent Orchestration System and Research Memory."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.ai.orchestration.engine import (
    approve_task,
    cancel_task,
    create_task,
    get_task_or_404,
    list_agents_with_performance,
    pause_task,
    redirect_task,
    reject_task,
    resume_task,
    task_out,
)
from app.ai.orchestration.memory import memory_out, save_memory, search_memory
from app.ai.orchestration.migrate import ensure_agent_tables
from app.ai.orchestration.schemas import (
    MemoryCreate,
    TaskApprove,
    TaskCreate,
    TaskRedirect,
    TaskReject,
    TaskResume,
)
from app.ai.orchestration.tracking import list_activity
from app.database import get_db


def _ensure_tables(db: Session = Depends(get_db)) -> Session:
    ensure_agent_tables(db)
    return db


router = APIRouter(tags=["agent-orchestration"])


@router.get("/agents")
def list_agents_route(db: Session = Depends(_ensure_tables)):
    return {"agents": list_agents_with_performance(db)}


@router.get("/agents/tasks")
def list_tasks_route(
    workspace_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(_ensure_tables),
):
    from app.ai.orchestration.models import AgentTask

    q = db.query(AgentTask)
    if workspace_id:
        q = q.filter(AgentTask.workspace_id == workspace_id)
    rows = q.order_by(AgentTask.created_at.desc()).limit(limit).all()
    return [task_out(r) for r in rows]


@router.post("/agents/tasks", status_code=201)
async def create_task_route(body: TaskCreate, db: Session = Depends(_ensure_tables)):
    return await create_task(db, body)


@router.get("/agents/activity")
def list_activity_route(
    workspace_id: str | None = None,
    task_id: str | None = None,
    agent_name: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(_ensure_tables),
):
    return list_activity(db, workspace_id=workspace_id, task_id=task_id, agent_name=agent_name, limit=limit)


@router.get("/agents/tasks/{task_id}")
def get_task_route(task_id: str, db: Session = Depends(_ensure_tables)):
    return task_out(get_task_or_404(db, task_id))


@router.post("/agents/tasks/{task_id}/pause")
def pause_task_route(task_id: str, db: Session = Depends(_ensure_tables)):
    return pause_task(db, task_id)


@router.post("/agents/tasks/{task_id}/resume")
async def resume_task_route(
    task_id: str,
    body: TaskResume | None = None,
    db: Session = Depends(_ensure_tables),
):
    return await resume_task(db, task_id, instructions=body.instructions if body else None)


@router.post("/agents/tasks/{task_id}/cancel")
async def cancel_task_route(task_id: str, db: Session = Depends(_ensure_tables)):
    return await cancel_task(db, task_id)


@router.post("/agents/tasks/{task_id}/approve")
async def approve_task_route(
    task_id: str,
    body: TaskApprove | None = None,
    db: Session = Depends(_ensure_tables),
):
    return await approve_task(db, task_id, body or TaskApprove())


@router.post("/agents/tasks/{task_id}/reject")
async def reject_task_route(
    task_id: str,
    body: TaskReject | None = None,
    db: Session = Depends(_ensure_tables),
):
    return await reject_task(db, task_id, body or TaskReject())


@router.post("/agents/tasks/{task_id}/redirect")
async def redirect_task_route(
    task_id: str,
    body: TaskRedirect,
    db: Session = Depends(_ensure_tables),
):
    return await redirect_task(db, task_id, body)


@router.get("/research-memory")
def search_research_memory_route(
    q: str = "",
    workspace_id: str | None = None,
    memory_type: str | None = None,
    verification_status: str | None = None,
    limit: int = Query(20, ge=1, le=200),
    db: Session = Depends(_ensure_tables),
):
    items = search_memory(
        db,
        query=q,
        workspace_id=workspace_id,
        memory_type=memory_type,
        verification_status=verification_status,
        limit=limit,
    )
    return items


@router.post("/research-memory", status_code=201)
def create_research_memory_route(body: MemoryCreate, db: Session = Depends(_ensure_tables)):
    row = save_memory(
        db,
        workspace_id=body.workspace_id,
        task_id=body.task_id,
        experiment_id=body.experiment_id,
        memory_type=body.memory_type,
        title=body.title,
        content=body.content,
        tags=body.tags,
        metadata=body.metadata,
        verification_status=body.verification_status,
        source_agent=body.source_agent,
    )
    return memory_out(row)
