"""
Exporter for run results. Produces CSV/JSON/Markdown snapshots under
data/exports/<run_id>/ so the frontend (and users) can inspect artifacts even
without hitting the API.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from pathlib import Path
from typing import List

from sqlmodel import select

from gsr_worker.db.database import get_session
from gsr_worker.db import models


class ExportWriter:
    def __init__(self, base_path: str | None = None):
        path = base_path or os.getenv("EXPORT_BASE_PATH", "/app/data/exports")
        self.base_path = Path(path)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def write_all(self, run_id: int) -> None:
        export_dir = self.base_path / str(run_id)
        export_dir.mkdir(parents=True, exist_ok=True)

        with next(get_session()) as session:
            run = session.get(models.Run, run_id)
            if not run:
                raise ValueError(f"Run {run_id} not found for exports")

            startups: List[models.StartupExtracted] = session.exec(
                select(models.StartupExtracted)
                .where(models.StartupExtracted.run_id == run_id)
                .order_by(models.StartupExtracted.confidence_score.desc())
            ).all()
            concepts: List[models.ConceptCluster] = session.exec(
                select(models.ConceptCluster)
                .where(models.ConceptCluster.run_id == run_id)
                .order_by(models.ConceptCluster.replicability_score.desc())
            ).all()

            canonical_map = {
                canonical.id: canonical
                for canonical in session.exec(
                    select(models.StartupCanonical).where(models.StartupCanonical.run_id == run_id)
                ).all()
            }
            momentum_map = {
                record.canonical_id: record.total_score
                for record in session.exec(
                    select(models.MomentumScore).where(models.MomentumScore.run_id == run_id)
                ).all()
            }
            replicability_map = {
                record.canonical_id: (record.score, record.can_build_under_100k)
                for record in session.exec(
                    select(models.ReplicabilityScore).where(
                        models.ReplicabilityScore.run_id == run_id
                    )
                ).all()
            }

        startup_payload = [
            self._serialize_startup(startup, canonical_map, momentum_map, replicability_map)
            for startup in startups
        ]
        concept_payload = [
            self._serialize_concept(concept)
            for concept in concepts
        ]

        self._write_json(export_dir / "startups.json", startup_payload)
        self._write_csv(export_dir / "startups.csv", startup_payload)
        self._write_json(export_dir / "concepts.json", concept_payload)
        self._write_csv(export_dir / "concepts.csv", concept_payload)
        self._write_summary(export_dir / "summary.md", run, startup_payload, concept_payload)

    def _write_json(self, path: Path, payload) -> None:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def _write_csv(self, path: Path, payload: List[dict]) -> None:
        if not payload:
            path.write_text("", encoding="utf-8")
            return
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(payload[0].keys()))
            writer.writeheader()
            for row in payload:
                writer.writerow(row)

    def _write_summary(
        self,
        path: Path,
        run: models.Run,
        startups: List[dict],
        concepts: List[dict],
    ) -> None:
        created = run.created_at.strftime("%Y-%m-%d %H:%M:%S")
        completed = (
            run.completed_at.strftime("%Y-%m-%d %H:%M:%S")
            if run.completed_at
            else "in-progress"
        )
        lines = [
            f"# Run {run.id} Summary",
            "",
            f"- **Status:** {run.status.value}",
            f"- **Stage:** {run.current_stage}",
            f"- **Progress:** {run.progress_percent}%",
            f"- **Created:** {created}",
            f"- **Completed:** {completed}",
            f"- **Queries Generated:** {run.queries_generated}",
            f"- **Pages Fetched:** {run.pages_fetched}",
            f"- **Pages Parsed:** {run.pages_parsed}",
            f"- **Startups Extracted:** {run.startups_extracted}",
            f"- **Clusters Formed:** {run.clusters_formed}",
            "",
            "## Top Concepts",
        ]
        for concept in concepts[:10]:
            lines.append(
                f"- **{concept['concept_name']}** · {concept['startup_count']} startups · "
                f"Replicability {(concept['replicability_score'] * 100):.0f}% · "
                f"Momentum {(concept['momentum_score'] * 100):.0f}%"
            )
        lines.append("")
        lines.append("## Sample Startups")
        for startup in startups[:10]:
            lines.append(
                f"- **{startup['startup_name']}** ({startup.get('sector') or 'n/a'}) – "
                f"{startup['short_description'][:140]}..."
            )
        path.write_text("\n".join(lines), encoding="utf-8")

    def _serialize_startup(
        self,
        startup: models.StartupExtracted,
        canonical_map,
        momentum_map,
        replicability_map,
    ) -> dict:
        canonical = canonical_map.get(startup.canonical_id)
        rep_score, rep_flag = replicability_map.get(startup.canonical_id, (None, None))
        return {
            "startup_name": startup.startup_name,
            "canonical_name": canonical.canonical_name if canonical else None,
            "concept_label": startup.concept_label,
            "sector": startup.sector,
            "short_description": startup.short_description,
            "traction_signals": self._safe_json(startup.traction_signals, {}),
            "funding_signals": self._safe_json(startup.funding_signals, {}),
            "price_or_business_model": startup.price_or_business_model,
            "geo": startup.geo,
            "source_urls": self._safe_json(startup.source_urls, []),
            "confidence_score": startup.confidence_score,
            "momentum_score": momentum_map.get(startup.canonical_id),
            "replicability_score": rep_score,
            "can_build_under_100k": rep_flag,
        }

    def _serialize_concept(self, concept: models.ConceptCluster) -> dict:
        return {
            "concept_name": concept.concept_name,
            "domain": concept.domain,
            "business_model": concept.business_model,
            "description": concept.description,
            "market_size_proxy": concept.market_size_proxy,
            "competition_difficulty": concept.competition_difficulty,
            "competitor_examples": self._safe_json(concept.competitor_examples, []),
            "momentum_score": concept.momentum_score,
            "replicability_score": concept.replicability_score,
            "traction_confidence": concept.traction_confidence,
            "startup_count": len(self._safe_json(concept.startup_ids, [])),
        }

    def _safe_json(self, raw: str | None, fallback):
        if not raw:
            return fallback
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return fallback


