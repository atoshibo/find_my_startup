"""
Main worker entry point for processing discovery runs
"""
import asyncio
import logging
import os
import time
from datetime import datetime
from sqlmodel import Session, select
from gsr_worker.db import get_session
from gsr_worker.db.models import Run, RunStatus
from gsr_worker.pipeline import DiscoveryPipeline, RunCancelledError
from gsr_worker.continuous.scheduler import ContinuousScheduler
from gsr_worker.observability_progress import ProgressMonitor
from gsr_worker.db.write_queue import get_write_queue
from gsr_worker import settings
import json

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


async def worker_loop(worker_id: int):
    """Loop executed by each concurrent worker shard."""
    pipeline = DiscoveryPipeline()
    logger.info("Worker shard %s online", worker_id)

    while True:
        run_id = None
        try:
            with next(get_session()) as session:
                statement = (
                    select(Run)
                    .where(Run.status == RunStatus.PENDING)
                    .order_by(Run.created_at)
                    .limit(1)
                )
                run = session.exec(statement).first()
                if run:
                    run_id = run.id
                    run.status = RunStatus.RUNNING
                    run.started_at = run.started_at or datetime.utcnow()
                    run.current_stage = "search"
                    session.add(run)
                    session.commit()

            if run_id is None:
                await asyncio.sleep(3)
                continue

            logger.info("Worker shard %s processing run %s", worker_id, run_id)
            write_queue = get_write_queue()
            
            try:
                await pipeline.process_run(run_id)
                # Check if run was cancelled during processing
                with next(get_session()) as session:
                    run = session.get(Run, run_id)
                    if run and run.status == RunStatus.CANCELLED:
                        logger.info("Run %s was cancelled during processing", run_id)
                        continue
                # Use queue for completion update
                await write_queue.update_run(run_id, {
                    "status": RunStatus.COMPLETED,
                    "completed_at": datetime.utcnow(),
                    "current_stage": "completed",
                    "progress_percent": 100,
                })
                logger.info("Run %s completed successfully", run_id)
            except RunCancelledError:
                logger.info("Run %s was cancelled", run_id)
                # Status already set to CANCELLED by the API endpoint
            except Exception as exc:
                logger.error("Error processing run %s: %s", run_id, exc, exc_info=True)
                # Use queue for failure update
                await write_queue.update_run(run_id, {
                    "status": RunStatus.FAILED,
                    "current_stage": "failed",
                })
        except Exception as loop_error:
            logger.error("Worker shard %s loop error: %s", worker_id, loop_error, exc_info=True)
            await asyncio.sleep(5)


async def worker_main():
    # Start database write queue writer
    write_queue = get_write_queue()
    await write_queue.start_writer()
    
    scheduler = ContinuousScheduler()
    worker_tasks = [
        asyncio.create_task(worker_loop(idx))
        for idx in range(1, settings.MAX_WORKERS + 1)
    ]
    progress_monitor = ProgressMonitor()
    tasks = list(worker_tasks)
    tasks.append(asyncio.create_task(progress_monitor.run()))
    if scheduler.enabled:
        tasks.append(asyncio.create_task(scheduler.run()))

    try:
        await asyncio.gather(*tasks)
    finally:
        scheduler.stop()
        progress_monitor.stop()
        await write_queue.stop_writer()


if __name__ == "__main__":
    logger.info("Starting Global Startup Radar Worker")
    asyncio.run(worker_main())


