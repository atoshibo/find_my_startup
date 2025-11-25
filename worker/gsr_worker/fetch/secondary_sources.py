"""
Fetch secondary public sources when primary page is blocked.
Approved sources: GitHub (public repositories) and Apple App Store listings.
"""
import logging
import os
from typing import Optional, Dict
from urllib.parse import quote_plus

import httpx

logger = logging.getLogger(__name__)

GITHUB_ENABLED = os.getenv("ENABLE_GITHUB_COLLECTOR", "true").lower() == "true"
APPLE_ENABLED = os.getenv("ENABLE_APPSTORE_COLLECTOR", "true").lower() == "true"


class SecondarySourceFetcher:
    """Fetches information from approved public sources."""

    @staticmethod
    async def fetch_alternative(startup_name: str) -> Optional[Dict]:
        """Try multiple approved public sources."""
        if not startup_name:
            return None

        if GITHUB_ENABLED:
            github = await SecondarySourceFetcher._fetch_github(startup_name)
            if github:
                return github

        if APPLE_ENABLED:
            apple = await SecondarySourceFetcher._fetch_apple_store(startup_name)
            if apple:
                return apple

        return None

    @staticmethod
    async def _fetch_github(startup_name: str) -> Optional[Dict]:
        """Search GitHub repositories for the startup name."""
        try:
            query = quote_plus(startup_name)
            url = f"https://api.github.com/search/repositories?q={query}&per_page=1&sort=stars"
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers={"Accept": "application/vnd.github+json"})
                response.raise_for_status()
                data = response.json()
                items = data.get("items", [])
                if not items:
                    return None

                repo = items[0]
                description = repo.get("description") or ""
                owner = repo.get("owner", {}).get("login", "")
                html_url = repo.get("html_url")

                return {
                    "startup_name": startup_name,
                    "concept_label": "Open-source presence",
                    "sector": "Developer Tools" if "api" in description.lower() else None,
                    "short_description": description or f"GitHub repository by {owner}",
                    "traction_signals": {"github_stars": repo.get("stargazers_count")},
                    "funding_signals": {},
                    "price_or_business_model": "Open-source / GitHub",
                    "geo": None,
                    "source_urls": [html_url] if html_url else [],
                    "confidence_score": 0.4
                }
        except Exception as exc:
            logger.debug(f"GitHub secondary source failed: {exc}")
            return None

    @staticmethod
    async def _fetch_apple_store(startup_name: str) -> Optional[Dict]:
        """Search Apple App Store public API."""
        try:
            query = quote_plus(startup_name)
            url = f"https://itunes.apple.com/search?term={query}&entity=software&limit=1"
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url)
                response.raise_for_status()
                data = response.json()
                results = data.get("results", [])
                if not results:
                    return None

                app = results[0]
                return {
                    "startup_name": startup_name,
                    "concept_label": "Mobile application",
                    "sector": "Mobile Software",
                    "short_description": app.get("description", "")[:300],
                    "traction_signals": {"app_store_rating": app.get("averageUserRating")},
                    "funding_signals": {},
                    "price_or_business_model": app.get("formattedPrice"),
                    "geo": app.get("country"),
                    "source_urls": [app.get("trackViewUrl")] if app.get("trackViewUrl") else [],
                    "confidence_score": 0.35
                }
        except Exception as exc:
            logger.debug(f"Apple App Store secondary source failed: {exc}")
            return None


