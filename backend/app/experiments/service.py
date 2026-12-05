"""Core business logic for experiment lifecycle, execution, recovery, results, and what-if reruns."""

import json
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.experiments.graph_sync import sync_experiment_node, sync_fix_node
from app.experiments.migrate import ensure_experiment_tables
from app.experiments.models import (
    Experiment,
    ExperimentArtifact,
    ExperimentFix,
    ExperimentResult,
    ExperimentRun,
)
from app.experiments.results import compare_run_data
from app.experiments.runner import cancel_active_run, execute_run, read_log_entries, spawn_run_task
from app.experiments.safety import inspect_experiment_safety
from app.experiments.sandbox import SandboxUnavailable, resolve_sandbox_mode
from app.experiments.schemas import (
    DatasetRef,
    EnvConfig,
    ExperimentCreate,
    RecoverRequest,
    RerunRequest,
    RunRequest,
)
from app.experiments.setup import is_venv_cached, resolve_source_context
from app.models import utcnow
from app.services import get_workspace, iso, new_id


def _load(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _artifact_out(row: ExperimentArtifact) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "experiment_id": row.experiment_id,
        "name": row.name,
        "rel_path": row.rel_path,
        "kind": row.kind,
        "mime_type": row.mime_type,
        "size_bytes": row.size_bytes,
        "sha256": row.sha256,
        "download_url": f"/experiments/{row.experiment_id}/artifacts/{row.id}",
        "created_at": iso(row.created_at),
    }


def _fix_out(row: ExperimentFix) -> dict[str, Any]:
    return {
        "id": row.id,
        "experiment_id": row.experiment_id,
        "run_id": row.run_id,
        "error_category": row.error_category,
        "explanation": row.explanation,
        "proposed_patch": _load(row.proposed_patch_json, {}),
        "safe_to_auto_apply": row.safe_to_auto_apply,
        "requires_approval": row.requires_approval,
        "applied": row.applied,
        "applied_at": iso(row.applied_at) if row.applied_at else None,
        "resulting_run_id": row.resulting_run_id,
        "graph_node_id": row.graph_node_id,
        "created_at": iso(row.created_at),
    }


def _result_out(row: ExperimentResult) -> dict[str, Any]:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "experiment_id": row.experiment_id,
        "summary": row.summary,
        "metrics": _load(row.metrics_json, {}),
        "tables": _load(row.tables_json, []),
        "graph_node_id": row.graph_node_id,
        "created_at": iso(row.created_at),
    }


def _run_out(db: Session, row: ExperimentRun) -> dict[str, Any]:
    artifacts = db.query(ExperimentArtifact).filter(ExperimentArtifact.run_id == row.id).all()
    fixes = db.query(ExperimentFix).filter(ExperimentFix.run_id == row.id).all()
    result = db.query(ExperimentResult).filter(ExperimentResult.run_id == row.id).first()
    return {
        "id": row.id,
        "experiment_id": row.experiment_id,
        "parent_run_id": row.parent_run_id,
        "run_number": row.run_number,
        "status": row.status,
        "sandbox_mode": row.sandbox_mode,
        "isolation_details": _load(row.isolation_details_json, {}),
        "command": row.command,
        "params": _load(row.params_json, {}),
        "env_snapshot": _load(row.env_snapshot_json, {}),
        "safety_report": _load(row.safety_report_json, {}),
        "approval_required": row.approval_required,
        "approval_reason": row.approval_reason,
        "approved_by": row.approved_by,
        "approved_at": iso(row.approved_at) if row.approved_at else None,
        "exit_code": row.exit_code,
        "duration_ms": row.duration_ms,
        "error_report": _load(row.error_report_json, None),
        "error_graph_node_id": row.error_graph_node_id,
        "result": _result_out(result) if result else None,
        "artifacts": [_artifact_out(a) for a in artifacts],
        "fixes": [_fix_out(f) for f in fixes],
        "started_at": iso(row.started_at) if row.started_at else None,
        "finished_at": iso(row.finished_at) if row.finished_at else None,
        "created_at": iso(row.created_at),
    }


