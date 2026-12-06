"""Pydantic schemas for the Agent Orchestration & Research Memory API."""

from typing import Any

from pydantic import BaseModel, Field, model_validator


class TaskCreate(BaseModel):
    workspace_id: str = Field(min_length=1)
    request: str = Field(min_length=1, max_length=4000)
    node_ids: list[str] | None = None
    conversation_id: str | None = None
    auto_start: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _accept_request_aliases(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data.get("request"):
            for alias in ("goal", "prompt", "message", "title", "task"):
                if data.get(alias):
                    data = {**data, "request": data[alias]}
                    break
        return data


class TaskApprove(BaseModel):
    approved_by: str = "researcher"
    notes: str = ""
    params_override: dict[str, Any] | None = None
    sync: bool = True


class TaskReject(BaseModel):
    rejected_by: str = "researcher"
    reason: str = ""
    redirect_instructions: str | None = None


class TaskRedirect(BaseModel):
    instructions: str = Field(min_length=1, max_length=4000)
    resume: bool = True


class TaskResume(BaseModel):
    instructions: str | None = None


class MemoryCreate(BaseModel):
    workspace_id: str | None = None
    task_id: str | None = None
    experiment_id: str | None = None
    memory_type: str = Field(
        default="researcher_feedback",
        pattern="^(experiment_config|error|fix|dataset|research_direction|task_outcome|researcher_feedback)$",
    )
    title: str = Field(min_length=1, max_length=240)
    content: str = Field(min_length=1, max_length=8000)
    tags: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    verification_status: str = Field(default="verified", pattern="^(verified|ai_suggestion|unverified)$")
    source_agent: str = "researcher"
