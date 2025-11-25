"""
Helpers for safely claiming work items across multiple worker instances.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

from gsr_worker.db import models


def _execute_with_skip_locked(session: Session, statement):
    try:
        return session.exec(statement.with_for_update(skip_locked=True)).first()
    except OperationalError:
        return session.exec(statement).first()


def claim_next_search_result(session: Session, run_id: int) -> Optional[models.SearchResult]:
    stmt = (
        select(models.SearchResult)
        .join(models.SearchQuery)
        .where(
            models.SearchQuery.run_id == run_id,
            models.SearchResult.status == models.SearchResultStatus.PENDING,
        )
        .order_by(models.SearchResult.rank)
    )
    result = _execute_with_skip_locked(session, stmt)
    if not result:
        return None
    result.status = models.SearchResultStatus.IN_PROGRESS
    result.updated_at = datetime.utcnow()
    session.add(result)
    session.commit()
    session.refresh(result)
    return result


def claim_next_page_for_extraction(session: Session, run_id: int) -> Optional[models.PageClean]:
    stmt = (
        select(models.PageClean)
        .join(models.PageRaw)
        .join(models.SearchResult)
        .join(models.SearchQuery)
        .where(
            models.SearchQuery.run_id == run_id,
            models.PageClean.extraction_status == models.PageCleanStatus.READY_FOR_EXTRACTION,
        )
        .order_by(models.PageClean.created_at)
    )
    page = _execute_with_skip_locked(session, stmt)
    if not page:
        return None
    page.extraction_status = models.PageCleanStatus.IN_PROGRESS
    session.add(page)
    session.commit()
    session.refresh(page)
    return page


def claim_next_canonical_for_signals(session: Session, run_id: int) -> Optional[models.StartupCanonical]:
    stmt = (
        select(models.StartupCanonical)
        .where(
            models.StartupCanonical.run_id == run_id,
            models.StartupCanonical.signals_status == models.CanonicalSignalsStatus.PENDING,
        )
        .order_by(models.StartupCanonical.created_at)
    )
    canonical = _execute_with_skip_locked(session, stmt)
    if not canonical:
        return None
    canonical.signals_status = models.CanonicalSignalsStatus.IN_PROGRESS
    session.add(canonical)
    session.commit()
    session.refresh(canonical)
    return canonical

