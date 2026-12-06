"""Standalone idempotent database migration for Agent Orchestration & Research Memory."""

from sqlalchemy import inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import database
from app.ai.orchestration.models import (
    AgentActivity,
    AgentPerformance,
    AgentTask,
    AgentTaskStep,
    ResearchMemory,
)

AGENT_TABLES = [
    AgentTask.__table__,
    AgentTaskStep.__table__,
    AgentActivity.__table__,
    ResearchMemory.__table__,
    AgentPerformance.__table__,
]

_MIGRATED_ENGINES: set[int] = set()


def reset_agent_migration_cache() -> None:
    """Clear the cached engine-id set (useful in tests when rebinding DATABASE_URL)."""
    _MIGRATED_ENGINES.clear()


def ensure_agent_tables(bind: Engine | Session | None = None) -> None:
    """Create orchestration & memory tables if absent."""
    engine: Engine | None = None
    if isinstance(bind, Session):
        engine = bind.get_bind()
    elif isinstance(bind, Engine):
        engine = bind
    else:
        if database.engine is None:
            database.init_db()
        engine = database.engine

    if engine is None:
        return

    engine_key = id(engine)
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    missing = [table for table in AGENT_TABLES if table.name not in existing]
    if engine_key in _MIGRATED_ENGINES and not missing:
        return

    from app.database import Base

    Base.metadata.create_all(bind=engine, tables=AGENT_TABLES)
    _MIGRATED_ENGINES.add(engine_key)
