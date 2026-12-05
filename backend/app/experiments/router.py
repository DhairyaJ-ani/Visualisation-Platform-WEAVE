"""Dedicated FastAPI router for the Experiment Reproduction Engine.

Mounted at root (e.g. /experiments/*) to match Weave's existing conventions; Next.js proxies
/api/experiments/* to FastAPI /experiments/*.
"""

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.experiments.migrate import ensure_experiment_tables
from app.experiments.runner import subscribe_run_logs, unsubscribe_run_logs
from app.experiments.schemas import CancelRequest, ExperimentCreate, RecoverRequest, RerunRequest, RunRequest
from app.experiments.service import (
    cancel_experiment_run,
    compare_with_parent,
    create_experiment_record,
    create_what_if_rerun,
    get_artifact_path,
    get_experiment_debug,
    get_experiment_detail,
    get_experiment_logs,
    get_experiment_results,
    list_experiments_for_workspace,
    recover_experiment,
    start_experiment_run,
)


def _ensure_tables(db: Session = Depends(get_db)) -> Session:
    ensure_experiment_tables(db)
    return db


router = APIRouter(tags=["experiments"])


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/experiments", status_code=201)
def create_experiment_route(body: ExperimentCreate, db: Session = Depends(_ensure_tables)):
    return create_experiment_record(db, body)


@router.get("/experiments")
def list_experiments_route(workspace_id: str = Query(..., min_length=1), db: Session = Depends(_ensure_tables)):
    return list_experiments_for_workspace(db, workspace_id)


@router.get("/experiments/{experiment_id}")
def get_experiment_route(experiment_id: str, db: Session = Depends(_ensure_tables)):
    return get_experiment_detail(db, experiment_id)


@router.post("/experiments/{experiment_id}/run")
async def run_experiment_route(
    experiment_id: str,
    body: RunRequest | None = None,
    db: Session = Depends(_ensure_tables),
):
    return await start_experiment_run(db, experiment_id, body or RunRequest())


@router.post("/experiments/{experiment_id}/cancel")
async def cancel_experiment_route(
    experiment_id: str,
    body: CancelRequest | None = None,
    db: Session = Depends(_ensure_tables),
):
    return await cancel_experiment_run(db, experiment_id, run_id=body.run_id if body else None)


@router.get("/experiments/{experiment_id}/logs")
def get_logs_route(
    experiment_id: str,
    run_id: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=5000),
    stream: str = Query("all", pattern="^(all|stdout|stderr)$"),
    db: Session = Depends(_ensure_tables),
):
    return get_experiment_logs(db, experiment_id, run_id=run_id, offset=offset, limit=limit, stream=stream)


@router.get("/experiments/{experiment_id}/logs/stream")
async def stream_logs_route(
    experiment_id: str,
    run_id: str | None = None,
    db: Session = Depends(_ensure_tables),
):
    detail = get_experiment_detail(db, experiment_id)
    target_run = None
    if run_id:
        target_run = next((r for r in detail["runs"] if r["id"] == run_id), None)
        if target_run is None:
            raise HTTPException(404, "Run not found")
    elif detail["runs"]:
        target_run = detail["runs"][-1]

    if target_run is None:
        async def empty_events():
            yield _sse("done", {"run_id": None})

        return StreamingResponse(empty_events(), media_type="text/event-stream")

    rid = target_run["id"]
    queue = subscribe_run_logs(rid)
    initial = get_experiment_logs(db, experiment_id, run_id=rid, offset=0, limit=5000)

    async def events():
        try:
            for entry in initial["entries"]:
                yield _sse("log", entry)
            if queue is None:
                yield _sse("status", {"status": target_run["status"]})
                yield _sse("done", {"run_id": rid})
                return
            while True:
                try:
                    event_name, payload = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield _sse(event_name, payload)
                    if event_name == "done":
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            if queue is not None:
                unsubscribe_run_logs(rid, queue)

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/experiments/{experiment_id}/results")
def get_results_route(
    experiment_id: str,
    run_id: str | None = None,
    db: Session = Depends(_ensure_tables),
):
    return get_experiment_results(db, experiment_id, run_id=run_id)


@router.get("/experiments/{experiment_id}/artifacts/{artifact_id}")
def download_artifact_route(
    experiment_id: str,
    artifact_id: str,
    db: Session = Depends(_ensure_tables),
):
    path, mime_type, name = get_artifact_path(db, experiment_id, artifact_id)
    return FileResponse(path, media_type=mime_type, filename=name)


@router.get("/experiments/{experiment_id}/debug")
def get_debug_route(
    experiment_id: str,
    run_id: str | None = None,
    db: Session = Depends(_ensure_tables),
):
    return get_experiment_debug(db, experiment_id, run_id=run_id)


@router.post("/experiments/{experiment_id}/rerun", status_code=201)
async def rerun_experiment_route(
    experiment_id: str,
    body: RerunRequest | None = None,
    db: Session = Depends(_ensure_tables),
):
    return await create_what_if_rerun(db, experiment_id, body or RerunRequest())


@router.post("/experiments/{experiment_id}/recover")
async def recover_experiment_route(
    experiment_id: str,
    body: RecoverRequest | None = None,
    db: Session = Depends(_ensure_tables),
):
    return await recover_experiment(db, experiment_id, body or RecoverRequest())


@router.get("/experiments/{experiment_id}/compare")
def compare_experiment_route(
    experiment_id: str,
    db: Session = Depends(_ensure_tables),
):
    comparison = compare_with_parent(db, experiment_id)
    if comparison is None:
        raise HTTPException(404, "This experiment has no parent experiment to compare against")
    return comparison
