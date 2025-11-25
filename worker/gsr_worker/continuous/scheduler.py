"""Continuous autonomous scheduler that keeps runs executing without manual input."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlmodel import select

from gsr_worker import settings
from gsr_worker.continuous.auto_seeds import AutoSeedGenerator
from gsr_worker.db import models
from gsr_worker.db.database import get_session

logger = logging.getLogger(__name__)


class ContinuousScheduler:
    """Background loop that schedules discovery runs at a fixed cadence."""

    def __init__(self):
        self.enabled = settings.CONTINUOUS_MODE
        self.interval = timedelta(minutes=settings.RUN_INTERVAL_MINUTES)
        self.auto_seed = AutoSeedGenerator()
        self._stop_event = asyncio.Event()

    async def run(self):
        if not self.enabled:
            logger.info("Continuous mode disabled; scheduler idle")
            return

        logger.info(
            "Continuous mode enabled (interval=%s minutes, max_topics=%s)",
            settings.RUN_INTERVAL_MINUTES,
            settings.AUTO_SEED_MAX_TOPICS,
        )

        while not self._stop_event.is_set():
            try:
                await self._maybe_schedule_run()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # pragma: no cover - defensive
                logger.error("Continuous scheduler error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=60.0)
            except asyncio.TimeoutError:
                continue
        logger.info("Continuous scheduler stopped")

    def stop(self):
        self._stop_event.set()

    async def _maybe_schedule_run(self):
        if self._has_pending_or_running():
            return

        last_run = self._last_continuous_run()
        now = datetime.now(timezone.utc)
        if last_run and now - last_run.created_at.replace(tzinfo=timezone.utc) < self.interval:
            return

        topics = await self.auto_seed.generate_topics()
        if not topics:
            logger.warning("Auto-seed generator returned no topics; skipping scheduling")
            return

        topic_batches: list[list[str]]
        if settings.AUTO_SEED_SPLIT_BY_TOPIC:
            topic_batches = [[topic] for topic in topics[: settings.MAX_AUTO_RUNS_PER_CYCLE]]
        else:
            topic_batches = [topics[: settings.MAX_AUTO_RUNS_PER_CYCLE]]

        for batch in topic_batches:
            self._create_run(batch)

    def _create_run(self, topic_batch: list[str]):
        if not topic_batch:
            return
        run = models.Run(
            seed_topics=json.dumps(topic_batch),
            languages=json.dumps(settings.CONTINUOUS_CORE_LANGUAGES),
            languages_core=json.dumps(settings.CONTINUOUS_CORE_LANGUAGES),
            languages_explore=json.dumps(settings.CONTINUOUS_EXPLORATION_LANGUAGES),
            max_pages_per_query=10,
            strict_robots=True,
            status=models.RunStatus.PENDING,
            continuous_auto=True,
            auto_seed_snapshot=json.dumps(topic_batch),
            auto_seed_sources=json.dumps(settings.AUTO_SEED_SOURCES),
        )

        with next(get_session()) as session:
            session.add(run)
            session.commit()
            session.refresh(run)
            logger.info(
                "Scheduled continuous discovery run %s with %s auto topics",
                run.id,
                len(topic_batch),
            )

    def _has_pending_or_running(self) -> bool:
        with next(get_session()) as session:
            statement = select(models.Run).where(
                models.Run.status.in_([models.RunStatus.PENDING, models.RunStatus.RUNNING])
            ).limit(1)
            return session.exec(statement).first() is not None

    def _last_continuous_run(self) -> models.Run | None:
        with next(get_session()) as session:
            statement = (
                select(models.Run)
                .where(models.Run.continuous_auto == True)  # noqa: E712 - SQLAlchemy usage
                .order_by(models.Run.created_at.desc())
                .limit(1)
            )
            return session.exec(statement).first()

