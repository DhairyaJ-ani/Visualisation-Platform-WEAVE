"""Stateful Research Orchestrator managing specialist agents, human approvals,
Experiment Engine integration, activity logging, and Research Memory.
"""

import re
import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.ai.agents import (
    dataset_analysis,
    experiment_planning,
    graph_organization,
    report_agent,
    research_assistant,
    results_analysis,
)
from app.ai.agents.orchestrator import AGENTS as CORE_AGENTS
from app.ai.agents.orchestrator import make_plan as core_make_plan
from app.ai.agents.tools import ToolContext, call_tool, ensure_indexed
from app.ai.errors import AIUnavailable
from app.ai.jsonutil import dump_json, load_json
from app.ai.orchestration.experiment_bridge import get_experiment_gateway
from app.ai.orchestration.memory import save_memory, search_memory
from app.ai.orchestration.models import AgentTask, AgentTaskStep
from app.ai.orchestration.schemas import TaskApprove, TaskCreate, TaskRedirect, TaskReject
from app.ai.orchestration.tracking import get_performance_map, log_activity, record_agent_performance
from app.models import Node, utcnow
from app.services import get_workspace

AGENT_REGISTRY: dict[str, str] = {
    **CORE_AGENTS,
    "dataset_analysis": "Inspects workspace sources and research memory to identify datasets, formats, and constraints.",
    "experiment_planning": "Designs a reproducible experiment plan from papers, datasets, and past memory for researcher approval.",
    "results_analysis": "Interprets Experiment Engine outputs, separates verified metrics from AI commentary, and updates memory.",
}

_EXP_RE = re.compile(r"\b(experiment|reproduc|run code|benchmark|train|evaluat|test hypothesis|script|ablation)\b", re.I)
_DATA_RE = re.compile(r"\b(dataset|csv|parquet|data analysis|corpus|samples?)\b", re.I)
_REPORT_RE = re.compile(r"\b(report|write.?up|final document|briefing)\b", re.I)


def step_out(step: AgentTaskStep) -> dict[str, Any]:
    return {
        "id": step.id,
        "task_id": step.task_id,
        "step_index": step.step_index,
        "agent_name": step.agent_name,
        "reason": step.reason,
        "status": step.status,
        "requires_approval": bool(step.requires_approval),
        "summary": step.summary,
        "output": load_json(step.output_json, None) if step.output_json else None,
        "error_message": step.error_message,
        "duration_ms": step.duration_ms,
        "started_at": step.started_at.isoformat() if step.started_at else None,
        "finished_at": step.finished_at.isoformat() if step.finished_at else None,
    }


def task_out(task: AgentTask) -> dict[str, Any]:
    assigned = load_json(task.assigned_agents_json, [])
    steps = list(task.steps or [])
    if task.status == "completed":
        progress = 1.0
    elif steps:
        done = sum(1 for s in steps if s.status in {"completed", "skipped"})
        progress = round(done / len(steps), 2)
    else:
        progress = 0.0
    pending = load_json(task.pending_approval_json, None) if task.pending_approval_json else None
    result = load_json(task.result_json, None) if task.result_json else None
    proposed_action = None
    if pending:
        proposed_action = pending.get("summary") or pending.get("action")
    elif result and result.get("answer"):
        proposed_action = result["answer"][:280]
    return {
        "id": task.id,
        "workspace_id": task.workspace_id,
        "title": task.request[:120],
        "request": task.request,
        "goal": task.request,
        "instructions": task.instructions,
        "status": task.status,
        "progress": progress,
        "requires_approval": task.status == "awaiting_approval",
        "proposed_action": proposed_action,
        "current_step_index": task.current_step_index,
        "assigned_agent": assigned[0] if assigned else "orchestrator",
        "assigned_agents": assigned,
        "plan": load_json(task.plan_json, {}),
        "pending_approval": pending,
        "result": result,
        "error_message": task.error_message,
        "experiment_id": task.experiment_id,
        "steps": [step_out(s) for s in steps],
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }


def get_task_or_404(db: Session, task_id: str) -> AgentTask:
    task = db.get(AgentTask, task_id)
    if task is None:
        raise HTTPException(404, "Agent task not found")
    return task


