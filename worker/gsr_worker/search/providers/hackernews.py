"""
Hacker News (Algolia) search provider.
Provides a keyless fallback to keep the pipeline functional.
"""
from __future__ import annotations

import httpx
import logging
from typing import List

from gsr_worker.search.base import SearchProvider, SearchResult

logger = logging.getLogger(__name__)


class HackerNewsProvider(SearchProvider):
    """Searches Hacker News stories via the public Algolia API."""

    API_URL = "https://hn.algolia.com/api/v1/search"

    def is_available(self) -> bool:  # pragma: no cover - trivial
        return True

    async def search(self, query: str, lang: str = "en", max_results: int = 10) -> List[SearchResult]:
        params = {
            "query": query,
            "tags": "story",
            "hitsPerPage": max_results,
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(self.API_URL, params=params)
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            logger.error("HackerNews search error: %s", exc)
            return []

        results: List[SearchResult] = []
        for idx, hit in enumerate(data.get("hits", [])[:max_results]):
            url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
            title = hit.get("title") or "Hacker News discussion"
            snippet = hit.get("story_text") or hit.get("comment_text") or ""
            results.append(
                SearchResult(
                    url=url,
                    title=title,
                    snippet=snippet[:300],
                    rank=idx + 1,
                )
            )
        return results

