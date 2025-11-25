"""
Orchestrates secondary signal collection across all canonical startups.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from sqlmodel import Session, select

from gsr_worker import settings
from gsr_worker.db import models
from gsr_worker.db.database import get_session
from gsr_worker.job_claiming import claim_next_canonical_for_signals
from gsr_worker.secondary.collectors import (
    GitHubCollector,
    ProductHuntCollector,
    HackerNewsCollector,
    AppStoreCollector,
    NewsCollector,
    CorporateCollector,
)

logger = logging.getLogger(__name__)

MIN_CONFIDENCE = 0.5


class SecondarySignalOrchestrator:
    def __init__(self):
        self.collectors = [
            GitHubCollector(),
            ProductHuntCollector(),
            HackerNewsCollector(),
            AppStoreCollector(),
            NewsCollector(),
            CorporateCollector(),
        ]
        self._cache: Dict[Tuple[str, str], Dict] = {}
        self._semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_SECONDARY_CALLS)

    async def collect_for_run(self, run_id: int):
        processed = 0
        while True:
            with next(get_session()) as session:
                claimed = claim_next_canonical_for_signals(session, run_id)
            if not claimed:
                break
            await self._process_canonical(claimed.id)
            processed += 1
        logger.info("Secondary signals collected for run %s (%s canonicals)", run_id, processed)

    async def _process_canonical(self, canonical: int | Dict):
        if isinstance(canonical, dict):
            canonical_id = canonical.get("id")
            if canonical_id is None:
                return
            sanitized = canonical.get("sanitized_query") or self._sanitize_name(
                canonical.get("canonical_name") or ""
            )
            aliases = canonical.get("aliases", [])
            summary = canonical.get("summary")
            confidence = canonical.get("confidence", 0.0)
            canonical_name_value = canonical.get("canonical_name")
        else:
            canonical_id = canonical
            with next(get_session()) as session:
                canonical_row = session.get(models.StartupCanonical, canonical_id)
                if not canonical_row:
                    return
                sanitized = self._sanitize_name(canonical_row.canonical_name or "")
                aliases = json.loads(canonical_row.aliases or "[]")
                summary = canonical_row.summary
                confidence = self._canonical_confidence(session, canonical_id)
                canonical_name_value = canonical_row.canonical_name

        if confidence < MIN_CONFIDENCE or not sanitized or len(sanitized) > 60:
            logger.debug("Skipping canonical %s (confidence=%.2f)", canonical_id, confidence)
            self._update_canonical_status(
                canonical_id,
                models.CanonicalSignalsStatus.COMPLETED if confidence >= MIN_CONFIDENCE else models.CanonicalSignalsStatus.FAILED,
            )
            return

        payload = {
            "id": canonical_id,
            "canonical_name": canonical_name_value,
            "summary": summary,
            "aliases": aliases,
            "query_term": sanitized,
        }

        collector_tasks = [
            asyncio.create_task(self._collect_with_collector(collector, payload))
            for collector in self.collectors
            if collector.is_available()
        ]
        if not collector_tasks:
            self._update_canonical_status(canonical_id, models.CanonicalSignalsStatus.FAILED)
            return

        results = await asyncio.gather(*collector_tasks)
        valid_results = [res for res in results if res]

        with next(get_session()) as session:
            for result in valid_results:
                provider, data = result
                signal = models.StartupSignal(
                    canonical_id=canonical_id,
                    provider=provider,
                    payload=json.dumps(data),
                )
                session.add(signal)
            session.commit()

        status = (
            models.CanonicalSignalsStatus.COMPLETED
            if valid_results
            else models.CanonicalSignalsStatus.FAILED
        )
        self._update_canonical_status(canonical_id, status)

    async def _collect_with_collector(
        self, collector, payload: Dict
    ) -> Optional[Tuple[str, Dict]]:
        cache_key = (collector.provider, payload["query_term"])
        if cache_key in self._cache:
            return collector.provider, self._cache[cache_key]

        async with self._semaphore:
            try:
                data = await collector.collect(payload)
            except Exception as exc:  # pragma: no cover - network issues
                logger.debug("collector %s failed: %s", collector.provider, exc)
                return None

        if not data:
            return None

        self._cache[cache_key] = data
        return collector.provider, data

    def _sanitize_name(self, name: str) -> str:
        name = re.sub(r"[^A-Za-z0-9\s]", " ", name)
        name = re.sub(r"\s+", " ", name)
        return name.strip()

    def _canonical_confidence(self, session: Session, canonical_id: int) -> float:
        rows = session.exec(
            select(models.StartupExtracted.confidence_score).where(
                models.StartupExtracted.canonical_id == canonical_id
            )
        ).all()
        if not rows:
            return 0.0
        return max(score or 0.0 for score in rows)

    def _update_canonical_status(self, canonical_id: int, status: models.CanonicalSignalsStatus):
        with next(get_session()) as session:
            canonical = session.get(models.StartupCanonical, canonical_id)
            if not canonical:
                return
            canonical.signals_status = status
            session.add(canonical)
            session.commit()