async def _plan_task_steps(request: str, instructions: str = "") -> tuple[str, list[dict[str, Any]]]:
    combined = f"{request}\n{instructions}".strip()
    if _EXP_RE.search(combined):
        steps: list[dict[str, Any]] = [
            {"agent": "page_understanding", "reason": "Extract key methods and requirements from workspace papers."},
            {"agent": "dataset_analysis", "reason": "Identify available datasets and format constraints."},
            {"agent": "experiment_planning", "reason": "Propose a reproducible experiment plan for human approval.", "requires_approval": True},
        ]
        if _REPORT_RE.search(combined):
            steps.append({"agent": "report", "reason": "Compile final research briefing."})
        return "langgraph_orchestrator", steps

    if _REPORT_RE.search(combined):
        return "langgraph_orchestrator", [
            {"agent": "page_understanding", "reason": "Analyze workspace sources before synthesizing the report."},
            {"agent": "research_assistant", "reason": "Gather grounded RAG findings and citations across sources."},
            {"agent": "report", "reason": "Generate and persist the structured research report."},
        ]

    if _DATA_RE.search(combined):
        return "langgraph_orchestrator", [
            {"agent": "dataset_analysis", "reason": "Inspect workspace sources and memory for dataset details."},
            {"agent": "research_assistant", "reason": "Answer dataset questions grounded in workspace sources."},
        ]

    planner, core_steps = await core_make_plan(combined)
    return planner, [{**s, "requires_approval": False} for s in core_steps]


def _append_steps(db: Session, task: AgentTask, steps: list[dict[str, Any]], start_index: int = 0) -> None:
    assigned = load_json(task.assigned_agents_json, [])
    for offset, spec in enumerate(steps):
        agent_name = spec["agent"]
        if agent_name not in assigned:
            assigned.append(agent_name)
        db.add(
            AgentTaskStep(
                task_id=task.id,
                step_index=start_index + offset,
                agent_name=agent_name,
                reason=spec.get("reason", ""),
                status="pending",
                requires_approval=1 if spec.get("requires_approval") else 0,
            )
        )
    task.assigned_agents_json = dump_json(assigned)


async def create_task(db: Session, body: TaskCreate) -> dict[str, Any]:
    get_workspace(db, body.workspace_id)
    planner, steps = await _plan_task_steps(body.request)
    relevant_memories = search_memory(db, query=body.request, workspace_id=body.workspace_id, limit=5)

    task = AgentTask(
        workspace_id=body.workspace_id,
        request=body.request,
        status="assigned",
        plan_json=dump_json({"planner": planner, "steps": steps}),
        context_json=dump_json(
            {
                "node_ids": body.node_ids,
                "conversation_id": body.conversation_id,
                "metadata": body.metadata,
                "retrieved_memory_ids": [m["id"] for m in relevant_memories],
            }
        ),
    )
    db.add(task)
    db.flush()
    _append_steps(db, task, steps, start_index=0)
    db.commit()
    db.refresh(task)

    log_activity(
        db,
        task.workspace_id,
        "task_created",
        f"Created research task and assigned {len(steps)} specialist agent step(s).",
        task_id=task.id,
        agent_name="orchestrator",
        status="info",
        metadata={"assigned_agents": load_json(task.assigned_agents_json, []), "memories_found": len(relevant_memories)},
    )

    if body.auto_start:
        return await advance_task(db, task.id)
    return task_out(task)


async def _run_single_step(
    db: Session,
    task: AgentTask,
    step: AgentTaskStep,
    ctx: ToolContext,
    context_data: dict[str, Any],
    accumulated: dict[str, Any],
) -> dict[str, Any]:
    agent = step.agent_name
    node_ids = context_data.get("node_ids")
    conversation_id = context_data.get("conversation_id")

    if agent == "page_understanding":
        await ensure_indexed(ctx)
        nodes = db.query(Node).filter(Node.workspace_id == task.workspace_id)
        if node_ids:
            nodes = nodes.filter(Node.id.in_(node_ids))
        pending = nodes.order_by(Node.created_at).all()[:15]
        analyses = []
        for node in pending:
            analyses.append({"node_id": node.id, "title": node.title, **await call_tool(ctx, "analyze_page", node_id=node.id)})
        topics = sorted({a["main_topic"] for a in analyses})
        summary = f"Analysed {len(analyses)} page(s)" + (f": {', '.join(topics[:6])}." if topics else ".")
        return {"summary": summary, "analyses": analyses}

    if agent == "graph_organization":
        return await graph_organization.run(ctx)

    if agent == "research_assistant":
        return await research_assistant.run(ctx, task.request, conversation_id=conversation_id, node_ids=node_ids)

    if agent == "report":
        return await report_agent.run(ctx, task.request)

    if agent == "dataset_analysis":
        res = await dataset_analysis.run(ctx, task.request, node_ids=node_ids)
        accumulated["dataset_analysis"] = res
        return res

    if agent == "experiment_planning":
        res = await experiment_planning.run(
            ctx,
            task.request,
            node_ids=node_ids,
            dataset_analysis=accumulated.get("dataset_analysis"),
            instructions=task.instructions,
        )
        accumulated["experiment_plan"] = res
        return res

    raise ValueError(f"Unknown agent '{agent}'")


