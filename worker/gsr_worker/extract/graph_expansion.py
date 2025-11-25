"""
Graph expansion: Extract startup names from articles and schedule queries to find their official pages.
"""
import logging
import json
from typing import List, Dict, Optional
from datetime import datetime
from sqlmodel import Session, select
from gsr_worker.db.database import get_session
from gsr_worker.db import models
from gsr_worker.extract.page_classifier import PageClassifier, PageType

logger = logging.getLogger(__name__)


class GraphExpander:
    """
    Expands the discovery graph by finding startup pages from articles/lists.
    When an article mentions startups, this schedules new queries to find their official pages.
    """
    
    def __init__(self):
        self.page_classifier = PageClassifier()
    
    async def expand_from_article(
        self,
        run_id: int,
        page_clean: models.PageClean,
        url: str,
        language: str
    ) -> int:
        """
        Extract startup mentions from an article and schedule queries to find their pages.
        
        Returns the number of new queries scheduled.
        """
        # Extract company mentions
        mentions = await self.page_classifier.extract_mentions(page_clean)
        
        if not mentions:
            logger.debug(f"No startup mentions found in article: {url[:50]}")
            return 0
        
        # Schedule queries for each mentioned startup
        queries_created = 0
        with next(get_session()) as session:
            # Get existing queries to avoid duplicates
            existing_queries = {
                q.query_text.lower()
                for q in session.exec(
                    select(models.SearchQuery).where(models.SearchQuery.run_id == run_id)
                ).all()
            }
            
            for mention in mentions:
                startup_name = mention.get("name", "").strip()
                startup_url = mention.get("url")
                
                if not startup_name or len(startup_name) < 2:
                    continue
                
                # If URL is provided, we could directly schedule a fetch, but for now
                # we'll create queries to find the official page
                
                # Generate queries to find this startup's official page
                query_variants = self._generate_queries_for_startup(startup_name, language)
                
                for query_text in query_variants:
                    query_lower = query_text.lower()
                    if query_lower not in existing_queries:
                        search_query = models.SearchQuery(
                            run_id=run_id,
                            query_text=query_text,
                            language=language,
                            created_at=datetime.utcnow()
                        )
                        session.add(search_query)
                        existing_queries.add(query_lower)
                        queries_created += 1
                        logger.info(f"Scheduled expansion query: '{query_text}' for startup '{startup_name}'")
            
            session.commit()
        
        logger.info(f"Graph expansion: Created {queries_created} new queries from article mentions")
        return queries_created
    
    def _generate_queries_for_startup(self, startup_name: str, language: str) -> List[str]:
        """
        Generate search queries to find a startup's official page.
        Uses language-appropriate templates.
        """
        queries = []
        
        # Language-specific templates
        templates = {
            "en": [
                "{name} official site",
                "{name} company",
                "{name} startup",
                "{name} website",
                '"{name}" official',
            ],
            "fr": [
                "{name} site officiel",
                "{name} entreprise",
                "{name} startup",
            ],
            "ru": [
                "{name} официальный сайт",
                "{name} компания",
                "{name} стартап",
            ],
            "es": [
                "{name} sitio oficial",
                "{name} empresa",
                "{name} startup",
            ],
            "pt": [
                "{name} site oficial",
                "{name} empresa",
                "{name} startup",
            ],
            "de": [
                "{name} offizielle website",
                "{name} unternehmen",
                "{name} startup",
            ],
            "it": [
                "{name} sito ufficiale",
                "{name} azienda",
                "{name} startup",
            ],
            "pl": [
                "{name} oficjalna strona",
                "{name} firma",
                "{name} startup",
            ],
            "uk": [
                "{name} офіційний сайт",
                "{name} компанія",
                "{name} стартап",
            ],
            "zh": [
                "{name} 官方网站",
                "{name} 公司",
                "{name} 初创公司",
            ],
        }
        
        # Use templates for the language, fallback to English
        lang_templates = templates.get(language, templates["en"])
        
        for template in lang_templates[:3]:  # Limit to top 3 to avoid query spam
            query = template.format(name=startup_name)
            queries.append(query)
        
        return queries
    
    async def process_article_pages(self, run_id: int) -> int:
        """
        Process all article-type pages for a run and expand the graph.
        
        Returns total number of expansion queries created.
        """
        total_expansions = 0
        
        with next(get_session()) as session:
            # Find all article-type pages that haven't been expanded yet
            # We'll mark them by checking if they've been processed
            # For now, we'll process all pages classified as articles
            
            # Get all PageClean records for this run
            statement = (
                select(models.PageClean, models.PageRaw.url, models.SearchQuery.language)
                .select_from(models.PageClean)
                .join(models.PageRaw, models.PageClean.page_raw_id == models.PageRaw.id)
                .join(models.SearchResult, models.PageRaw.search_result_id == models.SearchResult.id)
                .join(models.SearchQuery, models.SearchResult.query_id == models.SearchQuery.id)
                .where(models.SearchQuery.run_id == run_id)
                .where(models.PageClean.extraction_status == models.PageCleanStatus.COMPLETED)
            )
            
            results = session.exec(statement).all()
        
        # Classify and expand articles
        for page_clean, url, language in results:
            try:
                page_type = await self.page_classifier.classify_page(page_clean, url)
                
                if page_type in (PageType.ARTICLE, PageType.DIRECTORY):
                    expansions = await self.expand_from_article(run_id, page_clean, url, language)
                    total_expansions += expansions
            except Exception as exc:
                logger.error(f"Error expanding from article {url}: {exc}")
                continue
        
        return total_expansions

