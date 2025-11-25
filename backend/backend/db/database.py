from sqlmodel import SQLModel, create_engine, Session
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
from pathlib import Path
from shared.db_migrations import ensure_run_observability_columns

# Get database URL from environment
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/startup_radar.db")

# Ensure data directory exists
if DATABASE_URL.startswith("sqlite"):
    db_path = DATABASE_URL.replace("sqlite:///", "")
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(DATABASE_URL, echo=False, connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {})


def init_db():
    """Initialize database tables"""
    SQLModel.metadata.create_all(engine)
    ensure_run_observability_columns(engine)


def get_session():
    """Get database session"""
    with Session(engine) as session:
        yield session