async def advance_task(db: Session, task_id: str) -> dict[str, Any]:
    task = get_task_or_404(db, task_id)
    if task.status in {"paused", "cancelled", "completed", "awaiting_approval"}:
        return task_out(task)

    from app.ai.orchestration.langgraph_flow import run_langgraph_task

    await run_langgraph_task(db, task)
    db.refresh(task)
    return task_out(task)


def pause_task(db: Session, task_id: str) -> dict[str, Any]:
    task = get_task_or_404(db, task_id)
    if task.status in {"completed", "cancelled", "failed"}:
        raise HTTPException(409, f"Cannot pause task in '{task.status}' state")
    task.status = "paused"
    task.updated_at = utcnow()
    db.commit()
    log_activity(
        db,
        task.workspace_id,
        "task_paused",
        "Researcher paused the agent task.",
        task_id=task.id,
        agent_name="orchestrator",
        status="paused",
    )
    return task_out(task)


async def resume_task(db: Session, task_id: str, instructions: str | None = None) -> dict[str, Any]:
    task = get_task_or_404(db, task_id)
    if task.status != "paused":
        raise HTTPException(409, f"Cannot resume task in '{task.status}' state")
    if instructions:
        task.instructions = instructions
    task.status = "running"
    task.updated_at = utcnow()
    db.commit()
    log_activity(
        db,
        task.workspace_id,
        "task_resumed",
        "Researcher resumed the agent task.",
        task_id=task.id,
        agent_name="orchestrator",
        status="running",
    )
    return await advance_task(db, task.id)


async def cancel_task(db: Session, task_id: str) -> dict[str, Any]:
    task = get_task_or_404(db, task_id)
    if task.status in {"completed", "cancelled"}:
        return task_out(task)
    if task.experiment_id:
        try:
            await get_experiment_gateway().cancel_experiment(db, task.experiment_id)
        except Exception:
            pass
    task.status = "cancelled"
    task.pending_approval_json = None
    task.updated_at = utcnow()
    task.completed_at = utcnow()
    db.commit()
    log_activity(
        db,
        task.workspace_id,
        "task_cancelled",
        "Researcher cancelled the agent task.",
        task_id=task.id,
        agent_name="orchestrator",
        status="cancelled",
    )
    return task_out(task)


async def approve_task(db: Session, task_id: str, body: TaskApprove) -> dict[str, Any]:
    task = get_task_or_404(db, task_id)
    if task.status != "awaiting_approval" or not task.pending_approval_json:
        raise HTTPException(409, f"Task is not awaiting approval (status='{task.status}')")

    pending = load_json(task.pending_approval_json, {})
    spec = pending.get("experiment_spec")
    if not spec:
        raise HTTPException(400, "No pending experiment specification found")

    record_agent_performance(db, pending.get("agent", "experiment_planning"), approved=True)
    if body.notes:
        save_memory(
            db,
            workspace_id=task.workspace_id,
            task_id=task.id,
            memory_type="researcher_feedback",
            title="Researcher approval notes",
            content=body.notes,
            verification_status="verified",
            source_agent=body.approved_by,
        )

    log_activity(
        db,
        task.workspace_id,
        "experiment_execution_requested",
        f"Researcher ({body.approved_by}) approved experiment plan. Invoking Experiment Engine.",
        task_id=task.id,
        agent_name="orchestrator",
        status="running",
    )

    gateway = get_experiment_gateway()
    created_exp = gateway.create_experiment(db, spec)
    exp_id = created_exp["id"]
    task.experiment_id = exp_id
    task.pending_approval_json = None
    task.status = "running"
    task.updated_at = utcnow()
    db.commit()

    run_outcome = await gateway.run_experiment(
        db,
        exp_id,
        approved=True,
        approved_by=body.approved_by,
        params_override=body.params_override,
        sync=body.sync,
    )

    results_payload = None
    debug_payload = None
    try:
        results_payload = gateway.get_results(db, exp_id, run_id=run_outcome.get("id"))
    except Exception:
        pass
    try:
        debug_payload = gateway.get_debug_context(db, exp_id, run_id=run_outcome.get("id"))
    except Exception:
        pass

    # Dynamically append and execute Results Analysis Agent
    ctx = ToolContext(db=db, workspace_id=task.workspace_id)
    ra_step = AgentTaskStep(
        task_id=task.id,
        step_index=len(task.steps),
        agent_name="results_analysis",
        reason="Interpret Experiment Engine output and record verified outcomes to Research Memory.",
        status="running",
        started_at=utcnow(),
    )
    db.add(ra_step)
    db.commit()

    started = time.perf_counter()
    analysis = await results_analysis.run(
        ctx,
        task_id=task.id,
        experiment_id=exp_id,
        run_outcome=run_outcome,
        results_payload=results_payload,
        debug_payload=debug_payload,
    )
    duration_ms = int((time.perf_counter() - started) * 1000)

    exp_ok = run_outcome.get("status") == "succeeded"
    ra_step.status = "completed"
    ra_step.output_json = dump_json(analysis)
    ra_step.summary = analysis["summary"]
    ra_step.duration_ms = duration_ms
    ra_step.finished_at = utcnow()
    record_agent_performance(db, "results_analysis", completed=True, success=exp_ok, duration_ms=duration_ms)

    accumulated = load_json(task.result_json, None) or {}
    accumulated["experiment_id"] = exp_id
    accumulated["experiment_run"] = run_outcome
    accumulated["results_analysis"] = analysis
    accumulated["answer"] = analysis["summary"]

    task.result_json = dump_json(accumulated)
    task.current_step_index = len(task.steps)
    task.updated_at = utcnow()
    db.commit()

    log_activity(
        db,
        task.workspace_id,
        "results_analyzed" if exp_ok else "experiment_failed",
        analysis["summary"],
        task_id=task.id,
        agent_name="results_analysis",
        status="ok" if exp_ok else "error",
        metadata={"experiment_id": exp_id, "run_status": run_outcome.get("status")},
    )

    if exp_ok:
        return await advance_task(db, task.id)

    task.status = "failed"
    task.error_message = analysis["summary"]
    task.completed_at = utcnow()
    db.commit()
    return task_out(task)


