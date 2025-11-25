"""
Tavily search provider
"""
import os
import httpx
import logging
from typing import List
from gsr_worker.search.base import SearchProvider, SearchResult
from gsr_worker.search.providers._helpers import clean_api_key

logger = logging.getLogger(__name__)


class TavilyProvider(SearchProvider):
    """Tavily search provider implementation"""
    
    def __init__(self):
        self.api_key = clean_api_key(os.getenv("TAVILY_API_KEY"))
        self.base_url = "https://api.tavily.com/search"
    
    def is_available(self) -> bool:
        return self.api_key is not None
    
    async def search(self, query: str, lang: str = "en", max_results: int = 10) -> List[SearchResult]:
        """Search using Tavily"""
        if not self.is_available():
            return []
        
        try:
            async with httpx.AsyncClient() as client:
                payload = {
                    "api_key": self.api_key,
                    "query": query,
                    "max_results": max_results,
                    "search_depth": "basic"
                }
                response = await client.post(self.base_url, json=payload, timeout=30.0)
                response.raise_for_status()
                data = response.json()
                
                results = []
                for idx, item in enumerate(data.get("results", [])[:max_results]):
                    results.append(SearchResult(
                        url=item.get("url", ""),
                        title=item.get("title", ""),
                        snippet=item.get("content", "")[:200],  # Truncate snippet
                        rank=idx + 1
                    ))
                
                return results
        except Exception as e:
            logger.error(f"Tavily search error: {e}")
            return []