def _experiment_out(db: Session, exp: Experiment, *, include_runs: bool = True) -> dict[str, Any]:
    runs = (
        db.query(ExperimentRun)
        .filter(ExperimentRun.experiment_id == exp.id)
        .order_by(ExperimentRun.run_number.asc())
        .all()
    )
    children = (
        db.query(Experiment.id, Experiment.title, Experiment.status)
        .filter(Experiment.parent_experiment_id == exp.id)
        .order_by(Experiment.created_at.asc())
        .all()
    )
    latest_run = runs[-1] if runs else None
    out = {
        "id": exp.id,
        "workspace_id": exp.workspace_id,
        "parent_experiment_id": exp.parent_experiment_id,
        "title": exp.title,
        "description": exp.description,
        "source_type": exp.source_type,
        "source_node_ids": _load(exp.source_node_ids_json, []),
        "dataset_refs": _load(exp.dataset_refs_json, []),
        "files": _load(exp.files_json, {}),
        "entry_command": exp.entry_command,
        "env_config": _load(exp.env_config_json, {}),
        "dependencies": _load(exp.dependencies_json, []),
        "params": _load(exp.params_json, {}),
        "status": exp.status,
        "graph_node_id": exp.graph_node_id,
        "what_if_children": [{"id": c.id, "title": c.title, "status": c.status} for c in children],
        "latest_run": _run_out(db, latest_run) if latest_run else None,
        "created_at": iso(exp.created_at),
        "updated_at": iso(exp.updated_at),
        "completed_at": iso(exp.completed_at) if exp.completed_at else None,
    }
    if include_runs:
        out["runs"] = [_run_out(db, r) for r in runs]
    return out


def _get_exp(db: Session, experiment_id: str) -> Experiment:
    ensure_experiment_tables(db)
    exp = db.get(Experiment, experiment_id)
    if exp is None:
        raise HTTPException(404, "Experiment not found")
    return exp


def create_experiment_record(db: Session, body: ExperimentCreate) -> dict[str, Any]:
    ensure_experiment_tables(db)
    get_workspace(db, body.workspace_id)
    try:
        nodes, _ctx = resolve_source_context(db, body.workspace_id, body.source_node_ids)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    title = body.title.strip()
    description = body.description.strip()
    repo_url = body.repo_url

    if not title:
        if nodes:
            title = f"Experiment: {nodes[0].title}"[:200]
        else:
            title = "Untitled Experiment"

    if not description and nodes:
        parts = [n.notes.strip() or n.preview.strip() for n in nodes if (n.notes or n.preview)]
        description = "\n\n".join(parts)[:4000]

    if not repo_url and body.source_type == "repository" and not body.files:
        gh = next((n for n in nodes if n.kind == "github"), None)
        if gh is not None:
            repo_url = gh.url

    # Validate sandbox preference early so bad config is caught on creation
    try:
        resolve_sandbox_mode(body.env_config.sandbox)
    except SandboxUnavailable as exc:
        raise HTTPException(400, str(exc))

    exp = Experiment(
        id=new_id(),
        workspace_id=body.workspace_id,
        title=title,
        description=description,
        source_type=body.source_type,
        source_node_ids_json=json.dumps(body.source_node_ids),
        dataset_refs_json=json.dumps([d.model_dump() for d in body.dataset_refs]),
        files_json=json.dumps(body.files),
        entry_command=body.entry_command.strip(),
        env_config_json=json.dumps({**body.env_config.model_dump(), **({"repo_url": repo_url} if repo_url else {})}),
        dependencies_json=json.dumps(body.dependencies),
        params_json=json.dumps(body.params),
        status="draft",
    )
    db.add(exp)
    db.flush()
    sync_experiment_node(db, exp, body.source_node_ids)
    db.commit()
    db.refresh(exp)
    return _experiment_out(db, exp)


