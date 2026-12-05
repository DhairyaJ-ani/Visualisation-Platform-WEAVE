"""Async execution engine: runs isolated experiments, streams/persists logs, handles cancel/timeouts."""

import asyncio
import hashlib
import json
import os
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app import database
from app.experiments.errors import diagnose_failure
from app.experiments.graph_sync import sync_error_node, sync_result_node
from app.experiments.models import (
    Experiment,
    ExperimentArtifact,
    ExperimentFix,
    ExperimentResult,
    ExperimentRun,
)
from app.experiments.results import discover_artifacts, extract_metrics_and_tables
from app.experiments.sandbox import apply_posix_rlimits, build_sandbox_command
from app.experiments.schemas import DatasetRef, EnvConfig
from app.experiments.setup import ensure_venv, resolve_source_context, run_log_file, run_work_dir, stage_run_workspace
from app.models import utcnow

MAX_LOG_BYTES = 5 * 1024 * 1024  # 5 MB per run log cap


@dataclass
class ActiveRunHandle:
    run_id: str
    experiment_id: str
    process: asyncio.subprocess.Process | None = None
    subscribers: set[asyncio.Queue] = field(default_factory=set)
    cancel_requested: bool = False
    done: bool = False


_ACTIVE_RUNS: dict[str, ActiveRunHandle] = {}
_BACKGROUND_TASKS: set[asyncio.Task] = set()


def get_active_handle(run_id: str) -> ActiveRunHandle | None:
    return _ACTIVE_RUNS.get(run_id)


def subscribe_run_logs(run_id: str) -> asyncio.Queue | None:
    handle = _ACTIVE_RUNS.get(run_id)
    if handle is None or handle.done:
        return None
    q: asyncio.Queue = asyncio.Queue(maxsize=1000)
    handle.subscribers.add(q)
    return q


def unsubscribe_run_logs(run_id: str, queue: asyncio.Queue) -> None:
    handle = _ACTIVE_RUNS.get(run_id)
    if handle is not None:
        handle.subscribers.discard(queue)


def read_log_entries(log_path: str | Path, *, offset: int = 0, limit: int = 500, stream: str = "all") -> dict[str, Any]:
    path = Path(log_path)
    if not log_path or not path.is_file():
        return {"entries": [], "total": 0, "offset": offset, "has_more": False}
    entries: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            raw = line.strip()
            if not raw:
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                row = {"ts": "", "stream": "stdout", "line": raw}
            if stream != "all" and row.get("stream") != stream:
                continue
            entries.append(row)
    total = len(entries)
    sliced = entries[offset : offset + limit]
    return {"entries": sliced, "total": total, "offset": offset, "has_more": offset + len(sliced) < total}


class _LogWriter:
    def __init__(self, path: Path, handle: ActiveRunHandle) -> None:
        self.path = path
        self.handle = handle
        self.bytes_written = 0
        self.truncated = False
        self.stdout_lines: list[str] = []
        self.stderr_lines: list[str] = []
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("", encoding="utf-8")

    def emit(self, stream: str, line: str) -> None:
        entry = {"ts": utcnow().isoformat(), "stream": stream, "line": line}
        if stream == "stdout":
            self.stdout_lines.append(line)
        else:
            self.stderr_lines.append(line)

        encoded = (json.dumps(entry) + "\n").encode("utf-8")
        if self.bytes_written + len(encoded) <= MAX_LOG_BYTES:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(encoded.decode("utf-8"))
            self.bytes_written += len(encoded)
        elif not self.truncated:
            self.truncated = True
            note = json.dumps({"ts": utcnow().isoformat(), "stream": "stderr", "line": "[log truncated: 5 MB limit reached]"}) + "\n"
            with self.path.open("a", encoding="utf-8") as f:
                f.write(note)

        self._broadcast("log", entry)

    def broadcast_status(self, status: str, extra: dict | None = None) -> None:
        self._broadcast("status", {"status": status, **(extra or {})})

    def _broadcast(self, event: str, data: dict) -> None:
        for q in list(self.handle.subscribers):
            try:
                q.put_nowait((event, data))
            except asyncio.QueueFull:
                pass


def _kill_process_group(proc: asyncio.subprocess.Process, sig: int) -> None:
    if proc.returncode is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), sig)
        else:
            proc.send_signal(sig)
    except ProcessLookupError:
        pass
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


