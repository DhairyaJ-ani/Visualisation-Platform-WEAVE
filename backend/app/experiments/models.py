"""SQLAlchemy models for the Experiment Reproduction Engine.

All tables live in the shared SQLite database via app.database.Base without modifying
shared core/graph models (Workspace, Node, Edge, Group).
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models import short_id, utcnow


class Experiment(Base):
    """A reproducible experiment specification linked to workspace research sources."""

    __tablename__ = "experiments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    parent_experiment_id: Mapped[str | None] = mapped_column(
        ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(32), default="custom")
    source_node_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    dataset_refs_json: Mapped[str] = mapped_column(Text, default="[]")
    files_json: Mapped[str] = mapped_column(Text, default="{}")
    entry_command: Mapped[str] = mapped_column(String(500), default="python main.py")
    env_config_json: Mapped[str] = mapped_column(Text, default="{}")
    dependencies_json: Mapped[str] = mapped_column(Text, default="[]")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(32), default="draft")
    graph_node_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    runs: Mapped[list["ExperimentRun"]] = relationship(
        back_populates="experiment",
        cascade="all, delete-orphan",
        order_by="ExperimentRun.run_number.asc()",
    )


class ExperimentRun(Base):
    """A single execution attempt of an experiment with its own sandbox, logs, and outcome."""

    __tablename__ = "experiment_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    parent_run_id: Mapped[str | None] = mapped_column(
        ForeignKey("experiment_runs.id", ondelete="SET NULL"), nullable=True
    )
    run_number: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(32), default="queued")
    sandbox_mode: Mapped[str] = mapped_column(String(32), default="bwrap")
    isolation_details_json: Mapped[str] = mapped_column(Text, default="{}")
    command: Mapped[str] = mapped_column(String(500), default="")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    env_snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    safety_report_json: Mapped[str] = mapped_column(Text, default="{}")
    approval_required: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_reason: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    work_dir: Mapped[str] = mapped_column(Text, default="")
    log_path: Mapped[str] = mapped_column(Text, default="")
    error_report_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_graph_node_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    experiment: Mapped[Experiment] = relationship(back_populates="runs")
    artifacts: Mapped[list["ExperimentArtifact"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    result: Mapped["ExperimentResult | None"] = relationship(
        back_populates="run", cascade="all, delete-orphan", uselist=False
    )
    fixes: Mapped[list["ExperimentFix"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ExperimentResult(Base):
    """Structured metrics and summary persisted from a completed experiment run."""

    __tablename__ = "experiment_results"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("experiment_runs.id", ondelete="CASCADE"), unique=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    tables_json: Mapped[str] = mapped_column(Text, default="[]")
    graph_node_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[ExperimentRun] = relationship(back_populates="result")


class ExperimentArtifact(Base):
    """Files generated by an experiment run (plots, CSVs, JSON outputs, models)."""

    __tablename__ = "experiment_artifacts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("experiment_runs.id", ondelete="CASCADE"), index=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(260))
    rel_path: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(32), default="file")
    mime_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[ExperimentRun] = relationship(back_populates="artifacts")


class ExperimentFix(Base):
    """Proposed or applied recovery fix linked to a failed run."""

    __tablename__ = "experiment_fixes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("experiment_runs.id", ondelete="CASCADE"), index=True)
    error_category: Mapped[str] = mapped_column(String(64))
    explanation: Mapped[str] = mapped_column(Text, default="")
    proposed_patch_json: Mapped[str] = mapped_column(Text, default="{}")
    safe_to_auto_apply: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resulting_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    graph_node_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[ExperimentRun] = relationship(back_populates="fixes")

