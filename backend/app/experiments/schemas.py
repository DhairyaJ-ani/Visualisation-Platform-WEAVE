"""Pydantic schemas defining the Experiment Engine API & service contracts."""

from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

SourceType = Literal["paper", "question", "note", "dataset", "repository", "custom"]
RunStatus = Literal[
    "draft",
    "awaiting_approval",
    "queued",
    "preparing",
    "running",
    "succeeded",
    "failed",
    "cancelled",
    "timed_out",
]


def validate_safe_rel_path(path: str) -> str:
    """Validate that a file path stays strictly relative inside the sandbox work dir."""
    cleaned = (path or "").replace("\\", "/").strip()
    if not cleaned or cleaned.startswith("/") or ":" in cleaned.split("/")[0]:
        raise ValueError(f"Path must be relative: {path!r}")
    parts = [part for part in cleaned.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise ValueError(f"Invalid path traversal segment in {path!r}")
    if any(part.startswith(".weave_") for part in parts):
        raise ValueError(f"Reserved internal filename in {path!r}")
    return "/".join(parts)


class DatasetRef(BaseModel):
    """Dataset reference to stage inside /work/data/ before running."""

    name: str = Field(min_length=1, max_length=160)
    url: str | None = None
    inline_content: str | None = None
    format: str = "csv"
    target_path: str | None = None
    description: str = ""

    @field_validator("url")
    @classmethod
    def check_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Dataset URL must use http or https")
        return value.strip()

    @field_validator("target_path")
    @classmethod
    def check_target(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return validate_safe_rel_path(value)


class EnvConfig(BaseModel):
    """Execution environment & resource limits."""

    python_version: str = "3"
    timeout_s: float = Field(default=60.0, ge=0.5, le=600.0)
    memory_mb: int = Field(default=1024, ge=128, le=4096)
    cpu_seconds: int = Field(default=60, ge=1, le=600)
    max_file_mb: int = Field(default=50, ge=1, le=200)
    allow_network: bool = False
    sandbox: Literal["auto", "bwrap", "docker", "restricted_subprocess"] = "auto"
    env_vars: dict[str, str] = Field(default_factory=dict)

    @field_validator("env_vars")
    @classmethod
    def check_env_vars(cls, value: dict[str, str]) -> dict[str, str]:
        blocked = {"PATH", "LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONPATH", "HOME"}
        cleaned: dict[str, str] = {}
        for k, v in value.items():
            key = k.strip()
            if not key or key.upper() in blocked or "=" in key:
                raise ValueError(f"Forbidden environment variable name: {k!r}")
            cleaned[key] = str(v)[:2000]
        return cleaned


class ExperimentCreate(BaseModel):
    """Request payload to create a new reproducible experiment."""

    workspace_id: str = Field(min_length=1, max_length=32)
    title: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=4000)
    source_type: SourceType = "custom"
    source_node_ids: list[str] = Field(default_factory=list)
    dataset_refs: list[DatasetRef] = Field(default_factory=list)
    files: dict[str, str] = Field(default_factory=dict)
    entry_command: str = Field(default="python main.py", min_length=1, max_length=500)
    env_config: EnvConfig = Field(default_factory=EnvConfig)
    dependencies: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    repo_url: str | None = None

    @field_validator("files")
    @classmethod
    def check_files(cls, value: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for rel_path, content in value.items():
            safe = validate_safe_rel_path(rel_path)
            if len(content) > 250_000:
                raise ValueError(f"File {safe!r} exceeds 250 KB limit")
            cleaned[safe] = content
        return cleaned

    @field_validator("dependencies")
    @classmethod
    def check_deps(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for item in value:
            dep = item.strip()
            if not dep:
                continue
            if any(ch in dep for ch in (";", "&", "|", "`", "$", "\n", "\r")):
                raise ValueError(f"Invalid dependency specification: {dep!r}")
            if dep.startswith("-"):
                raise ValueError(f"Pip flags are not allowed in dependencies: {dep!r}")
            out.append(dep[:120])
        return out

    @field_validator("repo_url")
    @classmethod
    def check_repo_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("repo_url must be http or https")
        return value.strip()


class RunRequest(BaseModel):
    """Request payload to start (or approve and start) an experiment run."""

    approved: bool = False
    approved_by: str = "researcher"
    allow_network: bool | None = None
    timeout_s: float | None = Field(default=None, ge=0.5, le=600.0)
    params_override: dict[str, Any] | None = None
    sync: bool = False


class CancelRequest(BaseModel):
    """Optional run_id when cancelling an active run."""

    run_id: str | None = None


class RerunRequest(BaseModel):
    """Create a what-if rerun experiment without mutating the original experiment."""

    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    params: dict[str, Any] | None = None
    files: dict[str, str] | None = None
    dependencies: list[str] | None = None
    env_config: dict[str, Any] | None = None
    entry_command: str | None = Field(default=None, min_length=1, max_length=500)
    auto_run: bool = False
    approved: bool = False
    sync: bool = False

    @field_validator("files")
    @classmethod
    def check_files(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        return ExperimentCreate.check_files(value)

    @field_validator("dependencies")
    @classmethod
    def check_deps(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return ExperimentCreate.check_deps(value)


class FixPatch(BaseModel):
    """Explicit patch payload for manual recovery."""

    dependencies: list[str] | None = None
    params: dict[str, Any] | None = None
    env_config: dict[str, Any] | None = None
    files: dict[str, str] | None = None
    entry_command: str | None = None


class RecoverRequest(BaseModel):
    """Apply a proposed fix (or explicit patch) and execute a recovery run."""

    fix_id: str | None = None
    patch: FixPatch | None = None
    approved: bool = False
    approved_by: str = "researcher"
    sync: bool = False