def list_experiments_for_workspace(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    ensure_experiment_tables(db)
    get_workspace(db, workspace_id)
    rows = (
        db.query(Experiment)
        .filter(Experiment.workspace_id == workspace_id)
        .order_by(Experiment.created_at.desc())
        .all()
    )
    return [_experiment_out(db, row, include_runs=False) for row in rows]


def get_experiment_detail(db: Session, experiment_id: str) -> dict[str, Any]:
    exp = _get_exp(db, experiment_id)
    return _experiment_out(db, exp, include_runs=True)


async def start_experiment_run(
    db: Session,
    experiment_id: str,
    body: RunRequest,
    *,
    parent_run_id: str | None = None,
) -> dict[str, Any]:
    exp = _get_exp(db, experiment_id)
    active = (
        db.query(ExperimentRun)
        .filter(ExperimentRun.experiment_id == exp.id, ExperimentRun.status.in_(["preparing", "running", "queued"]))
        .first()
    )
    if active is not None:
        raise HTTPException(409, f"Run {active.id} is already {active.status}")

    raw_env = _load(exp.env_config_json, {})
    repo_url = raw_env.get("repo_url")
    env_config = EnvConfig.model_validate({k: v for k, v in raw_env.items() if k != "repo_url"})
    if body.allow_network is not None:
        env_config = env_config.model_copy(update={"allow_network": body.allow_network})
    if body.timeout_s is not None:
        env_config = env_config.model_copy(update={"timeout_s": body.timeout_s})

    dependencies = _load(exp.dependencies_json, [])
    files = _load(exp.files_json, {})
    dataset_refs = [DatasetRef.model_validate(d) for d in _load(exp.dataset_refs_json, [])]
    params = {**_load(exp.params_json, {}), **(body.params_override or {})}

    safety = inspect_experiment_safety(
        entry_command=exp.entry_command,
        files=files,
        dependencies=dependencies,
        dataset_refs=dataset_refs,
        env_config=env_config,
        repo_url=repo_url,
        deps_already_cached=is_venv_cached(dependencies, env_config.python_version),
    )
    if safety.blocked:
        raise HTTPException(400, {"message": "Experiment blocked by safety policy", "reasons": safety.block_reasons})

    # Reuse an awaiting_approval run if researcher is approving it now
    awaiting = (
        db.query(ExperimentRun)
        .filter(ExperimentRun.experiment_id == exp.id, ExperimentRun.status == "awaiting_approval")
        .order_by(ExperimentRun.run_number.desc())
        .first()
    )

    if safety.requires_approval and not body.approved:
        if awaiting is None:
            next_num = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == exp.id).count() + 1
            awaiting = ExperimentRun(
                id=new_id(),
                experiment_id=exp.id,
                parent_run_id=parent_run_id,
                run_number=next_num,
                status="awaiting_approval",
                sandbox_mode=resolve_sandbox_mode(env_config.sandbox),
                command=exp.entry_command,
                params_json=json.dumps(params),
                env_snapshot_json=json.dumps({"repo_url": repo_url} if repo_url else {}),
                safety_report_json=json.dumps(safety.as_dict()),
                approval_required=True,
                approval_reason="; ".join(safety.approval_reasons),
            )
            db.add(awaiting)
        else:
            awaiting.safety_report_json = json.dumps(safety.as_dict())
            awaiting.approval_reason = "; ".join(safety.approval_reasons)
        exp.status = "awaiting_approval"
        exp.updated_at = utcnow()
        db.commit()
        db.refresh(awaiting)
        return _run_out(db, awaiting)

    if awaiting is not None and body.approved:
        run = awaiting
        run.status = "queued"
        run.approved_by = body.approved_by
        run.approved_at = utcnow()
        run.params_json = json.dumps(params)
        run.isolation_details_json = json.dumps(
            {
                **({"allow_network_override": body.allow_network} if body.allow_network is not None else {}),
                **({"timeout_override": body.timeout_s} if body.timeout_s is not None else {}),
            }
        )
    else:
        next_num = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == exp.id).count() + 1
        run = ExperimentRun(
            id=new_id(),
            experiment_id=exp.id,
            parent_run_id=parent_run_id,
            run_number=next_num,
            status="queued",
            sandbox_mode=resolve_sandbox_mode(env_config.sandbox),
            command=exp.entry_command,
            params_json=json.dumps(params),
            env_snapshot_json=json.dumps({"repo_url": repo_url} if repo_url else {}),
            safety_report_json=json.dumps(safety.as_dict()),
            approval_required=safety.requires_approval,
            approval_reason="; ".join(safety.approval_reasons),
            approved_by=body.approved_by if body.approved else None,
            approved_at=utcnow() if body.approved else None,
            isolation_details_json=json.dumps(
                {
                    **({"allow_network_override": body.allow_network} if body.allow_network is not None else {}),
                    **({"timeout_override": body.timeout_s} if body.timeout_s is not None else {}),
                }
            ),
        )
        db.add(run)

    exp.status = "queued"
    exp.updated_at = utcnow()
    db.commit()
    db.refresh(run)
    run_id = run.id

    if body.sync:
        await execute_run(exp.id, run_id)
        db.expire_all()
        refreshed = db.get(ExperimentRun, run_id)
        return _run_out(db, refreshed)

    spawn_run_task(exp.id, run_id)
    return _run_out(db, run)


