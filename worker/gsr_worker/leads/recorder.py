from __future__ import annotations

import logging
from typing import Optional

from gsr_worker.db import get_session
from gsr_worker.db import models

logger = logging.getLogger(__name__)


def record_lead(
    run_id: int,
    name: str,
    language: Optional[str],
    source_url: Optional[str],
    reason: models.LeadReason,
    snippet: Optional[str] = None,
    confidence: float = 0.2,
):
    if not name:
        return
    try:
        with next(get_session()) as session:
            lead = models.StartupLead(
                run_id=run_id,
                name=name.strip(),
                language=language,
                source_url=source_url,
                reason=reason,
                snippet=snippet or "",
                confidence_score=confidence,
            )
            session.add(lead)
            session.commit()
    except Exception as exc:  # pragma: no cover - defensive logging
        logger.warning("Failed to record lead %s: %s", name, exc)