async def cancel_active_run(run_id: str) -> bool:
    """Cancel an active running/preparing experiment run and terminate its process group."""
    handle = _ACTIVE_RUNS.get(run_id)
    if handle is None:
        return False
    handle.cancel_requested = True
    proc = handle.process
    if proc is not None and proc.returncode is None:
        _kill_process_group(proc, signal.SIGTERM)
        for _ in range(15):
            if proc.returncode is not None:
                break
            await asyncio.sleep(0.1)
        if proc.returncode is None:
            _kill_process_group(proc, signal.SIGKILL)
    return True


def reconcile_orphaned_runs() -> int:
    """Mark any preparing/running runs left over from a prior server crash as failed."""
    db = database.session()
    try:
        from app.experiments.migrate import ensure_experiment_tables

        ensure_experiment_tables(db)
        stuck = db.query(ExperimentRun).filter(ExperimentRun.status.in_(["preparing", "running"])).all()
        for run in stuck:
            if run.id in _ACTIVE_RUNS:
                continue
            run.status = "failed"
            run.finished_at = utcnow()
            run.error_report_json = json.dumps(
                {
                    "category": "setup_failed",
                    "summary": "Run interrupted by server restart.",
                    "explanation": "The backend restarted while this run was active.",
                }
            )
            exp = db.get(Experiment, run.experiment_id)
            if exp is not None and exp.status in {"preparing", "running"}:
                exp.status = "failed"
                exp.updated_at = utcnow()
        if stuck:
            db.commit()
        return len(stuck)
    finally:
        db.close()


def spawn_run_task(experiment_id: str, run_id: str) -> asyncio.Task:
    task = asyncio.create_task(execute_run(experiment_id, run_id))
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task


