"""Clean Python service interface for Person 2's AI Agent Orchestrator.

Allows Person 2 to create, run, monitor, diagnose, recover, and rerun experiments
without coupling to HTTP/FastAPI or touching experiment internals.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.experiments.schemas import ExperimentCreate, RecoverRequest, RerunRequest, RunRequest
from app.experiments.service import (
    cancel_experiment_run,
    compare_with_parent,
    create_experiment_record,
    create_what_if_rerun,
    get_experiment_debug,
    get_experiment_detail,
    get_experiment_logs,
    get_experiment_results,
    list_experiments_for_workspace,
    recover_experiment,
    start_experiment_run,
)


def create_experiment(db: Session, payload: dict[str, Any] | ExperimentCreate) -> dict[str, Any]:
    model = payload if isinstance(payload, ExperimentCreate) else ExperimentCreate.model_validate(payload)
    return create_experiment_record(db, model)


def list_experiments(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    return list_experiments_for_workspace(db, workspace_id)


def get_experiment(db: Session, experiment_id: str) -> dict[str, Any]:
    return get_experiment_detail(db, experiment_id)


async def run_experiment(
    db: Session,
    experiment_id: str,
    *,
    approved: bool = False,
    approved_by: str = "agent_orchestrator",
    allow_network: bool | None = None,
    timeout_s: float | None = None,
    params_override: dict[str, Any] | None = None,
    sync: bool = False,
) -> dict[str, Any]:
    req = RunRequest(
        approved=approved,
        approved_by=approved_by,
        allow_network=allow_network,
        timeout_s=timeout_s,
        params_override=params_override,
        sync=sync,
    )
    return await start_experiment_run(db, experiment_id, req)


async def cancel_experiment(db: Session, experiment_id: str, run_id: str | None = None) -> dict[str, Any]:
    return await cancel_experiment_run(db, experiment_id, run_id=run_id)


def get_logs(
    db: Session,
    experiment_id: str,
    *,
    run_id: str | None = None,
    offset: int = 0,
    limit: int = 500,
    stream: str = "all",
) -> dict[str, Any]:
    return get_experiment_logs(db, experiment_id, run_id=run_id, offset=offset, limit=limit, stream=stream)


def get_debug_context(db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]:
    return get_experiment_debug(db, experiment_id, run_id=run_id)


def get_results(db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]:
    return get_experiment_results(db, experiment_id, run_id=run_id)


async def apply_fix_and_retry(
    db: Session,
    experiment_id: str,
    *,
    fix_id: str | None = None,
    patch: dict[str, Any] | None = None,
    approved: bool = False,
    approved_by: str = "researcher",
    sync: bool = False,
) -> dict[str, Any]:
    req = RecoverRequest.model_validate(
        {"fix_id": fix_id, "patch": patch, "approved": approved, "approved_by": approved_by, "sync": sync}
    )
    return await recover_experiment(db, experiment_id, req)


async def rerun_what_if(
    db: Session,
    experiment_id: str,
    *,
    title: str | None = None,
    params: dict[str, Any] | None = None,
    files: dict[str, str] | None = None,
    dependencies: list[str] | None = None,
    env_config: dict[str, Any] | None = None,
    entry_command: str | None = None,
    auto_run: bool = False,
    approved: bool = False,
    sync: bool = False,
) -> dict[str, Any]:
    req = RerunRequest(
        title=title,
        params=params,
        files=files,
        dependencies=dependencies,
        env_config=env_config,
        entry_command=entry_command,
        auto_run=auto_run,
        approved=approved,
        sync=sync,
    )
    return await create_what_if_rerun(db, experiment_id, req)


def compare_experiment(db: Session, experiment_id: str) -> dict[str, Any] | None:
    return compare_with_parent(db, experiment_id)

