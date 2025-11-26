from sqlmodel import SQLModel, create_engine, Session
from sqlalchemy import text, event
from backend.db.models import (
    Run,
    SearchQuery,
    SearchResult,
    PageRaw,
    PageClean,
    StartupExtracted,
    ConceptCluster,
    RunStatus,
)
import os
import logging
from pathlib import Path
from shared.db_migrations import ensure_run_observability_columns

logger = logging.getLogger(__name__)

# Get database URL from environment
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/startup_radar.db")

# Ensure data directory exists
if DATABASE_URL.startswith("sqlite"):
    db_path = DATABASE_URL.replace("sqlite:///", "")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

# Configure SQLite connection with WAL mode and timeout
connect_args = {}
if "sqlite" in DATABASE_URL:
    connect_args = {
        "check_same_thread": False,
        "timeout": 20.0,  # Wait up to 20 seconds for lock
    }

engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args=connect_args,
    pool_pre_ping=True,  # Verify connections before using
)

# Enable WAL mode for SQLite (allows concurrent reads)
# WAL mode needs to be set on each connection, so we use an event listener
if "sqlite" in DATABASE_URL:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragmas(dbapi_conn, connection_record):
        """Set SQLite PRAGMAs on each connection"""
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=20000")
        cursor.execute("PRAGMA wal_autocheckpoint=1000")
        cursor.close()
    
    # Also set it on initial connection to verify it works
    with engine.connect() as conn:
        result = conn.execute(text("PRAGMA journal_mode"))
        mode = result.fetchone()[0]
        logger.info("SQLite WAL mode enabled (journal_mode=%s)", mode)


def init_db():
    """Initialize database tables"""
    SQLModel.metadata.create_all(engine)
    ensure_run_observability_columns(engine)


def get_session():
    """Get database session"""
    with Session(engine) as session:
        yield session


