"""
SerpAPI search provider
"""
import os
import httpx
import logging
from typing import List
from gsr_worker.search.base import SearchProvider, SearchResult
from gsr_worker.search.providers._helpers import clean_api_key

logger = logging.getLogger(__name__)


class SerpAPIProvider(SearchProvider):
    """SerpAPI search provider implementation"""
    
    def __init__(self):
        self.api_key = clean_api_key(os.getenv("SERPAPI_KEY"))
        self.base_url = "https://serpapi.com/search"
    
    def is_available(self) -> bool:
        return self.api_key is not None
    
    async def search(self, query: str, lang: str = "en", max_results: int = 10) -> List[SearchResult]:
        """Search using SerpAPI"""
        if not self.is_available():
            return []
        
        try:
            async with httpx.AsyncClient() as client:
                params = {
                    "q": query,
                    "api_key": self.api_key,
                    "hl": lang,
                    "num": max_results
                }
                response = await client.get(self.base_url, params=params, timeout=30.0)
                response.raise_for_status()
                data = response.json()
                
                results = []
                for idx, item in enumerate(data.get("organic_results", [])[:max_results]):
                    results.append(SearchResult(
                        url=item.get("link", ""),
                        title=item.get("title", ""),
                        snippet=item.get("snippet", ""),
                        rank=idx + 1
                    ))
                
                return results
        except Exception as e:
            logger.error(f"SerpAPI search error: {e}")
            return []


