"""Experiment setup: source resolution, isolated workdir staging, datasets, and venv caching."""

import asyncio
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.database import DATA_DIR
from app.experiments.safety import is_private_or_loopback_host
from app.experiments.schemas import DatasetRef, EnvConfig, validate_safe_rel_path
from app.models import Node, utcnow

MAX_DATASET_BYTES = 25 * 1024 * 1024  # 25 MB cap for CPU-friendly experiments


def experiments_root() -> Path:
    override = os.getenv("WEAVE_EXPERIMENTS_DIR", "").strip()
    root = Path(override) if override else (DATA_DIR / "experiments")
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def run_work_dir(experiment_id: str, run_id: str) -> Path:
    path = (experiments_root() / experiment_id / "runs" / run_id / "work").resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_log_file(experiment_id: str, run_id: str) -> Path:
    path = (experiments_root() / experiment_id / "runs" / run_id / "run.log").resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def env_cache_hash(dependencies: list[str], python_version: str = "") -> str:
    ver = python_version or f"{sys.version_info.major}.{sys.version_info.minor}"
    payload = json.dumps({"python": ver, "deps": sorted(d.strip() for d in dependencies if d.strip())})
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def venv_path_for(dependencies: list[str], python_version: str = "") -> Path | None:
    if not dependencies:
        return None
    digest = env_cache_hash(dependencies, python_version)
    return (experiments_root() / "_venvs" / digest).resolve()


def is_venv_cached(dependencies: list[str], python_version: str = "") -> bool:
    if not dependencies:
        return True
    vdir = venv_path_for(dependencies, python_version)
    return vdir is not None and (vdir / ".weave_ready").is_file() and (vdir / "bin" / "python").exists()


def resolve_source_context(db: Session, workspace_id: str, source_node_ids: list[str]) -> tuple[list[Node], list[dict]]:
    """Fetch and validate research nodes belonging to this workspace."""
    nodes: list[Node] = []
    context: list[dict] = []
    for node_id in source_node_ids:
        node = db.get(Node, node_id)
        if node is None or node.workspace_id != workspace_id:
            raise ValueError(f"Research source node {node_id!r} not found in this workspace")
        nodes.append(node)
        meta = {}
        try:
            meta = json.loads(node.meta) if node.meta else {}
        except json.JSONDecodeError:
            meta = {}
        context.append(
            {
                "id": node.id,
                "title": node.title,
                "url": node.url,
                "kind": node.kind,
                "category": node.category,
                "notes": node.notes or "",
                "preview": node.preview or "",
                "meta": meta,
                "excerpt": (node.content_text or "")[:4000],
            }
        )
    return nodes, context


