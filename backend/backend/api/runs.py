from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime
from backend.db.database import get_session
from backend.db.models import Run, RunStatus
import json
import logging

router = APIRouter()
logger = logging.getLogger(__name__)


DEFAULT_CORE_LANGUAGES = ["en", "fr", "ru"]
DEFAULT_EXPLORE_LANGUAGES = ["pt", "es", "zh", "de", "it", "uk", "pl"]


class RunCreate(BaseModel):
    seed_topics: Optional[List[str]] = None
    max_pages_per_query: int = 10
    languages: Optional[List[str]] = None  # backwards compatibility
    languages_core: Optional[List[str]] = None
    languages_explore: Optional[List[str]] = None
    strict_robots: bool = True
    continuous_auto: bool = False
    auto_seed_sources: Optional[List[str]] = None
    free_mode: Optional[bool] = None  # If None, uses global FREE_MODE setting


class RunResponse(BaseModel):
    id: int
    created_at: datetime
    updated_at: datetime
    status: RunStatus
    current_stage: str
    progress_percent: int
    stage_timings: dict
    last_heartbeat_at: Optional[datetime]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    seed_topics: List[str]
    max_pages_per_query: int
    languages: List[str]
    languages_core: List[str]
    languages_explore: List[str]
    strict_robots: bool
    continuous_auto: bool
    auto_seed_snapshot: Optional[List[str]]
    auto_seed_sources: Optional[List[str]]
    queries_generated: int
    pages_fetched: int
    pages_blocked: int
    pages_parsed: int
    startups_extracted: int
    clusters_formed: int

    class Config:
        from_attributes = True


def _parse_stage_timings(raw: Optional[str]) -> dict:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    return {}


def _serialize_run(run: Run) -> RunResponse:
    return RunResponse(
        id=run.id,
        created_at=run.created_at,
        updated_at=run.updated_at,
        status=run.status,
        current_stage=run.current_stage,
        progress_percent=run.progress_percent,
        stage_timings=_parse_stage_timings(run.stage_timings),
        last_heartbeat_at=run.last_heartbeat_at,
        started_at=run.started_at,
        completed_at=run.completed_at,
        seed_topics=json.loads(run.seed_topics),
        max_pages_per_query=run.max_pages_per_query,
        languages=json.loads(run.languages or "[]"),
        languages_core=json.loads(run.languages_core or "[]"),
        languages_explore=json.loads(run.languages_explore or "[]"),
        strict_robots=run.strict_robots,
        continuous_auto=run.continuous_auto,
        auto_seed_snapshot=json.loads(run.auto_seed_snapshot) if run.auto_seed_snapshot else None,
        auto_seed_sources=json.loads(run.auto_seed_sources) if run.auto_seed_sources else None,
        queries_generated=run.queries_generated,
        pages_fetched=run.pages_fetched,
        pages_blocked=run.pages_blocked,
        pages_parsed=run.pages_parsed,
        startups_extracted=run.startups_extracted,
        clusters_formed=run.clusters_formed
    )


