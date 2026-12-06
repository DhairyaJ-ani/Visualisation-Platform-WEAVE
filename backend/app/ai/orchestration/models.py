"""SQLAlchemy models for the AI Agent Orchestration System and Research Memory.

All tables live in the shared SQLite database via app.database.Base without modifying
shared core/graph models (Workspace, Node, Edge, Group) or experiment tables.
"""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models import short_id, utcnow


class AgentTask(Base):
    """Persistent research task managed by the central Research Orchestrator."""

    __tablename__ = "agent_tasks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    request: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    current_step_index: Mapped[int] = mapped_column(Integer, default=0)
    assigned_agents_json: Mapped[str] = mapped_column(Text, default="[]")
    plan_json: Mapped[str] = mapped_column(Text, default="{}")
    context_json: Mapped[str] = mapped_column(Text, default="{}")
    pending_approval_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    steps: Mapped[list["AgentTaskStep"]] = relationship(
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="AgentTaskStep.step_index.asc()",
    )


class AgentTaskStep(Base):
    """Individual specialist agent assignment and execution record within an AgentTask."""

    __tablename__ = "agent_task_steps"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"), index=True)
    step_index: Mapped[int] = mapped_column(Integer, default=0)
    agent_name: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="pending")
    requires_approval: Mapped[bool] = mapped_column(Integer, default=0)
    input_json: Mapped[str] = mapped_column(Text, default="{}")
    output_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    task: Mapped["AgentTask"] = relationship(back_populates="steps")


class AgentActivity(Base):
    """Persistent activity and transparency event log for all agent operations."""

    __tablename__ = "agent_activity"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    task_id: Mapped[str | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=True, index=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    agent_name: Mapped[str] = mapped_column(String(64), default="orchestrator", index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(32), default="info")
    message: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ResearchMemory(Base):
    """Persistent, searchable research memory distinguishing verified results from AI suggestions."""

    __tablename__ = "research_memory"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=short_id)
    workspace_id: Mapped[str | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    task_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    experiment_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    memory_type: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(240))
    content: Mapped[str] = mapped_column(Text)
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    verification_status: Mapped[str] = mapped_column(String(32), default="ai_suggestion", index=True)
    source_agent: Mapped[str] = mapped_column(String(64), default="orchestrator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AgentPerformance(Base):
    """Per-agent execution and human-feedback performance metrics."""

    __tablename__ = "agent_performance"

    agent_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    tasks_completed: Mapped[int] = mapped_column(Integer, default=0)
    tasks_failed: Mapped[int] = mapped_column(Integer, default=0)
    successful_outcomes: Mapped[int] = mapped_column(Integer, default=0)
    approvals_count: Mapped[int] = mapped_column(Integer, default=0)
    rejections_count: Mapped[int] = mapped_column(Integer, default=0)
    total_execution_ms: Mapped[int] = mapped_column(Integer, default=0)
    avg_execution_ms: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
