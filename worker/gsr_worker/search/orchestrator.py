"""
Search orchestrator - coordinates multiple search providers
"""
import asyncio
import logging
import hashlib
import json
from typing import List, Set, Tuple
from sqlmodel import Session, select
from gsr_worker.db.database import get_session
from gsr_worker.db import models
from gsr_worker.search.query_generator import QueryGenerator
from gsr_worker.search.providers import (
    SerpAPIProvider,
    TavilyProvider,
    BraveProvider,
    BingProvider,
    HackerNewsProvider,
    GitHubProvider,
)
from gsr_worker.search.base import SearchResult
from gsr_worker import settings

logger = logging.getLogger(__name__)


class SearchOrchestrator:
    """Orchestrates search across multiple providers"""
    
    def __init__(self):
        self.query_generator = QueryGenerator()
        
        # Define all providers
        all_providers = [
            SerpAPIProvider(),
            TavilyProvider(),
            BraveProvider(),
            BingProvider(),
            HackerNewsProvider(),
            GitHubProvider(),
        ]
        
        # Filter providers based on FREE_MODE
        if settings.FREE_MODE:
            # In free mode, only use providers that don't require paid API keys
            free_providers = [
                HackerNewsProvider(),
                GitHubProvider(),
            ]
            self.providers = free_providers
            logger.info(
                "FREE_MODE enabled: Using only free providers (HN Algolia, GitHub). "
                "Paid providers (SerpAPI, Tavily, Brave, Bing) are disabled."
            )
        else:
            # In paid mode, use all providers that are available
            self.providers = all_providers
            logger.info("FREE_MODE disabled: Using all available providers")
        
        # Filter to only available providers
        self.available_providers = [p for p in self.providers if p.is_available()]
        
        if not self.available_providers:
            # Last resort fallback
            fallback = HackerNewsProvider()
            self.available_providers = [fallback]
            logger.warning(
                "No configured API search provider available; falling back to %s",
                fallback.__class__.__name__,
            )
        else:
            provider_names = [p.__class__.__name__ for p in self.available_providers]
            logger.info(
                "Using %s search provider(s): %s",
                len(self.available_providers),
                ", ".join(provider_names)
            )
        
        self.search_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_SEARCHES)
    
    async def process_run(
        self,
        run_id: int,
        seed_topics: List[str],
        core_languages: List[str],
        explore_languages: List[str],
        max_pages_per_query: int,
    ):
        """Process search for a discovery run"""
        # In free mode, reduce max_pages_per_query to avoid rate limits
        if settings.FREE_MODE:
            max_pages_per_query = min(max_pages_per_query, 5)
            logger.info(
                "FREE_MODE: Limiting max_pages_per_query to %s",
                max_pages_per_query
            )
        with next(get_session()) as session:
            run = session.get(models.Run, run_id)
            if not run:
                raise ValueError(f"Run {run_id} not found")
            
            # Generate queries
            queries = self.query_generator.generate_queries(seed_topics, core_languages, explore_languages)
            
            # In free mode, limit query count to avoid hitting rate limits
            if settings.FREE_MODE and len(queries) > 100:
                logger.info(
                    "FREE_MODE: Limiting queries from %s to 100 to avoid rate limits",
                    len(queries)
                )
                queries = queries[:100]
            
            logger.info(
                "Generated %s queries for run %s across core=%s explore=%s",
                len(queries),
                run_id,
                core_languages,
                explore_languages,
            )
            
            # Track seen URLs for deduplication
            seen_urls: Set[str] = set()
            seen_hashes: Set[str] = set()
            
            # Process each query
            for query_text, lang in queries:
                # Create search query record
                search_query = models.SearchQuery(
                    run_id=run_id,
                    query_text=query_text,
                    language=lang
                )
                session.add(search_query)
                session.commit()
                session.refresh(search_query)
                
                # Search across all available providers
                provider_tasks = [
                    asyncio.create_task(
                        self._search_with_provider(provider, query_text, lang, max_pages_per_query)
                    )
                    for provider in self.available_providers
                ]
                all_results = []
                provider_outputs = await asyncio.gather(*provider_tasks, return_exceptions=True)

                for output in provider_outputs:
                    if isinstance(output, Exception):
                        logger.error("Search provider error: %s", output)
                        continue
                    provider_name, results = output
                    for result in results:
                        all_results.append((provider_name, result))
                
                # Deduplicate results
                for provider_name, result in all_results:
                    # Normalize URL
                    url = result.url.strip()
                    if not url or url in seen_urls:
                        continue
                    
                    # Create content hash for further deduplication
                    content_hash = hashlib.md5(
                        f"{url}{result.title}{result.snippet}".encode()
                    ).hexdigest()
                    
                    if content_hash in seen_hashes:
                        continue
                    
                    seen_urls.add(url)
                    seen_hashes.add(content_hash)
                    
                    # Detect language from snippet for expansion
                    if result.snippet:
                        detected_lang = self.query_generator.detect_language_from_text(result.snippet)
                    
                    # Create search result record
                    search_result = models.SearchResult(
                        query_id=search_query.id,
                        url=url,
                        title=result.title,
                        snippet=result.snippet,
                        rank=result.rank,
                        provider=provider_name,
                        content_hash=content_hash
                    )
                    session.add(search_result)
                
                session.commit()
            
            # Expand queries for newly detected languages
            new_queries = self.query_generator.expand_queries_for_detected_languages(queries, seed_topics)
            if new_queries:
                logger.info(f"Expanding to {len(new_queries)} additional queries in detected languages")
                # Process new queries (simplified - could be async)
                for query_text, lang in new_queries[:10]:  # Limit expansion
                    search_query = models.SearchQuery(
                        run_id=run_id,
                        query_text=query_text,
                        language=lang
                    )
                    session.add(search_query)
                    session.commit()
                    session.refresh(search_query)
                    
                    # Quick search with one provider
                    if self.available_providers:
                        provider = self.available_providers[0]
                        provider_name = provider.__class__.__name__
                        try:
                            results = await provider.search(query_text, lang, 5)  # Fewer results for expansion
                            for result in results:
                                url = result.url.strip()
                                if url and url not in seen_urls:
                                    seen_urls.add(url)
                                    content_hash = hashlib.md5(
                                        f"{url}{result.title}{result.snippet}".encode()
                                    ).hexdigest()
                                    if content_hash not in seen_hashes:
                                        seen_hashes.add(content_hash)
                                        search_result = models.SearchResult(
                                            query_id=search_query.id,
                                            url=url,
                                            title=result.title,
                                            snippet=result.snippet,
                                            rank=result.rank,
                                            provider=provider_name,
                                            content_hash=content_hash
                                        )
                                        session.add(search_result)
                            session.commit()
                        except Exception as e:
                            logger.error(f"Error in expansion search: {e}")
            
            logger.info(f"Search completed for run {run_id}")

    async def _search_with_provider(
        self,
        provider,
        query_text: str,
        lang: str,
        max_pages_per_query: int,
    ) -> Tuple[str, List[SearchResult]]:
        async with self.search_semaphore:
            results = await provider.search(query_text, lang, max_pages_per_query)
            return provider.__class__.__name__, results


