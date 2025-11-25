"""
Entity linking logic for consolidating startup mentions into canonical records.
"""
from __future__ import annotations

import json
import re
from typing import Dict, List

from rapidfuzz import fuzz
from sqlmodel import Session, select

from gsr_worker.db import models
from gsr_worker.db.database import get_session


def _normalize_name(name: str) -> str:
    if not name:
        return ""
    slug = re.sub(r"[^a-z0-9]+", "", name.lower())
    return slug[:120]


class EntityLinker:
    """Creates canonical startup profiles and links StartupExtracted rows."""

    def link_run(self, run_id: int) -> List[models.StartupCanonical]:
        with next(get_session()) as session:
            existing = session.exec(
                select(models.StartupCanonical).where(models.StartupCanonical.run_id == run_id)
            ).all()
            canonical_by_key: Dict[str, models.StartupCanonical] = {
                _normalize_name(c.canonical_name): c for c in existing
            }

            extractions = session.exec(
                select(models.StartupExtracted).where(models.StartupExtracted.run_id == run_id)
            ).all()

            updated_canonicals: List[models.StartupCanonical] = []

            for extraction in extractions:
                key = _normalize_name(extraction.startup_name)
                if not key:
                    continue

                match = self._match_canonical(key, canonical_by_key)
                if match is None:
                    canonical = models.StartupCanonical(
                        run_id=run_id,
                        canonical_name=extraction.startup_name.strip(),
                        aliases=json.dumps([extraction.startup_name.strip()]),
                        primary_language=self._detect_language(extraction),
                        summary=extraction.short_description[:500],
                    )
                    session.add(canonical)
                    session.commit()
                    session.refresh(canonical)
                    canonical_by_key[key] = canonical
                    match = canonical
                    updated_canonicals.append(canonical)
                else:
                    aliases = json.loads(match.aliases or "[]")
                    if extraction.startup_name not in aliases:
                        aliases.append(extraction.startup_name)
                        match.aliases = json.dumps(aliases)
                        session.add(match)

                extraction.canonical_id = match.id
                session.add(extraction)

            session.commit()
            return list(canonical_by_key.values())

    @staticmethod
    def _match_canonical(
        key: str, canonical_by_key: Dict[str, models.StartupCanonical]
    ) -> models.StartupCanonical | None:
        if key in canonical_by_key:
            return canonical_by_key[key]
        # Fuzzy search across keys
        best_score = 0
        best = None
        for candidate_key, canonical in canonical_by_key.items():
            score = fuzz.ratio(key, candidate_key)
            if score > best_score:
                best_score = score
                best = canonical
        if best_score >= 92:
            return best
        return None

    @staticmethod
    def _detect_language(extraction: models.StartupExtracted) -> str | None:
        try:
            data = json.loads(extraction.source_urls or "[]")
            if isinstance(data, list) and data:
                return None  # source language detection could be added later
        except Exception:
            pass
        return None