async def cancel_experiment_run(db: Session, experiment_id: str, run_id: str | None = None) -> dict[str, Any]:
    exp = _get_exp(db, experiment_id)
    query = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == exp.id)
    if run_id:
        run = query.filter(ExperimentRun.id == run_id).first()
    else:
        run = (
            query.filter(ExperimentRun.status.in_(["running", "preparing", "queued", "awaiting_approval"]))
            .order_by(ExperimentRun.run_number.desc())
            .first()
        )
    if run is None:
        raise HTTPException(404, "No active or pending run found to cancel")

    if run.status in {"awaiting_approval", "queued"}:
        run.status = "cancelled"
        run.finished_at = utcnow()
        exp.status = "cancelled"
        exp.updated_at = utcnow()
        db.commit()
        db.refresh(run)
        return _run_out(db, run)

    cancelled_live = await cancel_active_run(run.id)
    if not cancelled_live and run.status in {"preparing", "running"}:
        run.status = "cancelled"
        run.finished_at = utcnow()
        exp.status = "cancelled"
        exp.updated_at = utcnow()
        db.commit()
    else:
        # Wait briefly for background runner finalization to flush DB
        import asyncio

        for _ in range(25):
            db.expire_all()
            current = db.get(ExperimentRun, run.id)
            if current and current.status == "cancelled":
                return _run_out(db, current)
            await asyncio.sleep(0.1)
    db.expire_all()
    return _run_out(db, db.get(ExperimentRun, run.id))


def get_experiment_logs(
    db: Session,
    experiment_id: str,
    *,
    run_id: str | None = None,
    offset: int = 0,
    limit: int = 500,
    stream: str = "all",
) -> dict[str, Any]:
    exp = _get_exp(db, experiment_id)
    run = _pick_run(db, exp.id, run_id)
    if run is None:
        return {"experiment_id": exp.id, "run_id": None, "status": exp.status, "entries": [], "total": 0, "offset": 0, "has_more": False}
    data = read_log_entries(run.log_path, offset=offset, limit=limit, stream=stream)
    return {"experiment_id": exp.id, "run_id": run.id, "run_number": run.run_number, "status": run.status, **data}


def get_experiment_results(db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]:
    exp = _get_exp(db, experiment_id)
    run = _pick_run(db, exp.id, run_id)
    if run is None:
        return {"experiment_id": exp.id, "run_id": None, "status": exp.status, "result": None, "artifacts": [], "comparison": None}
    result = db.query(ExperimentResult).filter(ExperimentResult.run_id == run.id).first()
    artifacts = db.query(ExperimentArtifact).filter(ExperimentArtifact.run_id == run.id).all()
    comparison = compare_with_parent(db, exp.id) if exp.parent_experiment_id else None
    return {
        "experiment_id": exp.id,
        "run_id": run.id,
        "run_number": run.run_number,
        "status": run.status,
        "duration_ms": run.duration_ms,
        "result": _result_out(result) if result else None,
        "artifacts": [_artifact_out(a) for a in artifacts],
        "comparison": comparison,
    }


def get_experiment_debug(db: Session, experiment_id: str, *, run_id: str | None = None) -> dict[str, Any]:
    exp = _get_exp(db, experiment_id)
    run = _pick_run(db, exp.id, run_id)
    if run is None:
        return {"experiment_id": exp.id, "run_id": None, "status": exp.status, "error_report": None, "fixes": [], "stderr_tail": []}
    fixes = db.query(ExperimentFix).filter(ExperimentFix.run_id == run.id).all()
    logs = read_log_entries(run.log_path, offset=0, limit=100, stream="stderr")
    return {
        "experiment_id": exp.id,
        "run_id": run.id,
        "run_number": run.run_number,
        "status": run.status,
        "sandbox_mode": run.sandbox_mode,
        "exit_code": run.exit_code,
        "error_report": _load(run.error_report_json, None),
        "fixes": [_fix_out(f) for f in fixes],
        "stderr_tail": [e["line"] for e in logs["entries"][-40:]],
        "env_snapshot": _load(run.env_snapshot_json, {}),
    }


