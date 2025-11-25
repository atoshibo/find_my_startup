"""
Replicability scoring using the configured LLM (default Mistral).
"""
from __future__ import annotations

import json
import logging
from typing import Dict

from sqlmodel import Session, select

from gsr_worker.db import models
from gsr_worker.db.database import get_session
from gsr_worker.extract.llm_clients import get_llm_client, ChatMessage

logger = logging.getLogger(__name__)


class ReplicabilityScorer:
    def __init__(self):
        try:
            self.llm = get_llm_client()
        except Exception as exc:
            logger.warning("LLM client unavailable for replicability scoring: %s", exc)
            self.llm = None

    async def score_run(self, run_id: int):
        with next(get_session()) as session:
            canonicals = session.exec(
                select(models.StartupCanonical).where(models.StartupCanonical.run_id == run_id)
            ).all()

            for canonical in canonicals:
                summary = canonical.summary or ""
                momentum = session.exec(
                    select(models.MomentumScore).where(models.MomentumScore.canonical_id == canonical.id)
                ).first()
                context = {
                    "name": canonical.canonical_name,
                    "summary": summary,
                    "momentum": json.loads(momentum.breakdown) if momentum else {},
                }

                if self.llm:
                    score, reasoning = await self._score_with_llm(context)
                else:
                    score, reasoning = self._heuristic_score(context)

                can_build = score > 0.55
                existing = session.exec(
                    select(models.ReplicabilityScore).where(models.ReplicabilityScore.canonical_id == canonical.id)
                ).first()
                if existing:
                    existing.score = score
                    existing.can_build_under_100k = can_build
                    existing.reasoning = reasoning
                    session.add(existing)
                else:
                    session.add(
                        models.ReplicabilityScore(
                            canonical_id=canonical.id,
                            run_id=run_id,
                            score=score,
                            can_build_under_100k=can_build,
                            reasoning=reasoning,
                        )
                    )

            session.commit()

    async def _score_with_llm(self, context: Dict) -> tuple[float, str]:
        messages = [
            ChatMessage(
                role="system",
                content=(
                    "You are a venture analyst. Estimate how feasible it is to replicate the described startup with "
                    "a 100k EUR budget, considering engineering complexity, go-to-market cost, and defensibility. "
                    "Respond with JSON: {\"score\": float 0-1, \"reasoning\": string}."
                ),
            ),
            ChatMessage(role="user", content=json.dumps(context)),
        ]
        try:
            response = await self.llm.chat(
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.2,
                max_tokens=600,
            )
            data = json.loads(response)
            score = float(data.get("score", 0))
            reasoning = data.get("reasoning", "")
            return max(0.0, min(score, 1.0)), reasoning
        except Exception as exc:  # pragma: no cover - network errors
            logger.warning("Replicability LLM request failed: %s", exc)
            return self._heuristic_score(context)

    def _heuristic_score(self, context: Dict) -> tuple[float, str]:
        """
        Heuristic replicability scoring with documented rules.
        
        Rules:
        - B2B SaaS → higher score (+0.2)
        - Clear niche problem → higher score (+0.1)
        - Simple web/SaaS MVP → higher score (+0.15)
        - Deep infra/hardware/regulated pharma → lower score (-0.3)
        - Complex AI/ML (without clear MVP path) → lower score (-0.15)
        - GitHub activity suggests open-source approach → higher score (+0.05)
        
        can_build_under_100k threshold: score > 0.55
        """
        summary = context.get("summary", "").lower()
        name = context.get("name", "").lower()
        momentum = context.get("momentum", {})
        
        score = 0.5  # Base score
        
        # Positive factors (easier to replicate)
        # B2B SaaS indicators
        b2b_saas_indicators = ["b2b", "saas", "subscription", "enterprise", "api", "platform"]
        if any(indicator in summary or indicator in name for indicator in b2b_saas_indicators):
            score += 0.2
            reasoning_parts = ["B2B SaaS model"]
        else:
            reasoning_parts = []
        
        # Clear niche problem
        niche_indicators = ["for", "help", "solve", "enable", "automate", "streamline"]
        if any(indicator in summary for indicator in niche_indicators):
            score += 0.1
            reasoning_parts.append("clear niche")
        
        # Simple web/SaaS MVP
        simple_indicators = ["web app", "webapp", "dashboard", "tool", "software", "app"]
        if any(indicator in summary for indicator in simple_indicators):
            score += 0.15
            reasoning_parts.append("simple MVP")
        
        # Negative factors (harder to replicate)
        # Deep infrastructure
        infra_heavy = any(keyword in summary for keyword in [
            "hardware", "factory", "robotics", "manufacturing", "physical", "logistics",
            "supply chain", "warehouse", "fleet"
        ])
        if infra_heavy:
            score -= 0.3
            reasoning_parts.append("infrastructure-heavy")
        
        # Regulated industries
        regulated = any(keyword in summary for keyword in [
            "pharma", "pharmaceutical", "medical device", "fda", "regulated", "compliance-heavy",
            "biotech", "clinical trial"
        ])
        if regulated:
            score -= 0.25
            reasoning_parts.append("regulated industry")
        
        # Complex AI/ML (but allow if it's clearly MVP-able)
        tech_complex = any(keyword in summary for keyword in [
            "ai", "machine learning", "ml", "deep learning", "neural network",
            "blockchain", "crypto", "embedded", "iot", "quantum"
        ])
        # Only penalize if it's not clearly a simple SaaS wrapper
        if tech_complex and "saas" not in summary and "api" not in summary:
            score -= 0.15
            reasoning_parts.append("complex tech")
        
        # GitHub activity suggests open-source approach (easier to replicate)
        if momentum and momentum.get("github", 0) > 0.05:
            score += 0.05
            reasoning_parts.append("open-source approach")
        
        # Clamp score
        score = max(0.0, min(score, 1.0))
        
        reasoning = "Heuristic: " + ", ".join(reasoning_parts) if reasoning_parts else "Heuristic: base score"
        return score, reasoning

