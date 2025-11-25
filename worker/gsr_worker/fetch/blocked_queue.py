"""Utility for enqueuing blocked page tasks."""

from __future__ import annotations

import logging
from typing import Optional

from gsr_worker.db import models
from gsr_worker.db.database import get_session

logger = logging.getLogger(__name__)


class BlockedPageQueue:
    """Encapsulates creation of BlockedPageTask records."""

    def enqueue(
        self,
        *,
        run_id: int,
        url: str,
        reason: str,
        search_result_id: Optional[int] = None,
        html_snapshot: Optional[str] = None,
        screenshot_path: Optional[str] = None,
        final_url: Optional[str] = None,
        http_status: Optional[int] = None,
        error_message: Optional[str] = None,
    ) -> models.BlockedPageTask:
        with next(get_session()) as session:
            task = models.BlockedPageTask(
                run_id=run_id,
                search_result_id=search_result_id,
                url=url,
                reason=reason,
                status=models.BlockedPageStatus.PENDING,
                html_snapshot=html_snapshot,
                screenshot_path=screenshot_path,
                final_url=final_url,
                http_status=http_status,
                error_message=error_message,
            )
            session.add(task)
            session.commit()
            session.refresh(task)
            logger.info(
                "Enqueued blocked page task %s for run %s (%s)", task.id, run_id, reason
            )
            return task


blocked_page_queue = BlockedPageQueue()

