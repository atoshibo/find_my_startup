"""
Brave Search API provider
"""
import os
import httpx
import logging
from typing import List
from gsr_worker.search.base import SearchProvider, SearchResult
from gsr_worker.search.providers._helpers import clean_api_key

logger = logging.getLogger(__name__)


class BraveProvider(SearchProvider):
    """Brave Search API provider implementation"""
    
    def __init__(self):
        self.api_key = clean_api_key(os.getenv("BRAVE_API_KEY"))
        self.base_url = "https://api.search.brave.com/res/v1/web/search"
    
    def is_available(self) -> bool:
        return self.api_key is not None
    
    async def search(self, query: str, lang: str = "en", max_results: int = 10) -> List[SearchResult]:
        """Search using Brave Search API"""
        if not self.is_available():
            return []
        
        try:
            async with httpx.AsyncClient() as client:
                headers = {
                    "X-Subscription-Token": self.api_key,
                    "Accept": "application/json"
                }
                params = {
                    "q": query,
                    "count": max_results,
                    "search_lang": lang
                }
                response = await client.get(self.base_url, headers=headers, params=params, timeout=30.0)
                response.raise_for_status()
                data = response.json()
                
                results = []
                for idx, item in enumerate(data.get("web", {}).get("results", [])[:max_results]):
                    results.append(SearchResult(
                        url=item.get("url", ""),
                        title=item.get("title", ""),
                        snippet=item.get("description", ""),
                        rank=idx + 1
                    ))
                
                return results
        except Exception as e:
            logger.error(f"Brave search error: {e}")
            return []