async def execute_run(experiment_id: str, run_id: str) -> None:
    """Prepare environment, execute in sandbox, persist logs/results/errors/artifacts, and sync graph."""
    db = database.session()
    handle = ActiveRunHandle(run_id=run_id, experiment_id=experiment_id)
    _ACTIVE_RUNS[run_id] = handle
    writer: _LogWriter | None = None
    timed_out = False
    setup_error: str | None = None

    try:
        exp = db.get(Experiment, experiment_id)
        run = db.get(ExperimentRun, run_id)
        if exp is None or run is None:
            return

        work_dir = run_work_dir(experiment_id, run_id)
        log_file = run_log_file(experiment_id, run_id)
        run.work_dir = str(work_dir)
        run.log_path = str(log_file)
        run.status = "preparing"
        run.started_at = utcnow()
        exp.status = "preparing"
        exp.updated_at = utcnow()
        db.commit()

        writer = _LogWriter(log_file, handle)
        writer.broadcast_status("preparing")

        env_config = EnvConfig.model_validate(json.loads(exp.env_config_json or "{}"))
        if run.isolation_details_json:
            iso = json.loads(run.isolation_details_json)
            if isinstance(iso, dict) and "allow_network_override" in iso:
                env_config = env_config.model_copy(update={"allow_network": bool(iso["allow_network_override"])})
            if isinstance(iso, dict) and "timeout_override" in iso:
                env_config = env_config.model_copy(update={"timeout_s": float(iso["timeout_override"])})

        dependencies = json.loads(exp.dependencies_json or "[]")
        files = json.loads(exp.files_json or "{}")
        params = json.loads(run.params_json or "{}")
        dataset_refs = [DatasetRef.model_validate(d) for d in json.loads(exp.dataset_refs_json or "[]")]
        source_node_ids = json.loads(exp.source_node_ids_json or "[]")
        source_repo = None
        try:
            _, source_context = resolve_source_context(db, exp.workspace_id, source_node_ids)
        except Exception:
            source_context = []

        # Pull repo_url from env_snapshot or source node if recorded during creation
        staged_meta = json.loads(run.env_snapshot_json or "{}")
        source_repo = staged_meta.get("repo_url")

        venv_dir = None
        env_snapshot: dict[str, Any] = {}
        try:
            venv_dir, env_snapshot = await ensure_venv(dependencies, env_config, log_fn=writer.emit)
            staged_datasets = await stage_run_workspace(
                work_dir=work_dir,
                files=files,
                params=params,
                dataset_refs=dataset_refs,
                source_context=source_context,
                repo_url=source_repo,
                log_fn=writer.emit,
            )
            env_snapshot["staged_datasets"] = staged_datasets
        except Exception as exc:
            setup_error = str(exc)
            writer.emit("stderr", f"[setup error] {setup_error}")

        staged_hashes: dict[str, str] = {}
        for rel, content in files.items():
            staged_hashes[rel] = hashlib.sha256(content.encode("utf-8")).hexdigest()
        for ds in env_snapshot.get("staged_datasets", []):
            staged_hashes[ds["path"]] = ds["sha256"]

        if handle.cancel_requested:
            _finalize_cancelled(db, exp, run, writer)
            return

        if setup_error is not None:
            _finalize_failure(
                db, exp, run, writer,
                exit_code=-1,
                duration_ms=int((utcnow() - run.started_at).total_seconds() * 1000) if run.started_at else 0,
                timed_out=False,
                setup_error=setup_error,
                files=files,
                dataset_refs=[d.model_dump() for d in dataset_refs],
                dependencies=dependencies,
                params=params,
            )
            return

        sandbox_cmd = build_sandbox_command(
            experiment_id=experiment_id,
            run_id=run_id,
            work_dir=work_dir,
            entry_command=run.command or exp.entry_command,
            env_config=env_config,
            venv_dir=venv_dir,
        )
        run.sandbox_mode = sandbox_cmd.mode
        run.isolation_details_json = json.dumps({**sandbox_cmd.details, "isolated": sandbox_cmd.isolated})
        run.env_snapshot_json = json.dumps(env_snapshot)
        run.status = "running"
        exp.status = "running"
        exp.updated_at = utcnow()
        db.commit()

        writer.emit("stdout", f"[sandbox] mode={sandbox_cmd.mode} isolated={sandbox_cmd.isolated} command={run.command}")
        writer.broadcast_status("running", {"sandbox_mode": sandbox_cmd.mode})

        started_perf = time.perf_counter()
        popen_kwargs: dict[str, Any] = {
            "stdout": asyncio.subprocess.PIPE,
            "stderr": asyncio.subprocess.PIPE,
            "start_new_session": True,
        }
        if sandbox_cmd.cwd is not None:
            popen_kwargs["cwd"] = str(sandbox_cmd.cwd)
        if sandbox_cmd.mode == "restricted_subprocess":
            popen_kwargs["env"] = sandbox_cmd.env
            popen_kwargs["preexec_fn"] = lambda: apply_posix_rlimits(env_config)
        else:
            # Minimal host env for bwrap/docker CLI itself; inner sandbox clears & rebuilds env.
            popen_kwargs["env"] = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")}

        proc = await asyncio.create_subprocess_exec(*sandbox_cmd.argv, **popen_kwargs)
        handle.process = proc

        async def _pump(stream_reader: asyncio.StreamReader | None, stream_name: str) -> None:
            if stream_reader is None:
                return
            while True:
                raw = await stream_reader.readline()
                if not raw:
                    break
                writer.emit(stream_name, raw.decode("utf-8", errors="replace").rstrip("\r\n"))

        pump_task = asyncio.gather(_pump(proc.stdout, "stdout"), _pump(proc.stderr, "stderr"))
        try:
            await asyncio.wait_for(proc.wait(), timeout=env_config.timeout_s)
            await asyncio.wait_for(pump_task, timeout=2.0)
        except asyncio.TimeoutError:
            timed_out = True
            writer.emit("stderr", f"[timeout] Experiment exceeded {env_config.timeout_s}s limit; terminating process group")
            _kill_process_group(proc, signal.SIGTERM)
            await asyncio.sleep(0.5)
            _kill_process_group(proc, signal.SIGKILL)
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except Exception:
                pass
            if not pump_task.done():
                pump_task.cancel()
            try:
                await pump_task
            except (asyncio.CancelledError, Exception):
                pass

        duration_ms = int((time.perf_counter() - started_perf) * 1000)

        if handle.cancel_requested:
            _finalize_cancelled(db, exp, run, writer, duration_ms=duration_ms)
            return

        if not timed_out and proc.returncode == 0:
            _finalize_success(db, exp, run, writer, work_dir, staged_hashes, duration_ms)
        else:
            _finalize_failure(
                db, exp, run, writer,
                exit_code=proc.returncode,
                duration_ms=duration_ms,
                timed_out=timed_out,
                setup_error=None,
                files=files,
                dataset_refs=[d.model_dump() for d in dataset_refs],
                dependencies=dependencies,
                params=params,
            )
    except Exception as exc:
        if writer is not None:
            writer.emit("stderr", f"[runner error] {exc}")
        run = db.get(ExperimentRun, run_id)
        exp = db.get(Experiment, experiment_id)
        if run is not None and exp is not None and run.status not in {"succeeded", "failed", "cancelled", "timed_out"}:
            run.status = "failed"
            run.finished_at = utcnow()
            run.error_report_json = json.dumps({"category": "setup_failed", "summary": str(exc)[:240], "explanation": str(exc)})
            exp.status = "failed"
            exp.updated_at = utcnow()
            db.commit()
    finally:
        handle.done = True
        if writer is not None:
            writer._broadcast("done", {"run_id": run_id})
        _ACTIVE_RUNS.pop(run_id, None)
        db.close()


