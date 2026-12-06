"""Agent activity logging and performance tracking."""

from typing import Any

from sqlalchemy.orm import Session

from app.ai.jsonutil import dump_json, load_json
from app.ai.orchestration.models import AgentActivity, AgentPerformance
from app.models import utcnow


def activity_out(row: AgentActivity) -> dict[str, Any]:
    return {
        "id": row.id,
        "task_id": row.task_id,
        "workspace_id": row.workspace_id,
        "agent": row.agent_name,
        "agent_name": row.agent_name,
        "event_type": row.event_type,
        "status": row.status,
        "message": row.message,
        "metadata": load_json(row.metadata_json, {}),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def log_activity(
    db: Session,
    workspace_id: str,
    event_type: str,
    message: str,
    *,
    task_id: str | None = None,
    agent_name: str = "orchestrator",
    status: str = "info",
    metadata: dict[str, Any] | None = None,
) -> AgentActivity:
    row = AgentActivity(
        task_id=task_id,
        workspace_id=workspace_id,
        agent_name=agent_name,
        event_type=event_type,
        status=status,
        message=message,
        metadata_json=dump_json(metadata or {}),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_activity(
    db: Session,
    *,
    workspace_id: str | None = None,
    task_id: str | None = None,
    agent_name: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    q = db.query(AgentActivity)
    if workspace_id:
        q = q.filter(AgentActivity.workspace_id == workspace_id)
    if task_id:
        q = q.filter(AgentActivity.task_id == task_id)
    if agent_name:
        q = q.filter(AgentActivity.agent_name == agent_name)
    rows = q.order_by(AgentActivity.created_at.desc()).limit(max(1, min(limit, 500))).all()
    return [activity_out(r) for r in rows]


def record_agent_performance(
    db: Session,
    agent_name: str,
    *,
    completed: bool = False,
    failed: bool = False,
    success: bool = False,
    approved: bool = False,
    rejected: bool = False,
    duration_ms: int | None = None,
) -> AgentPerformance:
    row = db.get(AgentPerformance, agent_name)
    if row is None:
        row = AgentPerformance(agent_name=agent_name)
        db.add(row)
        db.flush()

    if completed:
        row.tasks_completed += 1
    if failed:
        row.tasks_failed += 1
    if success:
        row.successful_outcomes += 1
    if approved:
        row.approvals_count += 1
    if rejected:
        row.rejections_count += 1
    if duration_ms is not None and duration_ms >= 0:
        row.total_execution_ms += int(duration_ms)
        total_runs = row.tasks_completed + row.tasks_failed
        row.avg_execution_ms = round(row.total_execution_ms / total_runs, 2) if total_runs > 0 else 0.0
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    return row


def performance_out(row: AgentPerformance) -> dict[str, Any]:
    return {
        "agent_name": row.agent_name,
        "tasks_completed": row.tasks_completed,
        "tasks_failed": row.tasks_failed,
        "successful_outcomes": row.successful_outcomes,
        "approvals_count": row.approvals_count,
        "rejections_count": row.rejections_count,
        "total_execution_ms": row.total_execution_ms,
        "avg_execution_ms": row.avg_execution_ms,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def get_performance_map(db: Session) -> dict[str, dict[str, Any]]:
    rows = db.query(AgentPerformance).all()
    return {r.agent_name: performance_out(r) for r in rows}
