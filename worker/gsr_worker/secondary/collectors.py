"""
Secondary signal collectors for publicly available momentum indicators.
Each collector returns a JSON-serialisable dict or None if data unavailable.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Optional, Dict, Any

import httpx
import feedparser
import dateparser
from urllib.parse import quote_plus


def _get_query_term(canonical: Dict[str, Any]) -> str:
    return (canonical.get("query_term") or canonical.get("canonical_name") or "").strip()


class SecondaryCollector:
    provider: str = "base"

    def is_available(self) -> bool:  # pragma: no cover - simple boolean
        return True

    async def collect(self, canonical: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError


class GitHubCollector(SecondaryCollector):
    provider = "github"

    def __init__(self):
        self.token = os.getenv("GITHUB_TOKEN")

    def is_available(self) -> bool:
        return True  # public unauth search still possible

    async def collect(self, canonical: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        company = _get_query_term(canonical)
        if not company:
            return None
        query = quote_plus(company[:60])
        headers = {"Accept": "application/vnd.github+json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        url = f"https://api.github.com/search/repositories?q={query}&per_page=1&sort=stars"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code >= 400:
                return None
            data = resp.json()
            items = data.get("items") or []
            if not items:
                return None
            repo = items[0]
            return {
                "repo_name": repo.get("full_name"),
                "stars": repo.get("stargazers_count"),
                "forks": repo.get("forks_count"),
                "open_issues": repo.get("open_issues_count"),
                "pushed_at": repo.get("pushed_at"),
            }


class ProductHuntCollector(SecondaryCollector):
    provider = "product_hunt"

    def __init__(self):
        self.api_key = os.getenv("PRODUCT_HUNT_TOKEN")

    def is_available(self) -> bool:
        return bool(self.api_key)

    async def collect(self, canonical: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self.api_key:
            return None
        name = _get_query_term(canonical)
        if not name:
            return None
        payload = {
            "query": """
            query($term: String!) {
              posts(search: $term, first: 1) {
                edges { node { name tagline votesCount createdAt } }
              }
            }
            """,
            "variables": {"term": name},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://api.producthunt.com/v2/api/graphql", json=payload, headers=headers
            )
            if resp.status_code >= 400:
                return None
            data = resp.json()
            edges = (
                data.get("data", {})
                .get("posts", {})
                .get("edges", [])
            )
            if not edges:
                return None
            node = edges[0]["node"]
            return {
                "name": node.get("name"),
                "tagline": node.get("tagline"),
                "votes": node.get("votesCount"),
                "created_at": node.get("createdAt"),
            }


class HackerNewsCollector(SecondaryCollector):
    provider = "hacker_news"

    async def collect(self, canonical: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        name = _get_query_term(canonical)
        if not name:
            return None
        url = f"https://hn.algolia.com/api/v1/search?query={name}&tags=story"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url)
            if resp.status_code >= 400:
                return None
            data = resp.json()
            hits = data.get("hits", [])
            if not hits:
                return None
            recent_hits = [
                h for h in hits if h.get("created_at_i", 0) > time.time() - 3600 * 24 * 180
            ]
            top_hit = max(recent_hits, key=lambda h: h.get("points", 0), default=hits[0])
            return {
                "stories_last_6m": len(recent_hits),
                "top_story_title": top_hit.get("title"),
                "top_story_points": top_hit.get("points", 0),
            }


class AppStoreCollector(SecondaryCollector):
    provider = "app_store"

    async def collect(self, canonical: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        name = _get_query_term(canonical)
        if not name:
            return None
        url = f"https://itunes.apple.com/search?term={name}&entity=software&limit=1"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url)
            if resp.status_code >= 400:
                return None
            results = resp.json().get("results", [])
            if not results:
                return None
            app = results[0]
            return {
                "app_name": app.get("trackName"),
                "average_rating": app.get("averageUserRating"),
                "rating_count": app.get("userRatingCount"),
                "last_update": app.get("currentVersionReleaseDate"),
            }


class NewsCollector(SecondaryCollector):
    provider = "news"

    RSS_SOURCES = [
        "https://news.google.com/rss/search?q={query}",
    ]

    async def collect(self, canonical: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        query = _get_query_term(canonical)
        if not query:
            return None
        total_articles = 0
        newest = None
        for template in self.RSS_SOURCES:
            feed_url = template.format(query=query.replace(" ", "+"))
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:20]:
                dt = dateparser.parse(entry.get("published", ""))
                if not dt:
                    continue
                if (time.time() - dt.timestamp()) < 3600 * 24 * 90:
                    total_articles += 1
                    if not newest or dt > newest:
                        newest = dt
        if total_articles == 0:
            return None
        return {
            "articles_90d": total_articles,
            "latest_article": newest.isoformat() if newest else None,
        }


class CorporateCollector(SecondaryCollector):
    provider = "corporate"

    async def collect(self, canonical: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        # Placeholder for OpenCorporates or similar API.
        # Without API keys we cannot query, so return None.
        return None