def _safe_write(work_dir: Path, rel_path: str, content: str | bytes) -> Path:
    safe = validate_safe_rel_path(rel_path)
    target = (work_dir / safe).resolve()
    if work_dir.resolve() not in target.parents:
        raise ValueError(f"Unsafe target path outside work directory: {rel_path!r}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        target.write_bytes(content)
    else:
        target.write_text(content, encoding="utf-8")
    return target


async def ensure_venv(dependencies: list[str], env_config: EnvConfig, log_fn=None) -> tuple[Path | None, dict]:
    """Ensure an isolated virtualenv exists for the requested dependencies."""
    if not dependencies:
        return None, {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "packages": [],
            "cached": True,
        }

    vdir = venv_path_for(dependencies, env_config.python_version)
    assert vdir is not None
    ready_marker = vdir / ".weave_ready"
    pip_bin = vdir / "bin" / "pip"
    py_bin = vdir / "bin" / "python"

    if ready_marker.is_file() and py_bin.exists():
        if log_fn:
            log_fn("stdout", f"[setup] Reusing cached isolated environment {vdir.name}")
        frozen = _pip_freeze(pip_bin)
        return vdir, {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "venv": vdir.name,
            "packages": frozen,
            "cached": True,
        }

    if log_fn:
        log_fn("stdout", f"[setup] Creating isolated environment for: {', '.join(dependencies)}")

    def _create_and_install() -> tuple[int, str, str]:
        vdir.parent.mkdir(parents=True, exist_ok=True)
        res_venv = subprocess.run(
            [sys.executable, "-m", "venv", str(vdir)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if res_venv.returncode != 0:
            return res_venv.returncode, res_venv.stdout, res_venv.stderr
        res_pip = subprocess.run(
            [str(py_bin), "-m", "pip", "install", "--no-input", "--disable-pip-version-check", "--no-cache-dir", *dependencies],
            capture_output=True,
            text=True,
            timeout=180,
        )
        return res_pip.returncode, res_pip.stdout, res_pip.stderr

    code, out, err = await asyncio.to_thread(_create_and_install)
    if out and log_fn:
        for line in out.splitlines():
            log_fn("stdout", f"[pip] {line}")
    if err and log_fn:
        for line in err.splitlines():
            log_fn("stderr", f"[pip] {line}")
    if code != 0:
        raise RuntimeError(f"Dependency installation failed (exit {code}): {(err or out)[-600:]}")

    ready_marker.write_text(utcnow().isoformat(), encoding="utf-8")
    frozen = _pip_freeze(pip_bin)
    return vdir, {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "venv": vdir.name,
        "packages": frozen,
        "cached": False,
    }


def _pip_freeze(pip_bin: Path) -> list[str]:
    if not pip_bin.exists():
        return []
    try:
        res = subprocess.run([str(pip_bin), "freeze"], capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            return [line.strip() for line in res.stdout.splitlines() if line.strip()]
    except Exception:
        pass
    return []


async def stage_run_workspace(
    *,
    work_dir: Path,
    files: dict[str, str],
    params: dict[str, Any],
    dataset_refs: list[DatasetRef],
    source_context: list[dict],
    repo_url: str | None = None,
    log_fn=None,
) -> list[dict]:
    """Materialize repository, datasets, scripts, params, and research context in work_dir."""
    staged_datasets: list[dict] = []

    if repo_url:
        if log_fn:
            log_fn("stdout", f"[setup] Cloning repository {repo_url} (shallow)")
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        res = await asyncio.to_thread(
            subprocess.run,
            ["git", "clone", "--depth", "1", repo_url, str(work_dir)],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Failed to clone repository: {(res.stderr or res.stdout)[-400:]}")

    for rel_path, content in files.items():
        _safe_write(work_dir, rel_path, content)
    if log_fn and files:
        log_fn("stdout", f"[setup] Staged {len(files)} experiment file(s)")

    # Write parameters & linked source context for experiment code to read cleanly.
    (work_dir / ".weave_params.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
    (work_dir / ".weave_sources.json").write_text(json.dumps(source_context, indent=2), encoding="utf-8")

    # Stage datasets under data/ (or user-specified relative target_path)
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": "WeaveExperiment/1.0"}) as client:
        for ds in dataset_refs:
            rel = ds.target_path or f"data/{Path(ds.name).name}"
            if ds.inline_content is not None:
                raw = ds.inline_content.encode("utf-8")
                target = _safe_write(work_dir, rel, raw)
                digest = hashlib.sha256(raw).hexdigest()
                staged_datasets.append({"name": ds.name, "path": rel, "bytes": len(raw), "sha256": digest})
                if log_fn:
                    log_fn("stdout", f"[setup] Staged inline dataset '{ds.name}' -> {rel} ({len(raw)} bytes)")
            elif ds.url:
                from urllib.parse import urlparse

                host = urlparse(ds.url).hostname or ""
                if is_private_or_loopback_host(host):
                    raise ValueError(f"Blocked private/loopback dataset URL: {ds.url}")
                if log_fn:
                    log_fn("stdout", f"[setup] Fetching dataset '{ds.name}' from {ds.url}")
                res = await client.get(ds.url)
                res.raise_for_status()
                if len(res.content) > MAX_DATASET_BYTES:
                    raise ValueError(f"Dataset '{ds.name}' exceeds {MAX_DATASET_BYTES} bytes limit")
                target = _safe_write(work_dir, rel, res.content)
                digest = hashlib.sha256(res.content).hexdigest()
                staged_datasets.append(
                    {"name": ds.name, "path": rel, "bytes": target.stat().st_size, "sha256": digest, "url": ds.url}
                )

    return staged_datasets