@router.post("/runs", response_model=RunResponse)
async def create_run(run_data: RunCreate, session: Session = Depends(get_session)):
    """Create a new discovery run"""
    seed_topics = run_data.seed_topics or []
    core_languages = run_data.languages_core or run_data.languages or DEFAULT_CORE_LANGUAGES
    explore_languages = run_data.languages_explore or []
    auto_sources = run_data.auto_seed_sources

    if not core_languages:
        raise HTTPException(status_code=400, detail="At least one core language must be selected")
    if not run_data.continuous_auto and not seed_topics:
        raise HTTPException(status_code=400, detail="Seed topics required when continuous mode is disabled")

    run = Run(
        seed_topics=json.dumps(seed_topics),
        max_pages_per_query=run_data.max_pages_per_query,
        languages=json.dumps(core_languages),
        languages_core=json.dumps(core_languages),
        languages_explore=json.dumps(explore_languages),
        strict_robots=run_data.strict_robots,
        continuous_auto=run_data.continuous_auto,
        auto_seed_sources=json.dumps(auto_sources) if auto_sources else None,
        status=RunStatus.PENDING
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    
    # Trigger worker to process (in production, use task queue)
    # For now, return the run - worker will poll for pending runs
    
    return _serialize_run(run)


@router.get("/runs", response_model=List[RunResponse])
async def list_runs(session: Session = Depends(get_session), limit: int = 50):
    """List all runs"""
    statement = select(Run).order_by(Run.created_at.desc()).limit(limit)
    runs = session.exec(statement).all()
    
    return [_serialize_run(run) for run in runs]


@router.get("/runs/{run_id}", response_model=RunResponse)
async def get_run(run_id: int, session: Session = Depends(get_session)):
    """Get a specific run"""
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    return _serialize_run(run)


@router.post("/runs/continuous", response_model=RunResponse)
async def create_continuous_run(
    run_data: RunCreate,
    session: Session = Depends(get_session)
):
    """
    Create a continuous mode run.
    In continuous mode, the system will automatically generate seed topics
    from previous successful runs or configured sources.
    """
    import os
    
    # Set continuous_auto to True
    run_data.continuous_auto = True
    
    # If free_mode is not specified, use global setting
    if run_data.free_mode is None:
        run_data.free_mode = os.getenv("FREE_MODE", "false").lower() == "true"
    
    # In free mode, reduce limits
    if run_data.free_mode:
        if run_data.max_pages_per_query > 5:
            run_data.max_pages_per_query = 5
        logger.info("Creating continuous run in FREE_MODE")
    
    # Use provided seed topics or empty list (will be auto-generated)
    seed_topics = run_data.seed_topics or []
    core_languages = run_data.languages_core or run_data.languages or DEFAULT_CORE_LANGUAGES
    explore_languages = run_data.languages_explore or []
    auto_sources = run_data.auto_seed_sources

    if not core_languages:
        raise HTTPException(status_code=400, detail="At least one core language must be selected")

    run = Run(
        seed_topics=json.dumps(seed_topics),
        max_pages_per_query=run_data.max_pages_per_query,
        languages=json.dumps(core_languages),
        languages_core=json.dumps(core_languages),
        languages_explore=json.dumps(explore_languages),
        strict_robots=run_data.strict_robots,
        continuous_auto=True,
        auto_seed_sources=json.dumps(auto_sources) if auto_sources else None,
        status=RunStatus.PENDING
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    
    return _serialize_run(run)


@router.post("/runs/{run_id}/cancel", response_model=RunResponse)
async def cancel_run(run_id: int, session: Session = Depends(get_session)):
    """Cancel a pending or running run"""
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    if run.status == RunStatus.COMPLETED:
        raise HTTPException(status_code=400, detail="Cannot cancel a completed run")
    if run.status == RunStatus.FAILED:
        raise HTTPException(status_code=400, detail="Cannot cancel a failed run")
    if run.status == RunStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Run is already cancelled")
    
    run.status = RunStatus.CANCELLED
    run.current_stage = "cancelled"
    run.completed_at = datetime.utcnow()
    session.add(run)
    session.commit()
    session.refresh(run)
    
    logger.info("Run %s cancelled", run_id)
    return _serialize_run(run)


@router.delete("/runs/{run_id}")
async def delete_run(run_id: int, session: Session = Depends(get_session)):
    """Delete a run and all its associated data"""
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    if run.status == RunStatus.RUNNING:
        raise HTTPException(status_code=400, detail="Cannot delete a running run. Cancel it first.")
    
    # SQLModel relationships with cascade="all, delete-orphan" will handle deletion
    # of related records (search_queries, startups, concepts, manual_reviews, etc.)
    session.delete(run)
    session.commit()
    
    logger.info("Run %s deleted", run_id)
    return {"message": f"Run {run_id} deleted successfully"}


