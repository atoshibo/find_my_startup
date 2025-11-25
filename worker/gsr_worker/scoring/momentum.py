"""
Momentum scoring using multi-source signals.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict

import dateparser
from sqlmodel import Session, select

from gsr_worker.db import models
from gsr_worker.db.database import get_session

logger = logging.getLogger(__name__)


@dataclass
class MomentumWeights:
    funding: float = 0.30
    news_velocity: float = 0.25
    github: float = 0.15
    user_traction: float = 0.10
    business_signals: float = 0.10
    search_visibility: float = 0.05
    product_update: float = 0.03
    social_buzz: float = 0.02


class MomentumScorer:
    def __init__(self, weights: MomentumWeights | None = None):
        self.weights = weights or MomentumWeights()

    def score_run(self, run_id: int):
        with next(get_session()) as session:
            canonicals = session.exec(
                select(models.StartupCanonical).where(models.StartupCanonical.run_id == run_id)
            ).all()

            for canonical in canonicals:
                signals = self._load_signals(session, canonical.id)
                breakdown = self._compute_breakdown(signals)
                total = sum(breakdown.values())

                existing = session.exec(
                    select(models.MomentumScore).where(models.MomentumScore.canonical_id == canonical.id)
                ).first()
                payload = json.dumps(breakdown)
                if existing:
                    existing.total_score = total
                    existing.breakdown = payload
                    session.add(existing)
                else:
                    session.add(
                        models.MomentumScore(
                            canonical_id=canonical.id,
                            run_id=run_id,
                            total_score=total,
                            breakdown=payload,
                        )
                    )

            session.commit()

    def _load_signals(self, session: Session, canonical_id: int) -> Dict[str, Dict]:
        records = session.exec(
            select(models.StartupSignal).where(models.StartupSignal.canonical_id == canonical_id)
        ).all()
        data: Dict[str, Dict] = {}
        for record in records:
            try:
                data[record.provider] = json.loads(record.payload)
            except Exception:
                continue
        return data

    def _compute_breakdown(self, signals: Dict[str, Dict]) -> Dict[str, float]:
        def clamp(value: float) -> float:
            return max(0.0, min(value, 1.0))

        github = signals.get("github", {})
        product = signals.get("product_hunt", {})
        hn = signals.get("hacker_news", {})
        app = signals.get("app_store", {})
        news = signals.get("news", {})

        funding = clamp(self._recent_funding_score(signals)) * self.weights.funding
        news_velocity = clamp((news.get("articles_90d", 0) / 20.0)) * self.weights.news_velocity
        github_score = clamp((github.get("stars", 0) or 0) / 5000.0) * self.weights.github
        user_traction = clamp(((app.get("rating_count", 0) or 0) / 1000.0)) * self.weights.user_traction
        business = clamp(self._business_signal_score(signals)) * self.weights.business_signals
        search_vis = clamp(self._search_signal_score(signals)) * self.weights.search_visibility
        product_update = clamp(self._product_update_score(app)) * self.weights.product_update
        social_buzz = clamp(((hn.get("top_story_points", 0) or 0) / 200.0)) * self.weights.social_buzz

        return {
            "funding": round(funding, 4),
            "news_velocity": round(news_velocity, 4),
            "github": round(github_score, 4),
            "user_traction": round(user_traction, 4),
            "business_signals": round(business, 4),
            "search_visibility": round(search_vis, 4),
            "product_update": round(product_update, 4),
            "social_buzz": round(social_buzz, 4),
        }

    def _recent_funding_score(self, signals: Dict[str, Dict]) -> float:
        # Placeholder: funding info lives in primary extraction traction/funding JSONs.
        # Without structured funding mention we return 0.
        return 0.0

    def _business_signal_score(self, signals: Dict[str, Dict]) -> float:
        product = signals.get("product_hunt", {})
        votes = product.get("votes") if product else 0
        if not votes:
            return 0.0
        return min(votes / 500.0, 1.0)

    def _search_signal_score(self, signals: Dict[str, Dict]) -> float:
        news = signals.get("news", {})
        return min((news.get("articles_90d", 0) or 0) / 50.0, 1.0)

    def _product_update_score(self, app_signal: Dict[str, Dict]) -> float:
        if not app_signal or not app_signal.get("last_update"):
            return 0.0
        dt = dateparser.parse(app_signal["last_update"])
        if not dt:
            return 0.0
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        now = datetime.now(timezone.utc)
        days = max((now - dt).days, 0)
        return max(0.0, 1 - (days / 180.0))

