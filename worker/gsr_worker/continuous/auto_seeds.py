"""
Automatic topic generation for continuous discovery mode.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Sequence

import feedparser  # type: ignore
import httpx
from bs4 import BeautifulSoup
from rapidfuzz import fuzz

from gsr_worker import settings
from gsr_worker.extract.llm_clients import BaseLLMClient, ChatMessage, get_llm_client

logger = logging.getLogger(__name__)

TOPIC_LIBRARY_PATH = Path(__file__).with_name("topic_library.json")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/118.0 Safari/537.36"
)


@dataclass
class SeedCandidate:
    source: str
    title: str
    summary: str | None = None

    def to_prompt_line(self) -> str:
        summary_part = f" — {self.summary.strip()}" if self.summary else ""
        return f"[{self.source}] {self.title.strip()}{summary_part}"


class AutoSeedGenerator:
    """Generate short concept topics from public feeds plus a topic library fallback."""

    def __init__(
        self,
        max_topics: int | None = None,
        sources: Sequence[str] | None = None,
    ):
        self.max_topics = max_topics or settings.AUTO_SEED_MAX_TOPICS
        self.sources = [s.lower() for s in (sources or settings.AUTO_SEED_SOURCES)]
        self._llm_client: BaseLLMClient | None = None

    async def generate_topics(self) -> List[str]:
        """Generate deduplicated topics suitable for a discovery run."""
        candidates: List[SeedCandidate] = []

        for source in self.sources:
            fetcher = getattr(self, f"_fetch_{source}_topics", None)
            if not fetcher:
                logger.debug("No auto-seed fetcher for source=%s", source)
                continue
            try:
                fetched = await fetcher()
                candidates.extend(fetched)
            except Exception as exc:  # pragma: no cover - network/weather dependent
                logger.warning("Auto-seed source %s failed: %s", source, exc)

        if not candidates:
            logger.warning("Auto seed sources empty; falling back to topic library")
            return self._library_fallback()[: self.max_topics]

        llm_topics = await self._llm_topics(candidates)
        if not llm_topics:
            llm_topics = self._heuristic_topics(candidates)

        deduped = self._deduplicate(llm_topics)

        if len(deduped) < self.max_topics // 2:
            # Mix with curated topics to keep list healthy
            curated = self._library_fallback()
            for topic in curated:
                if topic not in deduped:
                    deduped.append(topic)
                if len(deduped) >= self.max_topics:
                    break

        return deduped[: self.max_topics]

    async def _llm_topics(self, candidates: Sequence[SeedCandidate]) -> List[str]:
        if not candidates:
            return []

        if self._llm_client is None:
            try:
                self._llm_client = get_llm_client()
            except ValueError:
                logger.info("LLM client unavailable for auto seeds; using heuristics")
                return []

        prompt_lines = "\n".join(
            cand.to_prompt_line() for cand in candidates[:80]
        )
        messages = [
            ChatMessage(
                role="system",
                content=(
                    "Extract concise English startup search topics (max 6 words each). "
                    "Focus on product concepts that indicate momentum or replicability. "
                    "Respond with valid JSON: {\"topics\": [\"topic\", ...]}."
                ),
            ),
            ChatMessage(
                role="user",
                content=(
                    f"Entries:\n{prompt_lines}\n\n"
                    f"Return up to {self.max_topics} distinct topics."
                ),
            ),
        ]

        try:
            response = await self._llm_client.chat(
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.2,
                max_tokens=800,
            )
            parsed = json.loads(response)
            topics = parsed.get("topics", [])
            if isinstance(topics, list):
                return [self._clean_phrase(str(topic)) for topic in topics if topic]
        except Exception as exc:  # pragma: no cover - depends on network
            logger.warning("Auto seed LLM extraction failed: %s", exc)
        return []

    def _heuristic_topics(self, candidates: Sequence[SeedCandidate]) -> List[str]:
        topics: List[str] = []
        for cand in candidates:
            topic = self._clean_phrase(cand.title)
            if topic:
                topics.append(topic)
        return topics

    def _deduplicate(self, topics: Iterable[str]) -> List[str]:
        unique: List[str] = []
        for topic in topics:
            normalized = topic.lower()
            if not normalized:
                continue
            if any(fuzz.partial_ratio(normalized, existing.lower()) >= 85 for existing in unique):
                continue
            unique.append(topic)
        return unique

    def _clean_phrase(self, text: str) -> str:
        text = re.sub(r"[\|\-\(\)\[\]]", " ", text)
        text = re.sub(r"\s+", " ", text)
        text = text.strip()
        # Keep it short for query templates
        return text[:80]

    def _library_fallback(self) -> List[str]:
        if not TOPIC_LIBRARY_PATH.exists():
            logger.error("Topic library missing at %s", TOPIC_LIBRARY_PATH)
            return []
        try:
            data = json.loads(TOPIC_LIBRARY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(item) for item in data if item]
        except Exception as exc:  # pragma: no cover - file corruption path
            logger.error("Failed to read topic library: %s", exc)
        return []

    async def _fetch_producthunt_topics(self) -> List[SeedCandidate]:
        rss_url = "https://www.producthunt.com/feed"
        entries = await self._fetch_rss_entries(rss_url)
        return [SeedCandidate("ProductHunt", entry.title, entry.get("summary")) for entry in entries]

    async def _fetch_hn_topics(self) -> List[SeedCandidate]:
        url = "https://hn.algolia.com/api/v1/search_by_date?tags=story&numericFilters=points>50"
        async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            payload = resp.json()
        hits = payload.get("hits", [])
        candidates: List[SeedCandidate] = []
        for hit in hits[:60]:
            title = hit.get("title") or hit.get("story_title")
            if not title:
                continue
            candidates.append(SeedCandidate("HackerNews", title, hit.get("story_text")))
        return candidates

    async def _fetch_github_topics(self) -> List[SeedCandidate]:
        url = "https://github.com/trending?since=daily"
        async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            html = resp.text
        soup = BeautifulSoup(html, "lxml")
        candidates: List[SeedCandidate] = []
        for link in soup.select("article h2 a")[:40]:
            repo_text = " ".join(link.get_text(strip=True).split())
            if repo_text:
                candidates.append(
                    SeedCandidate("GitHub", f"{repo_text} developer tools", "Trending open-source momentum")
                )
        return candidates

    async def _fetch_news_topics(self) -> List[SeedCandidate]:
        feeds = [
            "https://feeds.feedburner.com/TechCrunch/startups",
            "https://www.theverge.com/rss/tech",
            "https://www.eu-startups.com/feed/",
        ]
        candidates: List[SeedCandidate] = []
        for rss in feeds:
            entries = await self._fetch_rss_entries(rss, limit=25)
            for entry in entries:
                candidates.append(SeedCandidate("News", entry.title, entry.get("summary")))
        return candidates

    async def _fetch_rss_entries(self, url: str, limit: int = 40):
        async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            text = resp.text
        # feedparser is synchronous; run parsing in executor to avoid blocking loop
        loop = asyncio.get_event_loop()
        parsed = await loop.run_in_executor(None, feedparser.parse, text)
        return parsed.entries[:limit]

