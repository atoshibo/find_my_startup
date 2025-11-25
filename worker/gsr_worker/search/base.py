"""
Base classes for search providers
"""
from abc import ABC, abstractmethod
from typing import List
from dataclasses import dataclass


@dataclass
class SearchResult:
    """Represents a single search result"""
    url: str
    title: str
    snippet: str = ""
    rank: int = 0


class SearchProvider(ABC):
    """Base class for search providers"""
    
    @abstractmethod
    async def search(self, query: str, lang: str, max_results: int = 10) -> List[SearchResult]:
        """
        Perform a search query
        Returns list of SearchResult objects
        """
        pass
    
    @abstractmethod
    def is_available(self) -> bool:
        """Check if provider is available (has API key, etc.)"""
        pass


