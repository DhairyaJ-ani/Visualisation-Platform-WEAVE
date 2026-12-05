"""Sync experiments, results, errors, and fixes into Weave's existing research graph.

Uses ONLY existing Node, Edge, and app.services helpers without altering the shared graph schema.
"""

import json
from typing import Any

from sqlalchemy.orm import Session

from app.experiments.models import Experiment, ExperimentFix, ExperimentResult, ExperimentRun
from app.models import Edge, Node, Workspace, utcnow
from app.services import log_event, new_id, next_position, touch


def _ensure_edge(
    db: Session,
    workspace_id: str,
    source_id: str,
    target_id: str,
    relation: str,
    label: str,
) -> Edge | None:
    if source_id == target_id:
        return None
    existing = (
        db.query(Edge)
        .filter(
            Edge.workspace_id == workspace_id,
            Edge.source_id == source_id,
            Edge.target_id == target_id,
        )
        .first()
    )
    if existing is not None:
        return existing
    edge = Edge(
        id=new_id(),
        workspace_id=workspace_id,
        source_id=source_id,
        target_id=target_id,
        relation=relation,
        label=label[:160],
        origin="user",
        status="active",
    )
    db.add(edge)
    return edge


def _create_graph_node(
    db: Session,
    workspace: Workspace,
    *,
    title: str,
    url: str,
    kind: str,
    category: str,
    tags: list[str],
    preview: str,
    notes: str,
    meta: dict[str, Any],
    anchor_node_id: str | None = None,
) -> Node:
    count = db.query(Node).filter(Node.workspace_id == workspace.id).count()
    x, y = next_position(count)
    if anchor_node_id:
        anchor = db.get(Node, anchor_node_id)
        if anchor is not None and anchor.workspace_id == workspace.id:
            x, y = anchor.x + 300, anchor.y + 80
    node = Node(
        id=new_id(),
        workspace_id=workspace.id,
        title=title[:300],
        url=url,
        domain="weave.local",
        preview=preview[:500],
        category=category,
        tags_json=json.dumps(tags),
        notes=notes[:8000],
        kind=kind[:16],
        meta=json.dumps(meta),
        x=x,
        y=y,
    )
    db.add(node)
    db.flush()
    return node


def sync_experiment_node(db: Session, exp: Experiment, source_node_ids: list[str]) -> Node | None:
    workspace = db.get(Workspace, exp.workspace_id)
    if workspace is None:
        return None
    if exp.graph_node_id:
        existing = db.get(Node, exp.graph_node_id)
        if existing is not None:
            return existing

    anchor = source_node_ids[0] if source_node_ids else None
    if anchor is None and exp.parent_experiment_id:
        parent = db.get(Experiment, exp.parent_experiment_id)
        if parent and parent.graph_node_id:
            anchor = parent.graph_node_id

    node = _create_graph_node(
        db,
        workspace,
        title=exp.title,
        url=f"https://weave.local/workspaces/{workspace.id}/experiments/{exp.id}",
        kind="experiment",
        category="documentation",
        tags=["experiment", exp.source_type],
        preview=exp.description or f"Command: {exp.entry_command}",
        notes=f"Entry: {exp.entry_command}\nParams: {exp.params_json}",
        meta={"experiment_id": exp.id, "status": exp.status, "source_type": exp.source_type, "parent_experiment_id": exp.parent_experiment_id},
        anchor_node_id=anchor,
    )
    exp.graph_node_id = node.id

    for src_id in source_node_ids:
        src = db.get(Node, src_id)
        if src is not None and src.workspace_id == workspace.id:
            _ensure_edge(db, workspace.id, src.id, node.id, "reference", "reproduces")

    if exp.parent_experiment_id:
        parent = db.get(Experiment, exp.parent_experiment_id)
        if parent is not None and parent.graph_node_id:
            _ensure_edge(db, workspace.id, node.id, parent.graph_node_id, "related", "what-if rerun of")

    log_event(db, workspace, "experiment_created", {"experiment_id": exp.id, "title": exp.title})
    touch(workspace)
    return node


