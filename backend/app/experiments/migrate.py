"""Standalone idempotent database migration for the Experiment Reproduction Engine.

Creates experiment tables and reconciles any missing columns on existing SQLite
databases without altering app/database.py or app/models.py.
"""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import database
from app.experiments.models import (
    Experiment,
    ExperimentArtifact,
    ExperimentFix,
    ExperimentResult,
    ExperimentRun,
)

EXPERIMENT_TABLES = [
    Experiment.__table__,
    ExperimentRun.__table__,
    ExperimentResult.__table__,
    ExperimentArtifact.__table__,
    ExperimentFix.__table__,
]

_MIGRATED_ENGINES: set[int] = set()


def reset_migration_cache() -> None:
    """Clear the cached engine-id set (useful in tests when rebinding DATABASE_URL)."""
    _MIGRATED_ENGINES.clear()


def ensure_experiment_tables(bind: Engine | Session | None = None) -> None:
    """Create experiment tables if absent and add any missing additive columns."""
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
    missing_tables = [table for table in EXPERIMENT_TABLES if table.name not in existing]
    if engine_key in _MIGRATED_ENGINES and not missing_tables:
        return

    from app.database import Base

    Base.metadata.create_all(bind=engine, tables=EXPERIMENT_TABLES)

    # Additive column guard for databases created with an older experiment schema.
    wanted = {
        "experiments": {
            "parent_experiment_id": "VARCHAR(32)",
            "graph_node_id": "VARCHAR(32)",
            "completed_at": "DATETIME",
        },
        "experiment_runs": {
            "parent_run_id": "VARCHAR(32)",
            "safety_report_json": "TEXT DEFAULT '{}'",
            "approval_required": "BOOLEAN DEFAULT 0",
            "approval_reason": "TEXT DEFAULT ''",
            "approved_by": "VARCHAR(120)",
            "approved_at": "DATETIME",
            "error_graph_node_id": "VARCHAR(32)",
        },
        "experiment_fixes": {
            "requires_approval": "BOOLEAN DEFAULT 1",
            "graph_node_id": "VARCHAR(32)",
        },
    }
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table_name, columns in wanted.items():
            if table_name not in inspector.get_table_names():
                continue
            present = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, ddl in columns.items():
                if col_name not in present:
                    connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {ddl}"))

    _MIGRATED_ENGINES.add(engine_key)

