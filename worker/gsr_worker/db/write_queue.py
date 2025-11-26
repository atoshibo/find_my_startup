"""
Database write queue system to serialize writes and prevent SQLite locking issues.
Uses asyncio.Queue to batch database writes through a single writer process.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional

from sqlalchemy import text
from sqlmodel import Session

from gsr_worker.db.database import get_session
from gsr_worker.db import models

logger = logging.getLogger(__name__)


class WriteOperation(str, Enum):
    """Types of database write operations"""
    UPDATE_RUN = "update_run"
    UPDATE_RUN_METRICS = "update_run_metrics"
    CREATE_ENTITY = "create_entity"
    UPDATE_ENTITY = "update_entity"
    DELETE_ENTITY = "delete_entity"


@dataclass
class WriteRequest:
    """Represents a database write operation"""
    operation: WriteOperation
    model_type: str  # e.g., "Run", "StartupExtracted"
    entity_id: Optional[int] = None
    data: Dict[str, Any] = None
    run_id: Optional[int] = None
    timestamp: datetime = None

    def __post_init__(self):
        if self.data is None:
            self.data = {}
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()


class DatabaseWriteQueue:
    """Thread-safe queue for database write operations"""
    
    def __init__(self, maxsize: int = 1000):
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self._running = False
        self._writer_task: Optional[asyncio.Task] = None
        self._batch_size = 50
        self._batch_timeout = 0.5  # seconds
        
    async def enqueue(self, request: WriteRequest) -> bool:
        """Enqueue a write request. Returns True if successful, False if queue full."""
        try:
            await asyncio.wait_for(self.queue.put(request), timeout=1.0)
            return True
        except asyncio.TimeoutError:
            logger.warning("Database write queue full, dropping write request")
            return False
    
    async def update_run_metrics(
        self,
        run_id: int,
        metrics: Dict[str, Any],
    ) -> bool:
        """Queue an update to run metrics"""
        request = WriteRequest(
            operation=WriteOperation.UPDATE_RUN_METRICS,
            model_type="Run",
            run_id=run_id,
            data=metrics,
        )
        return await self.enqueue(request)
    
    async def update_run(
        self,
        run_id: int,
        updates: Dict[str, Any],
    ) -> bool:
        """Queue an update to a run"""
        request = WriteRequest(
            operation=WriteOperation.UPDATE_RUN,
            model_type="Run",
            entity_id=run_id,
            run_id=run_id,
            data=updates,
        )
        return await self.enqueue(request)
    
    async def start_writer(self):
        """Start the background writer task"""
        if self._running:
            return
        self._running = True
        self._writer_task = asyncio.create_task(self._writer_loop())
        logger.info("Database write queue writer started")
    
    async def stop_writer(self):
        """Stop the background writer task"""
        self._running = False
        if self._writer_task:
            await self._writer_task
        logger.info("Database write queue writer stopped")
    
    async def _writer_loop(self):
        """Main loop that processes write requests from the queue"""
        batch: list[WriteRequest] = []
        last_batch_time = asyncio.get_event_loop().time()
        
        while self._running or not self.queue.empty():
            try:
                # Collect a batch of requests
                timeout = self._batch_timeout if batch else None
                try:
                    request = await asyncio.wait_for(self.queue.get(), timeout=timeout)
                    batch.append(request)
                except asyncio.TimeoutError:
                    pass
                
                # Process batch if we have enough items or timeout reached
                current_time = asyncio.get_event_loop().time()
                should_flush = (
                    len(batch) >= self._batch_size or
                    (batch and (current_time - last_batch_time) >= self._batch_timeout)
                )
                
                if should_flush:
                    await self._process_batch(batch)
                    batch.clear()
                    last_batch_time = current_time
                    
            except Exception as exc:
                logger.error("Error in database write queue writer: %s", exc, exc_info=True)
                await asyncio.sleep(0.1)
        
        # Process remaining items
        if batch:
            await self._process_batch(batch)
    
    async def _process_batch(self, batch: list[WriteRequest]):
        """Process a batch of write requests"""
        if not batch:
            return
        
        # Group by operation type for efficiency
        run_updates: Dict[int, Dict[str, Any]] = {}
        run_metrics: Dict[int, Dict[str, Any]] = {}
        
        for request in batch:
            if request.operation == WriteOperation.UPDATE_RUN:
                if request.run_id not in run_updates:
                    run_updates[request.run_id] = {}
                run_updates[request.run_id].update(request.data)
            elif request.operation == WriteOperation.UPDATE_RUN_METRICS:
                if request.run_id not in run_metrics:
                    run_metrics[request.run_id] = {}
                run_metrics[request.run_id].update(request.data)
        
        # Execute writes in a single transaction
        try:
            with next(get_session()) as session:
                # Update runs
                for run_id, updates in run_updates.items():
                    self._update_run_in_session(session, run_id, updates)
                
                # Update run metrics
                for run_id, metrics in run_metrics.items():
                    self._update_run_metrics_in_session(session, run_id, metrics)
                
                session.commit()
                logger.debug("Processed batch of %s write requests", len(batch))
        except Exception as exc:
            logger.error("Error processing write batch: %s", exc, exc_info=True)
            # Retry individual items (simplified - could be more sophisticated)
            for request in batch:
                try:
                    await self._retry_write(request)
                except Exception as retry_exc:
                    logger.error("Failed to retry write: %s", retry_exc)
    
    def _update_run_in_session(self, session: Session, run_id: int, updates: Dict[str, Any]):
        """Update a run record in the session"""
        run = session.get(models.Run, run_id)
        if not run:
            logger.warning("Run %s not found for update", run_id)
            return
        
        for key, value in updates.items():
            if hasattr(run, key):
                setattr(run, key, value)
        
        run.updated_at = datetime.utcnow()
        session.add(run)
    
    def _update_run_metrics_in_session(self, session: Session, run_id: int, metrics: Dict[str, Any]):
        """Update run metrics in the session"""
        run = session.get(models.Run, run_id)
        if not run:
            logger.warning("Run %s not found for metrics update", run_id)
            return
        
        # Update metric fields
        metric_fields = [
            "queries_generated",
            "pages_fetched",
            "pages_blocked",
            "pages_parsed",
            "startups_extracted",
            "clusters_formed",
            "progress_percent",
            "current_stage",
            "last_heartbeat_at",
            "stage_timings",
        ]
        
        for field in metric_fields:
            if field in metrics:
                setattr(run, field, metrics[field])
        
        run.updated_at = datetime.utcnow()
        run.last_heartbeat_at = metrics.get("last_heartbeat_at", datetime.utcnow())
        session.add(run)
    
    async def _retry_write(self, request: WriteRequest):
        """Retry a failed write operation"""
        try:
            with next(get_session()) as session:
                if request.operation == WriteOperation.UPDATE_RUN:
                    self._update_run_in_session(session, request.run_id, request.data)
                elif request.operation == WriteOperation.UPDATE_RUN_METRICS:
                    self._update_run_metrics_in_session(session, request.run_id, request.data)
                session.commit()
        except Exception as exc:
            logger.error("Retry write failed: %s", exc)
            raise


# Global queue instance
_db_write_queue: Optional[DatabaseWriteQueue] = None


def get_write_queue() -> DatabaseWriteQueue:
    """Get the global database write queue instance"""
    global _db_write_queue
    if _db_write_queue is None:
        _db_write_queue = DatabaseWriteQueue()
    return _db_write_queue