def _finalize_cancelled(db, exp: Experiment, run: ExperimentRun, writer: _LogWriter, duration_ms: int = 0) -> None:
    writer.emit("stderr", "[cancelled] Run cancelled by researcher")
    run.status = "cancelled"
    run.exit_code = -15
    run.duration_ms = duration_ms
    run.finished_at = utcnow()
    exp.status = "cancelled"
    exp.updated_at = utcnow()
    db.commit()
    writer.broadcast_status("cancelled")


def _finalize_success(
    db,
    exp: Experiment,
    run: ExperimentRun,
    writer: _LogWriter,
    work_dir: Path,
    staged_hashes: dict[str, str],
    duration_ms: int,
) -> None:
    stdout_text = "\n".join(writer.stdout_lines)
    metrics, tables, summary = extract_metrics_and_tables(work_dir, stdout_text)
    artifacts = discover_artifacts(work_dir, staged_hashes)

    for art in artifacts:
        db.add(
            ExperimentArtifact(
                run_id=run.id,
                experiment_id=exp.id,
                name=art["name"],
                rel_path=art["rel_path"],
                kind=art["kind"],
                mime_type=art["mime_type"],
                size_bytes=art["size_bytes"],
                sha256=art["sha256"],
            )
        )

    result = ExperimentResult(
        run_id=run.id,
        experiment_id=exp.id,
        summary=summary,
        metrics_json=json.dumps(metrics),
        tables_json=json.dumps(tables),
    )
    db.add(result)
    db.flush()

    run.status = "succeeded"
    run.exit_code = 0
    run.duration_ms = duration_ms
    run.finished_at = utcnow()
    exp.status = "succeeded"
    exp.completed_at = run.finished_at
    exp.updated_at = utcnow()
    db.flush()

    sync_result_node(db, exp, run, result)
    db.commit()
    writer.broadcast_status("succeeded", {"duration_ms": duration_ms, "metrics": metrics})


def _finalize_failure(
    db,
    exp: Experiment,
    run: ExperimentRun,
    writer: _LogWriter,
    *,
    exit_code: int | None,
    duration_ms: int,
    timed_out: bool,
    setup_error: str | None,
    files: dict[str, str],
    dataset_refs: list[dict],
    dependencies: list[str],
    params: dict[str, Any],
) -> None:
    report, proposals = diagnose_failure(
        stderr_text="\n".join(writer.stderr_lines),
        stdout_text="\n".join(writer.stdout_lines),
        exit_code=exit_code,
        timed_out=timed_out,
        setup_error=setup_error,
        files=files,
        dataset_refs=dataset_refs,
        dependencies=dependencies,
        params=params,
        entry_command=run.command or exp.entry_command,
    )
    final_status = "timed_out" if timed_out else "failed"
    run.status = final_status
    run.exit_code = exit_code
    run.duration_ms = duration_ms
    run.finished_at = utcnow()
    run.error_report_json = json.dumps(report)
    exp.status = final_status
    exp.completed_at = run.finished_at
    exp.updated_at = utcnow()
    db.flush()

    for prop in proposals:
        db.add(
            ExperimentFix(
                experiment_id=exp.id,
                run_id=run.id,
                error_category=prop.error_category,
                explanation=prop.explanation,
                proposed_patch_json=json.dumps(prop.proposed_patch),
                safe_to_auto_apply=prop.safe_to_auto_apply,
                requires_approval=prop.requires_approval,
            )
        )
    db.flush()

    sync_error_node(db, exp, run, report)
    db.commit()
    writer.broadcast_status(final_status, {"error": report})
