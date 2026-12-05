"""Result extraction, artifact indexing, and run-to-run comparison."""

import csv
import hashlib
import json
import mimetypes
import re
from pathlib import Path
from typing import Any

_WEAVE_METRIC_JSON_RE = re.compile(r"^WEAVE_METRIC:\s*(\{.*\})\s*$")
_METRIC_KV_RE = re.compile(r"^METRIC\s+([A-Za-z0-9_.-]+)\s*=\s*(-?\d+(?:\.\d+)?)\s*$")

ARTIFACT_EXTENSIONS = {".png", ".svg", ".jpg", ".jpeg", ".csv", ".tsv", ".json", ".txt", ".md", ".html"}


def _artifact_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in {".png", ".svg", ".jpg", ".jpeg"}:
        return "plot"
    if ext in {".csv", ".tsv"}:
        return "table"
    if path.name in {"metrics.json", "results.json"}:
        return "metrics"
    if ext == ".json":
        return "data"
    return "file"


def extract_metrics_and_tables(work_dir: Path, stdout_text: str) -> tuple[dict[str, Any], list[dict], str]:
    """Extract structured metrics and tables from result files and stdout markers."""
    metrics: dict[str, Any] = {}
    tables: list[dict] = []
    summary = ""

    for candidate in ("metrics.json", "results.json"):
        target = work_dir / candidate
        if target.is_file():
            try:
                data = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    if isinstance(data.get("metrics"), dict):
                        metrics.update(data["metrics"])
                    else:
                        for k, v in data.items():
                            if k not in {"tables", "summary"} and isinstance(v, (int, float, str, bool)):
                                metrics[k] = v
                    if isinstance(data.get("tables"), list):
                        tables.extend(t for t in data["tables"] if isinstance(t, dict))
                    if isinstance(data.get("summary"), str):
                        summary = data["summary"]
            except (OSError, json.JSONDecodeError):
                pass

    for line in stdout_text.splitlines():
        stripped = line.strip()
        m_json = _WEAVE_METRIC_JSON_RE.match(stripped)
        if m_json:
            try:
                parsed = json.loads(m_json.group(1))
                if isinstance(parsed, dict):
                    metrics.update(parsed)
            except json.JSONDecodeError:
                pass
            continue
        m_kv = _METRIC_KV_RE.match(stripped)
        if m_kv:
            key, raw_val = m_kv.group(1), m_kv.group(2)
            metrics[key] = float(raw_val) if "." in raw_val else int(raw_val)

    # Parse small generated CSV files as preview tables
    for csv_path in sorted(work_dir.rglob("*.csv")):
        rel = csv_path.relative_to(work_dir).as_posix()
        if rel.startswith("data/") or csv_path.stat().st_size > 50_000:
            continue
        try:
            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                reader = list(csv.reader(handle))
            if len(reader) >= 2:
                tables.append({"name": rel, "columns": reader[0], "rows": reader[1:25]})
        except Exception:
            pass

    if not summary:
        if metrics:
            preview_pairs = ", ".join(f"{k}={v}" for k, v in list(metrics.items())[:6])
            summary = f"Completed with metrics: {preview_pairs}"
        else:
            summary = "Experiment finished with exit code 0."

    return metrics, tables, summary


def discover_artifacts(work_dir: Path, staged_hashes: dict[str, str]) -> list[dict]:
    """Discover generated output files in work_dir, skipping internal files and unchanged inputs."""
    found: list[dict] = []
    for path in sorted(work_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(work_dir).as_posix()
        parts = rel.split("/")
        if any(p.startswith(".weave_") or p == "__pycache__" or p.startswith(".") for p in parts):
            continue
        if path.suffix.lower() not in ARTIFACT_EXTENSIONS:
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if staged_hashes.get(rel) == digest:
            continue
        mime, _ = mimetypes.guess_type(path.name)
        found.append(
            {
                "name": path.name,
                "rel_path": rel,
                "kind": _artifact_kind(path),
                "mime_type": mime or "application/octet-stream",
                "size_bytes": len(raw),
                "sha256": digest,
            }
        )
    return found


def compare_run_data(
    *,
    base_title: str,
    base_params: dict[str, Any],
    base_metrics: dict[str, Any],
    base_status: str,
    base_duration_ms: int | None,
    other_title: str,
    other_params: dict[str, Any],
    other_metrics: dict[str, Any],
    other_status: str,
    other_duration_ms: int | None,
) -> dict[str, Any]:
    """Compute parameter diffs and metric deltas between a parent experiment and a what-if rerun."""
    all_param_keys = sorted(set(base_params) | set(other_params))
    param_diffs = []
    for key in all_param_keys:
        if base_params.get(key) != other_params.get(key):
            param_diffs.append({"param": key, "original": base_params.get(key), "rerun": other_params.get(key)})

    all_metric_keys = sorted(set(base_metrics) | set(other_metrics))
    metric_diffs = []
    for key in all_metric_keys:
        v1 = base_metrics.get(key)
        v2 = other_metrics.get(key)
        delta = None
        pct_change = None
        if isinstance(v1, (int, float)) and not isinstance(v1, bool) and isinstance(v2, (int, float)) and not isinstance(v2, bool):
            delta = round(v2 - v1, 6)
            if v1 != 0:
                pct_change = round(((v2 - v1) / abs(v1)) * 100.0, 2)
        metric_diffs.append({"metric": key, "original": v1, "rerun": v2, "delta": delta, "pct_change": pct_change})

    return {
        "original": {"title": base_title, "status": base_status, "duration_ms": base_duration_ms, "params": base_params, "metrics": base_metrics},
        "rerun": {"title": other_title, "status": other_status, "duration_ms": other_duration_ms, "params": other_params, "metrics": other_metrics},
        "param_diffs": param_diffs,
        "metric_diffs": metric_diffs,
    }

