"""
GitHub search provider (free API with rate limits)
"""
import os
import httpx
import logging
from typing import List
from gsr_worker.search.base import SearchProvider, SearchResult

logger = logging.getLogger(__name__)


class GitHubProvider(SearchProvider):
    """Searches GitHub repositories via the public REST API."""
    
    API_URL = "https://api.github.com/search/repositories"
    
    def __init__(self):
        # GitHub API allows unauthenticated requests but with lower rate limits
        # Using a token increases rate limit from 60 to 5000 requests/hour
        self.token = os.getenv("GITHUB_TOKEN")  # Optional
        self.headers = {}
        if self.token:
            self.headers["Authorization"] = f"token {self.token}"
    
    def is_available(self) -> bool:
        return True  # Always available, but rate-limited without token
    
    async def search(self, query: str, lang: str = "en", max_results: int = 10) -> List[SearchResult]:
        """
        Search GitHub repositories
        Query format: "startup" OR "saas" language:python
        """
        # Enhance query for startup-related searches
        enhanced_query = f"{query} stars:>10"
        
        params = {
            "q": enhanced_query,
            "sort": "stars",
            "order": "desc",
            "per_page": min(max_results, 30),  # GitHub API limit
        }
        
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    self.API_URL,
                    params=params,
                    headers=self.headers
                )
                
                # Handle rate limiting
                if response.status_code == 403:
                    rate_limit_remaining = response.headers.get("X-RateLimit-Remaining", "0")
                    logger.warning(
                        "GitHub API rate limit reached (remaining: %s). "
                        "Consider setting GITHUB_TOKEN for higher limits.",
                        rate_limit_remaining
                    )
                    return []
                
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            logger.error("GitHub search error: %s", exc)
            return []
        
        results: List[SearchResult] = []
        for idx, repo in enumerate(data.get("items", [])[:max_results]):
            url = repo.get("html_url", "")
            title = repo.get("full_name", "")
            description = repo.get("description", "")
            
            # Create snippet from description and metadata
            snippet_parts = []
            if description:
                snippet_parts.append(description[:200])
            if repo.get("language"):
                snippet_parts.append(f"Language: {repo['language']}")
            if repo.get("stargazers_count", 0) > 0:
                snippet_parts.append(f"⭐ {repo['stargazers_count']} stars")
            
            snippet = " | ".join(snippet_parts)
            
            results.append(
                SearchResult(
                    url=url,
                    title=title,
                    snippet=snippet[:300],
                    rank=idx + 1,
                )
            )
        return results