def get_artifact_path(db: Session, experiment_id: str, artifact_id: str) -> tuple[Path, str, str]:
    exp = _get_exp(db, experiment_id)
    art = db.get(ExperimentArtifact, artifact_id)
    if art is None or art.experiment_id != exp.id:
        raise HTTPException(404, "Artifact not found")
    run = db.get(ExperimentRun, art.run_id)
    if run is None or not run.work_dir:
        raise HTTPException(404, "Artifact work directory missing")
    base = Path(run.work_dir).resolve()
    target = (base / art.rel_path).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(404, "Artifact file not found on disk")
    return target, art.mime_type, art.name


async def create_what_if_rerun(db: Session, experiment_id: str, body: RerunRequest) -> dict[str, Any]:
    """Duplicate an experiment with modified parameters while leaving the original immutable."""
    orig = _get_exp(db, experiment_id)
    orig_env = _load(orig.env_config_json, {})
    merged_env = {**orig_env, **(body.env_config or {})}
    orig_params = _load(orig.params_json, {})
    merged_params = {**orig_params, **(body.params or {})}
    orig_files = _load(orig.files_json, {})
    merged_files = {**orig_files, **(body.files or {})}
    deps = body.dependencies if body.dependencies is not None else _load(orig.dependencies_json, [])
    source_ids = _load(orig.source_node_ids_json, [])

    # Validate merged env_config
    repo_url = merged_env.get("repo_url")
    EnvConfig.model_validate({k: v for k, v in merged_env.items() if k != "repo_url"})

    clone = Experiment(
        id=new_id(),
        workspace_id=orig.workspace_id,
        parent_experiment_id=orig.id,
        title=(body.title or f"{orig.title} (what-if)").strip()[:200],
        description=(body.description if body.description is not None else orig.description)[:4000],
        source_type=orig.source_type,
        source_node_ids_json=orig.source_node_ids_json,
        dataset_refs_json=orig.dataset_refs_json,
        files_json=json.dumps(merged_files),
        entry_command=(body.entry_command or orig.entry_command).strip(),
        env_config_json=json.dumps(merged_env),
        dependencies_json=json.dumps(deps),
        params_json=json.dumps(merged_params),
        status="draft",
    )
    db.add(clone)
    db.flush()
    sync_experiment_node(db, clone, source_ids)
    db.commit()
    db.refresh(clone)

    if body.auto_run:
        await start_experiment_run(db, clone.id, RunRequest(approved=body.approved, sync=body.sync))
        db.expire_all()
        clone = db.get(Experiment, clone.id)

    return _experiment_out(db, clone)