async def reject_task(db: Session, task_id: str, body: TaskReject) -> dict[str, Any]:
    task = get_task_or_404(db, task_id)
    if task.status != "awaiting_approval":
        raise HTTPException(409, f"Task is not awaiting approval (status='{task.status}')")

    pending = load_json(task.pending_approval_json, {})
    record_agent_performance(db, pending.get("agent", "experiment_planning"), rejected=True)
    save_memory(
        db,
        workspace_id=task.workspace_id,
        task_id=task.id,
        memory_type="researcher_feedback",
        title="Rejected proposed action",
        content=body.reason or "Researcher rejected proposed experiment plan.",
        verification_status="verified",
        source_agent=body.rejected_by,
    )

    task.pending_approval_json = None
    log_activity(
        db,
        task.workspace_id,
        "approval_rejected",
        f"Researcher rejected proposed action: {body.reason or 'no reason provided.'}",
        task_id=task.id,
        agent_name="orchestrator",
        status="rejected",
    )

    if body.redirect_instructions:
        db.commit()
        return await redirect_task(db, task.id, TaskRedirect(instructions=body.redirect_instructions, resume=True))

    task.status = "cancelled"
    task.error_message = body.reason or "Rejected by researcher"
    task.completed_at = utcnow()
    task.updated_at = utcnow()
    db.commit()
    return task_out(task)


async def redirect_task(db: Session, task_id: str, body: TaskRedirect) -> dict[str, Any]:
    task = get_task_or_404(db, task_id)
    if task.status in {"completed", "cancelled"}:
        raise HTTPException(409, f"Cannot redirect task in '{task.status}' state")

    task.instructions = body.instructions
    task.pending_approval_json = None
    task.status = "assigned"
    task.updated_at = utcnow()

    _, new_steps = await _plan_task_steps(task.request, body.instructions)
    start_idx = len(task.steps)
    _append_steps(db, task, new_steps, start_index=start_idx)
    task.current_step_index = start_idx
    db.commit()

    log_activity(
        db,
        task.workspace_id,
        "task_redirected",
        f"Researcher redirected task with new instructions: {body.instructions[:160]}",
        task_id=task.id,
        agent_name="orchestrator",
        status="info",
    )

    if body.resume:
        return await advance_task(db, task.id)
    return task_out(task)


def list_agents_with_performance(db: Session) -> list[dict[str, Any]]:
    perf = get_performance_map(db)
    out = []
    for name, description in AGENT_REGISTRY.items():
        metrics = perf.get(
            name,
            {
                "agent_name": name,
                "tasks_completed": 0,
                "tasks_failed": 0,
                "successful_outcomes": 0,
                "approvals_count": 0,
                "rejections_count": 0,
                "total_execution_ms": 0,
                "avg_execution_ms": 0.0,
            },
        )
        out.append({"name": name, "description": description, "status": "idle", "performance": metrics})
    return out