def _update_experiment_node_status(db: Session, exp: Experiment) -> None:
    if not exp.graph_node_id:
        return
    node = db.get(Node, exp.graph_node_id)
    if node is None:
        return
    meta = json.loads(node.meta) if node.meta else {}
    meta["status"] = exp.status
    node.meta = json.dumps(meta)
    node.updated_at = utcnow()


def sync_result_node(db: Session, exp: Experiment, run: ExperimentRun, result: ExperimentResult) -> Node | None:
    workspace = db.get(Workspace, exp.workspace_id)
    if workspace is None:
        return None
    _update_experiment_node_status(db, exp)
    metrics = json.loads(result.metrics_json or "{}")
    node = _create_graph_node(
        db,
        workspace,
        title=f"Result: {exp.title} (#{run.run_number})",
        url=f"https://weave.local/workspaces/{workspace.id}/experiments/{exp.id}/runs/{run.id}/results",
        kind="result",
        category="important",
        tags=["result", "experiment"],
        preview=result.summary,
        notes=json.dumps(metrics, indent=2) if metrics else result.summary,
        meta={"experiment_id": exp.id, "run_id": run.id, "run_number": run.run_number, "metrics": metrics},
        anchor_node_id=exp.graph_node_id,
    )
    result.graph_node_id = node.id
    if exp.graph_node_id:
        _ensure_edge(db, workspace.id, exp.graph_node_id, node.id, "supports", "produced result")
    log_event(db, workspace, "experiment_succeeded", {"experiment_id": exp.id, "run_id": run.id, "title": exp.title})
    touch(workspace)
    return node


def sync_error_node(db: Session, exp: Experiment, run: ExperimentRun, report: dict[str, Any]) -> Node | None:
    workspace = db.get(Workspace, exp.workspace_id)
    if workspace is None:
        return None
    _update_experiment_node_status(db, exp)
    category = str(report.get("category") or "runtime_exception")
    summary = str(report.get("summary") or "Experiment run failed")
    node = _create_graph_node(
        db,
        workspace,
        title=f"Error ({category}): {exp.title} (#{run.run_number})",
        url=f"https://weave.local/workspaces/{workspace.id}/experiments/{exp.id}/runs/{run.id}/debug",
        kind="error",
        category="question",
        tags=["error", "experiment", category],
        preview=summary,
        notes=str(report.get("explanation") or summary),
        meta={"experiment_id": exp.id, "run_id": run.id, "run_number": run.run_number, "error": report},
        anchor_node_id=exp.graph_node_id,
    )
    run.error_graph_node_id = node.id
    if exp.graph_node_id:
        _ensure_edge(db, workspace.id, exp.graph_node_id, node.id, "related", "encountered error")
    log_event(db, workspace, "experiment_failed", {"experiment_id": exp.id, "run_id": run.id, "category": category})
    touch(workspace)
    return node


def sync_fix_node(
    db: Session,
    exp: Experiment,
    failed_run: ExperimentRun,
    fix: ExperimentFix,
    new_run: ExperimentRun,
) -> Node | None:
    workspace = db.get(Workspace, exp.workspace_id)
    if workspace is None:
        return None
    node = _create_graph_node(
        db,
        workspace,
        title=f"Fix ({fix.error_category}): {exp.title}",
        url=f"https://weave.local/workspaces/{workspace.id}/experiments/{exp.id}/fixes/{fix.id}",
        kind="fix",
        category="documentation",
        tags=["fix", "experiment", fix.error_category],
        preview=fix.explanation,
        notes=f"Applied patch:\n{fix.proposed_patch_json}",
        meta={"experiment_id": exp.id, "fix_id": fix.id, "failed_run_id": failed_run.id, "resulting_run_id": new_run.id},
        anchor_node_id=failed_run.error_graph_node_id or exp.graph_node_id,
    )
    fix.graph_node_id = node.id
    if failed_run.error_graph_node_id:
        _ensure_edge(db, workspace.id, failed_run.error_graph_node_id, node.id, "supports", "fixed by")
    if exp.graph_node_id:
        _ensure_edge(db, workspace.id, node.id, exp.graph_node_id, "related", "applied to rerun")
    log_event(db, workspace, "experiment_fix_applied", {"experiment_id": exp.id, "fix_id": fix.id, "run_id": new_run.id})
    touch(workspace)
    return node

