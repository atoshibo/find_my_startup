"""
Main discovery pipeline orchestrator
"""
import asyncio
import logging
import json
from datetime import datetime
from typing import List
from sqlmodel import Session, select
from gsr_worker.db.database import get_session
from gsr_worker.db import models
from gsr_worker.search.orchestrator import SearchOrchestrator
from gsr_worker.fetch.fetcher import PageFetcher
from gsr_worker.extract.extractor import EntityExtractor
from gsr_worker.cluster.clusterer import ConceptClusterer
from gsr_worker.linking.linker import EntityLinker
from gsr_worker.secondary.orchestrator import SecondarySignalOrchestrator
from gsr_worker.scoring.momentum import MomentumScorer
from gsr_worker.scoring.replicability import ReplicabilityScorer
from gsr_worker.continuous.auto_seeds import AutoSeedGenerator
from gsr_worker.exporter import ExportWriter
from gsr_worker.db.write_queue import get_write_queue
from gsr_worker import settings

logger = logging.getLogger(__name__)


class RunCancelledError(Exception):
    """Raised when a run is cancelled during processing"""
    pass


class DiscoveryPipeline:
    """Orchestrates the entire discovery pipeline"""
    
    def __init__(self):
        self.search_orchestrator = SearchOrchestrator()
        self.page_fetcher = PageFetcher()
        self.entity_extractor = EntityExtractor()
        self.concept_clusterer = ConceptClusterer()
        self.entity_linker = EntityLinker()
        self.secondary_signals = SecondarySignalOrchestrator()
        self.momentum_scorer = MomentumScorer()
        self.replicability_scorer = ReplicabilityScorer()
        self.auto_seed_generator = AutoSeedGenerator()
        self.export_writer = ExportWriter()
    
    def _check_cancelled(self, run_id: int) -> None:
        """Check if a run has been cancelled, raise RunCancelledError if so"""
        with next(get_session()) as session:
            run = session.get(models.Run, run_id)
            if run and run.status == models.RunStatus.CANCELLED:
                raise RunCancelledError(f"Run {run_id} was cancelled")
    
    async def process_run(self, run_id: int):
        """Process a complete discovery run"""
        with next(get_session()) as session:
            run = session.get(models.Run, run_id)
            if not run:
                raise ValueError(f"Run {run_id} not found")
            
            seed_topics = await self._ensure_seed_topics(run, session)
            core_languages, explore_languages = self._load_languages(run, session)
            logger.info(
                "Starting discovery run %s with %s topics (continuous=%s)",
                run_id,
                len(seed_topics),
                run.continuous_auto,
            )
            
            search_done_event = asyncio.Event()
            fetch_done_event = asyncio.Event()

            # Step 1 + 2 + 3 run concurrently
            logger.info("Step 1: Generating queries and searching")
            await self._note_stage_start(run_id, "search", set_current=True)
            search_task = asyncio.create_task(
                self.search_orchestrator.process_run(
                    run_id,
                    seed_topics,
                    core_languages,
                    explore_languages,
                    run.max_pages_per_query,
                )
            )
            
            logger.info("Step 2: Fetching pages")
            await self._note_stage_start(run_id, "fetch")
            fetch_task = asyncio.create_task(
                self.page_fetcher.process_run(run_id, run.strict_robots, search_done_event)
            )
            
            logger.info("Step 3: Extracting entities")
            await self._note_stage_start(run_id, "extract")
            extract_task = asyncio.create_task(
                self.entity_extractor.process_run(run_id, fetch_done_event)
            )

            await search_task
            self._check_cancelled(run_id)
            search_done_event.set()
            await self._note_stage_complete(run_id, "search")
            await self._set_current_stage(run_id, "fetch")
            
            await fetch_task
            self._check_cancelled(run_id)
            fetch_done_event.set()
            await self._note_stage_complete(run_id, "fetch")
            await self._set_current_stage(run_id, "extract")
            
            await extract_task
            self._check_cancelled(run_id)
            await self._note_stage_complete(run_id, "extract")
            
            # Step 3.5: Graph expansion from articles
            logger.info("Step 3.5: Expanding graph from articles")
            from gsr_worker.extract.graph_expansion import GraphExpander
            graph_expander = GraphExpander()
            expansion_queries = await graph_expander.process_article_pages(run_id)
            if expansion_queries > 0:
                logger.info(f"Graph expansion created {expansion_queries} new queries, fetching...")
                await self._note_stage_start(run_id, "graph_expansion", set_current=True)
                # Re-fetch pages for expansion queries
                expansion_search_done = asyncio.Event()
                expansion_search_done.set()
                await self.page_fetcher.process_run(
                    run_id,
                    run.strict_robots,
                    expansion_search_done,
                )
                # Re-extract from newly fetched pages
                fetch_done_event = asyncio.Event()
                fetch_done_event.set()
                await self.entity_extractor.process_run(run_id, fetch_done_event)
                await self._note_stage_complete(run_id, "graph_expansion")
                await self._set_current_stage(run_id, "link")
            
            run.pages_parsed = len(session.exec(select(models.PageClean)
                .select_from(models.PageClean)
                .join(models.PageRaw, models.PageClean.page_raw_id == models.PageRaw.id)
                .join(models.SearchResult, models.PageRaw.search_result_id == models.SearchResult.id)
                .where(models.SearchResult.query_id.in_(
                    select(models.SearchQuery.id).where(
                        models.SearchQuery.run_id == run_id
                    )
                ))).all())
            run.startups_extracted = len(session.exec(select(models.StartupExtracted).where(
                models.StartupExtracted.run_id == run_id
            )).all())
            session.add(run)
            session.commit()

            # Step 4: Entity linking
            self._check_cancelled(run_id)
            logger.info("Step 4: Linking entities into canonicals")
            await self._note_stage_start(run_id, "link", set_current=True)
            await asyncio.to_thread(self.entity_linker.link_run, run_id)
            canonical_count = len(session.exec(
                select(models.StartupCanonical).where(models.StartupCanonical.run_id == run_id)
            ).all())
            logger.info("Linked %s canonical startups", canonical_count)
            await self._note_stage_complete(run_id, "link")

            # Step 5: Secondary signals
            self._check_cancelled(run_id)
            logger.info("Step 5: Collecting secondary signals")
            await self._note_stage_start(run_id, "signals", set_current=True)
            await self.secondary_signals.collect_for_run(run_id)
            await self._note_stage_complete(run_id, "signals")

            # Step 6: Momentum scoring
            self._check_cancelled(run_id)
            logger.info("Step 6: Computing momentum scores")
            await self._note_stage_start(run_id, "momentum", set_current=True)
            await asyncio.to_thread(self.momentum_scorer.score_run, run_id)
            await self._note_stage_complete(run_id, "momentum")

            # Step 7: Replicability scoring
            self._check_cancelled(run_id)
            logger.info("Step 7: Estimating replicability")
            await self._note_stage_start(run_id, "replicability", set_current=True)
            await self.replicability_scorer.score_run(run_id)
            await self._note_stage_complete(run_id, "replicability")
            
            # Step 8: Cluster concepts
            self._check_cancelled(run_id)
            logger.info("Step 8: Clustering concepts")
            await self._note_stage_start(run_id, "cluster", set_current=True)
            await self.concept_clusterer.process_run(run_id)
            
            clusters_count = len(session.exec(select(models.ConceptCluster).where(
                models.ConceptCluster.run_id == run_id
            )).all())
            # Use queue for clusters_formed update
            write_queue = get_write_queue()
            await write_queue.update_run(run_id, {"clusters_formed": clusters_count})
            await self._note_stage_complete(run_id, "cluster")

            # Step 9: Materialize exports
            self._check_cancelled(run_id)
            logger.info("Step 9: Writing exports")
            await self._note_stage_start(run_id, "export", set_current=True)
            await asyncio.to_thread(self.export_writer.write_all, run_id)
            await self._note_stage_complete(run_id, "export")
            
            logger.info(f"Discovery run {run_id} completed successfully")

    async def _ensure_seed_topics(self, run: models.Run, session: Session) -> List[str]:
        topics = self._deserialize_list(run.seed_topics)
        if topics:
            return topics
        auto_topics = await self.auto_seed_generator.generate_topics()
        if not auto_topics:
            raise ValueError("Auto seed generator returned no topics")
        run.seed_topics = json.dumps(auto_topics)
        run.auto_seed_snapshot = json.dumps(auto_topics)
        if not run.auto_seed_sources:
            run.auto_seed_sources = json.dumps(settings.AUTO_SEED_SOURCES)
        session.add(run)
        session.commit()
        return auto_topics

    def _load_languages(self, run: models.Run, session: Session) -> tuple[List[str], List[str]]:
        core = self._deserialize_list(run.languages_core) or self._deserialize_list(run.languages)
        explore = self._deserialize_list(run.languages_explore)
        if not core:
            core = settings.CORE_LANGUAGES
        if not explore:
            explore = settings.EXPLORATION_LANGUAGES
        run.languages = json.dumps(core)
        run.languages_core = json.dumps(core)
        run.languages_explore = json.dumps(explore)
        session.add(run)
        session.commit()
        return core, explore

    def _deserialize_list(self, raw: str | None) -> List[str]:
        if not raw:
            return []
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return [str(item) for item in data if item]
        except Exception:
            logger.debug("Failed to deserialize list from value: %s", raw)
        return []

    def _deserialize_stage_timings(self, raw: str | None) -> dict:
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except Exception:
            logger.debug("Failed to deserialize stage timings %s", raw)
        return {}

    async def _note_stage_start(self, run_id: int, stage: str, set_current: bool = False):
        await self._update_stage_timing(run_id, stage, "started_at", set_current)

    async def _note_stage_complete(self, run_id: int, stage: str):
        await self._update_stage_timing(run_id, stage, "completed_at", False)

    async def _set_current_stage(self, run_id: int, stage: str):
        """Set current stage using write queue"""
        write_queue = get_write_queue()
        await write_queue.update_run(run_id, {
            "current_stage": stage,
        })

    async def _update_stage_timing(
        self,
        run_id: int,
        stage: str,
        field: str,
        set_current: bool,
    ):
        """Update stage timing using write queue"""
        # Read current timings first
        with next(get_session()) as session:
            run = session.get(models.Run, run_id)
            if not run:
                return
            timings = self._deserialize_stage_timings(run.stage_timings)
        
        # Update timings
        stage_entry = timings.get(stage, {})
        if field not in stage_entry:
            stage_entry[field] = datetime.utcnow().isoformat()
        timings[stage] = stage_entry
        
        # Queue the update
        write_queue = get_write_queue()
        updates = {
            "stage_timings": json.dumps(timings),
        }
        if set_current:
            updates["current_stage"] = stage
        await write_queue.update_run(run_id, updates)