async def recover_experiment(db: Session, experiment_id: str, body: RecoverRequest) -> dict[str, Any]:
    """Apply an approved fix (or explicit patch) to a failed experiment and trigger a new run."""
    exp = _get_exp(db, experiment_id)
    failed_run = (
        db.query(ExperimentRun)
        .filter(ExperimentRun.experiment_id == exp.id, ExperimentRun.status.in_(["failed", "timed_out"]))
        .order_by(ExperimentRun.run_number.desc())
        .first()
    )
    if failed_run is None:
        raise HTTPException(400, "No failed run to recover from")

    fix: ExperimentFix | None = None
    if body.fix_id:
        fix = db.get(ExperimentFix, body.fix_id)
        if fix is None or fix.experiment_id != exp.id:
            raise HTTPException(404, "Fix proposal not found")
        patch = _load(fix.proposed_patch_json, {})
        requires_approval = fix.requires_approval
    elif body.patch is not None:
        patch = body.patch.model_dump(exclude_none=True)
        # Explicit code/dependency/env changes require explicit approval
        requires_approval = bool(patch.get("dependencies") is not None or patch.get("files") is not None or patch.get("env_config") is not None)
        fix = ExperimentFix(
            experiment_id=exp.id,
            run_id=failed_run.id,
            error_category=(_load(failed_run.error_report_json, {}) or {}).get("category", "manual_fix"),
            explanation="Researcher-supplied recovery patch.",
            proposed_patch_json=json.dumps(patch),
            safe_to_auto_apply=not requires_approval,
            requires_approval=requires_approval,
        )
        db.add(fix)
        db.flush()
    else:
        fix = (
            db.query(ExperimentFix)
            .filter(ExperimentFix.run_id == failed_run.id, ExperimentFix.applied.is_(False))
            .order_by(ExperimentFix.created_at.asc())
            .first()
        )
        if fix is None:
            raise HTTPException(404, "No proposed fix available; supply an explicit patch")
        patch = _load(fix.proposed_patch_json, {})
        requires_approval = fix.requires_approval

    if requires_approval and not body.approved:
        raise HTTPException(
            409,
            f"Applying this fix requires explicit approval (approved=true): {fix.explanation}",
        )

    # Apply patch to experiment configuration
    if "dependencies" in patch and patch["dependencies"] is not None:
        exp.dependencies_json = json.dumps(patch["dependencies"])
    if "params" in patch and patch["params"] is not None:
        merged_params = {**_load(exp.params_json, {}), **patch["params"]}
        exp.params_json = json.dumps(merged_params)
    if "env_config" in patch and patch["env_config"] is not None:
        merged_env = {**_load(exp.env_config_json, {}), **patch["env_config"]}
        exp.env_config_json = json.dumps(merged_env)
    if "files" in patch and patch["files"] is not None:
        merged_files = {**_load(exp.files_json, {}), **patch["files"]}
        exp.files_json = json.dumps(merged_files)
    if "entry_command" in patch and patch["entry_command"] is not None:
        exp.entry_command = str(patch["entry_command"]).strip()

    exp.updated_at = utcnow()
    db.commit()

    run_out = await start_experiment_run(
        db,
        exp.id,
        RunRequest(approved=body.approved, approved_by=body.approved_by, sync=body.sync),
        parent_run_id=failed_run.id,
    )
    fix.applied = True
    fix.applied_at = utcnow()
    fix.resulting_run_id = run_out["id"]
    new_run = db.get(ExperimentRun, run_out["id"])
    if new_run is not None:
        sync_fix_node(db, exp, failed_run, fix, new_run)
    db.commit()
    return {"fix": _fix_out(fix), "run": run_out}


def compare_with_parent(db: Session, experiment_id: str) -> dict[str, Any] | None:
    exp = _get_exp(db, experiment_id)
    if not exp.parent_experiment_id:
        return None
    parent = db.get(Experiment, exp.parent_experiment_id)
    if parent is None:
        return None

    def _latest_metrics(e: Experiment) -> tuple[dict, str, int | None]:
        runs = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == e.id).order_by(ExperimentRun.run_number.desc()).all()
        if not runs:
            return {}, e.status, None
        for r in runs:
            res = db.query(ExperimentResult).filter(ExperimentResult.run_id == r.id).first()
            if res is not None:
                return _load(res.metrics_json, {}), r.status, r.duration_ms
        return {}, runs[0].status, runs[0].duration_ms

    m1, s1, d1 = _latest_metrics(parent)
    m2, s2, d2 = _latest_metrics(exp)
    return compare_run_data(
        base_title=parent.title,
        base_params=_load(parent.params_json, {}),
        base_metrics=m1,
        base_status=s1,
        base_duration_ms=d1,
        other_title=exp.title,
        other_params=_load(exp.params_json, {}),
        other_metrics=m2,
        other_status=s2,
        other_duration_ms=d2,
    )


def _pick_run(db: Session, experiment_id: str, run_id: str | None) -> ExperimentRun | None:
    query = db.query(ExperimentRun).filter(ExperimentRun.experiment_id == experiment_id)
    if run_id:
        run = query.filter(ExperimentRun.id == run_id).first()
        if run is None:
            raise HTTPException(404, "Run not found")
        return run
    return query.order_by(ExperimentRun.run_number.desc()).first()

