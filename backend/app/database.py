from datetime import datetime, timezone
import os
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, declarative_base
from app.config import settings

# Resolve default SQLite path relative to backend/ so CWD never creates stray DB files
_db_url = settings.DATABASE_URL
if _db_url == "sqlite:///./grievease.db":
    _backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    _db_path = os.path.join(_backend_dir, "grievease.db").replace("\\", "/")
    _db_url = f"sqlite:///{_db_path}"

connect_args = {}
if _db_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(
    _db_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    pool_recycle=300,
)

if _db_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """Dependency injector — yields a DB session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _parse_iso_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def ensure_schema_migrations(target_engine=engine) -> dict:
    """
    Non-destructively add new lifecycle/statistics columns to existing SQLite databases
    while preserving the 4-table schema and all existing rows.
    """
    added_columns = []
    if not str(target_engine.url).startswith("sqlite"):
        return {"added_columns": added_columns}

    required_cols = {
        "is_reopened": "BOOLEAN NOT NULL DEFAULT 0",
        "reopen_count": "INTEGER NOT NULL DEFAULT 0",
        "reopened_at": "DATETIME",
        "resolution_time_seconds": "INTEGER",
    }

    with target_engine.begin() as conn:
        table_exists = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='complaints'")
        ).fetchone()
        if not table_exists:
            return {"added_columns": added_columns}

        existing_cols = {
            row[1] for row in conn.execute(text("PRAGMA table_info(complaints)")).fetchall()
        }
        for col_name, col_def in required_cols.items():
            if col_name not in existing_cols:
                conn.execute(text(f"ALTER TABLE complaints ADD COLUMN {col_name} {col_def}"))
                added_columns.append(col_name)

        # Backfill reopen metadata from history / reopen_reason when missing
        reopen_rows = conn.execute(
            text(
                "SELECT complaint_id, COUNT(*), MAX(created_at) "
                "FROM complaint_status_history WHERE event = 'Reopened' GROUP BY complaint_id"
            )
        ).fetchall()
        for cid, cnt, last_dt in reopen_rows:
            conn.execute(
                text(
                    "UPDATE complaints "
                    "SET reopen_count = CASE WHEN reopen_count < :cnt THEN :cnt ELSE reopen_count END, "
                    "    reopened_at = COALESCE(reopened_at, :last_dt), "
                    "    is_reopened = CASE WHEN status NOT IN ('Resolved', 'Closed') THEN 1 ELSE 0 END "
                    "WHERE id = :cid"
                ),
                {"cnt": cnt, "last_dt": last_dt, "cid": cid},
            )

        conn.execute(
            text(
                "UPDATE complaints "
                "SET reopen_count = 1, "
                "    is_reopened = CASE WHEN status NOT IN ('Resolved', 'Closed') THEN 1 ELSE 0 END "
                "WHERE reopen_reason IS NOT NULL AND TRIM(reopen_reason) != '' AND reopen_count = 0"
            )
        )

        # Backfill resolution_time_seconds for genuinely Resolved complaints
        resolved_rows = conn.execute(
            text(
                "SELECT id, created_at, resolved_at FROM complaints "
                "WHERE status = 'Resolved' AND resolved_at IS NOT NULL AND created_at IS NOT NULL "
                "AND resolution_time_seconds IS NULL"
            )
        ).fetchall()
        for cid, created_raw, resolved_raw in resolved_rows:
            c_dt = _parse_iso_dt(created_raw)
            r_dt = _parse_iso_dt(resolved_raw)
            if c_dt and r_dt:
                secs = max(0, int((r_dt - c_dt).total_seconds()))
                conn.execute(
                    text("UPDATE complaints SET resolution_time_seconds = :secs WHERE id = :cid"),
                    {"secs": secs, "cid": cid},
                )

    return {"added_columns": added_columns}


def init_db():
    """Create all tables and apply non-destructive schema migrations (runs on startup)."""
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations(engine)
