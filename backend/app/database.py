import os
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_URL = f"sqlite:///{(DATA_DIR / 'research.db').as_posix()}"

engine = None
SessionLocal = None


class Base(DeclarativeBase):
    pass


def _sqlite_dir(url: str) -> None:
    if not url.startswith("sqlite:///") or ":memory:" in url:
        return
    raw = url[len("sqlite:///") :]
    if raw.startswith("./"):
        Path(raw).parent.mkdir(parents=True, exist_ok=True)
        return
    path = Path(raw)
    if path.parent != Path("."):
        path.parent.mkdir(parents=True, exist_ok=True)


def init_db(url: str | None = None) -> None:
    global engine, SessionLocal
    url = url or os.getenv("DATABASE_URL", DEFAULT_URL)
    _sqlite_dir(url)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _fk(dbapi_conn, _record):  # noqa: ANN001
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    from app import models  # noqa: F401

    Base.metadata.create_all(engine)
    _ensure_ai_columns()


def session():
    if SessionLocal is None:
        init_db()
    return SessionLocal()


def _ensure_ai_columns() -> None:
    """Add nullable AI columns on databases created before this layer."""
    if engine is None:
        return
    wanted = {
        "workspaces": {
            "ai_excluded": "BOOLEAN DEFAULT 0",
            "ai_block_domains": "TEXT DEFAULT '[]'",
        },
        "nodes": {
            "content_text": "TEXT",
            "content_hash": "VARCHAR(64)",
            "analysis": "TEXT",
            "relevance": "TEXT",
            "quotes": "TEXT",
            "kind": "VARCHAR(16) DEFAULT 'webpage'",
            "meta": "TEXT",
            "ai_status": "VARCHAR(16) DEFAULT 'none'",
            "ai_error": "TEXT",
        },
        "reports": {"sources": "TEXT"},
        "edges": {
            "origin": "VARCHAR(16) DEFAULT 'user'",
            "status": "VARCHAR(16) DEFAULT 'active'",
            "reason": "TEXT",
            "score": "FLOAT",
        },
        "groups": {
            "origin": "VARCHAR(16) DEFAULT 'user'",
            "status": "VARCHAR(16) DEFAULT 'active'",
            "member_ids": "TEXT DEFAULT '[]'",
            "bg_enabled": "BOOLEAN DEFAULT 0",
            "bg_topic": "VARCHAR(200) DEFAULT ''",
            "bg_image": "TEXT",
            "bg_credit": "TEXT",
        },
    }
    inspector = inspect(engine)
    with engine.begin() as connection:
        for table, columns in wanted.items():
            if table not in inspector.get_table_names():
                continue
            present = {column["name"] for column in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in present:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def get_db():
    if SessionLocal is None:
        init_db()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
