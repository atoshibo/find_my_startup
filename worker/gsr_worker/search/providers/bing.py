"""
Bing Web Search API provider
"""
import os
import httpx
import logging
from typing import List
from gsr_worker.search.base import SearchProvider, SearchResult
from gsr_worker.search.providers._helpers import clean_api_key

logger = logging.getLogger(__name__)


class BingProvider(SearchProvider):
    """Bing Web Search API provider implementation"""
    
    def __init__(self):
        self.api_key = clean_api_key(os.getenv("BING_API_KEY"))
        self.base_url = "https://api.bing.microsoft.com/v7.0/search"
    
    def is_available(self) -> bool:
        return self.api_key is not None
    
    async def search(self, query: str, lang: str = "en", max_results: int = 10) -> List[SearchResult]:
        """Search using Bing Web Search API"""
        if not self.is_available():
            return []
        
        try:
            async with httpx.AsyncClient() as client:
                headers = {
                    "Ocp-Apim-Subscription-Key": self.api_key
                }
                params = {
                    "q": query,
                    "count": max_results,
                    "mkt": f"{lang}-{lang.upper()}" if len(lang) == 2 else "en-US"
                }
                response = await client.get(self.base_url, headers=headers, params=params, timeout=30.0)
                response.raise_for_status()
                data = response.json()
                
                results = []
                for idx, item in enumerate(data.get("webPages", {}).get("value", [])[:max_results]):
                    results.append(SearchResult(
                        url=item.get("url", ""),
                        title=item.get("name", ""),
                        snippet=item.get("snippet", ""),
                        rank=idx + 1
                    ))
                
                return results
        except Exception as e:
            logger.error(f"Bing search error: {e}")
            return []


