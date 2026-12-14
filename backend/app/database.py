import os
from sqlalchemy import create_engine, event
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


def init_db():
    """Create all tables (runs on startup)."""
    Base.metadata.create_all(bind=engine)
