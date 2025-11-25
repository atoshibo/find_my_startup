"""
Background monitor that keeps Run metrics up-to-date while the pipeline streams
data. This drives the frontend progress bars and also emits heartbeat logs so
users can see liveness without tailing every worker shard.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime

from sqlalchemy import func
from sqlmodel import select

from gsr_worker.db.database import get_session
from gsr_worker.db import models

logger = logging.getLogger(__name__)

STAGE_WEIGHTS = {
    "search": 0.14,
    "fetch": 0.24,
    "extract": 0.24,
    "graph_expansion": 0.05,
    "link": 0.05,
    "signals": 0.05,
    "momentum": 0.05,
    "replicability": 0.05,
    "cluster": 0.09,
    "export": 0.04,
}


class ProgressMonitor:
    def __init__(self, interval_seconds: float = 3.0):
        self.interval = interval_seconds
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        while not self._stop.is_set():
            await self._tick()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.interval)
            except asyncio.TimeoutError:
                continue

    async def _tick(self) -> None:
        with next(get_session()) as session:
            running_runs = session.exec(
                select(models.Run).where(models.Run.status == models.RunStatus.RUNNING)
            ).all()
            if not running_runs:
                return

            for run in running_runs:
                metrics = self._collect_metrics(session, run.id)
                run.queries_generated = metrics["queries"]
                run.pages_fetched = metrics["pages_fetched"]
                run.pages_blocked = metrics["pages_blocked"]
                run.pages_parsed = metrics["pages_parsed"]
                run.startups_extracted = metrics["startups"]
                run.clusters_formed = metrics["clusters"]
                run.last_heartbeat_at = datetime.utcnow()
                run.updated_at = datetime.utcnow()

                stage_timings = self._deserialize_stage_timings(run.stage_timings)
                run.progress_percent = self._calculate_progress(
                    stage_timings,
                    run.current_stage,
                )
                run.stage_timings = json.dumps(stage_timings)
                session.add(run)

                logger.info(
                    "Heartbeat run=%s stage=%s queries=%s fetched=%s parsed=%s startups=%s clusters=%s progress=%s%%",
                    run.id,
                    run.current_stage,
                    run.queries_generated,
                    run.pages_fetched,
                    run.pages_parsed,
                    run.startups_extracted,
                    run.clusters_formed,
                    run.progress_percent,
                )

            session.commit()

    def _collect_metrics(self, session, run_id: int) -> dict:
        queries = self._scalar(
            session,
            select(func.count()).select_from(models.SearchQuery).where(
                models.SearchQuery.run_id == run_id
            ),
        )
        fetched = self._scalar(
            session,
            select(func.count())
            .select_from(models.PageRaw)
            .join(models.SearchResult, models.PageRaw.search_result_id == models.SearchResult.id)
            .join(models.SearchQuery, models.SearchResult.query_id == models.SearchQuery.id)
            .where(
                models.SearchQuery.run_id == run_id,
                models.PageRaw.fetch_status == "success",
            ),
        )
        blocked = self._scalar(
            session,
            select(func.count())
            .select_from(models.PageRaw)
            .join(models.SearchResult, models.PageRaw.search_result_id == models.SearchResult.id)
            .join(models.SearchQuery, models.SearchResult.query_id == models.SearchQuery.id)
            .where(
                models.SearchQuery.run_id == run_id,
                models.PageRaw.fetch_status != "success",
            ),
        )
        parsed = self._scalar(
            session,
            select(func.count())
            .select_from(models.PageClean)
            .join(models.PageRaw, models.PageClean.page_raw_id == models.PageRaw.id)
            .join(models.SearchResult, models.PageRaw.search_result_id == models.SearchResult.id)
            .join(models.SearchQuery, models.SearchResult.query_id == models.SearchQuery.id)
            .where(models.SearchQuery.run_id == run_id),
        )
        startups = self._scalar(
            session,
            select(func.count())
            .select_from(models.StartupExtracted)
            .where(models.StartupExtracted.run_id == run_id),
        )
        clusters = self._scalar(
            session,
            select(func.count())
            .select_from(models.ConceptCluster)
            .where(models.ConceptCluster.run_id == run_id),
        )
        return {
            "queries": queries,
            "pages_fetched": fetched,
            "pages_blocked": blocked,
            "pages_parsed": parsed,
            "startups": startups,
            "clusters": clusters,
        }

    def _scalar(self, session, statement):
        value = session.exec(statement).one()
        if isinstance(value, tuple):
            return value[0]
        return value

    def _deserialize_stage_timings(self, raw: str | None) -> dict:
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            logger.debug("Invalid stage timings payload: %s", raw)
        return {}

    def _calculate_progress(self, stage_timings: dict, current_stage: str) -> int:
        progress = 0.0
        for stage, weight in STAGE_WEIGHTS.items():
            record = stage_timings.get(stage, {})
            if record.get("completed_at"):
                progress += weight
            elif record.get("started_at"):
                # running stage: claim half of the weight so the bar moves
                if stage == current_stage:
                    progress += weight * 0.5
            elif stage == current_stage:
                progress += weight * 0.2
        return min(100, int(progress * 100))


