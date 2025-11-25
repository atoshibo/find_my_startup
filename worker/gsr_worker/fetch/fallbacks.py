"""
Approved fallback scenarios for blocked pages
Implements ethical alternatives when pages cannot be fetched
"""
import logging
import json
from typing import Dict, Optional, List
from sqlmodel import Session
from gsr_worker.db import models
from gsr_worker.db.models import ManualReviewItem, ManualReviewStatus
from gsr_worker.fetch.secondary_sources import SecondarySourceFetcher
from gsr_worker.leads import record_lead

logger = logging.getLogger(__name__)


class FallbackHandler:
    """Handles approved fallback scenarios for blocked pages"""
    
    @staticmethod
    def extract_from_serp_result(search_result: models.SearchResult) -> Optional[Dict]:
        """
        Extract minimal startup info from search result snippet/title
        This is an approved fallback when the page itself is blocked.
        
        IMPORTANT: This should ONLY create leads, never full StartupExtracted records.
        The heuristic is very conservative to avoid creating garbage from article titles.
        """
        if not search_result.snippet and not search_result.title:
            return None
        
        # Filter out obvious article titles and news headlines
        title = search_result.title or ""
        snippet = search_result.snippet or ""
        text = f"{title} {snippet}".lower()
        
        # Reject patterns that indicate articles/news, not startup pages
        article_patterns = [
            "firing", "layoffs", "raises", "raises $", "raises €", "raises £",
            "shuts down", "closes", "acquired", "merges", "ipo", "going public",
            "announces", "reports", "says", "according to", "sources say",
            "breaking:", "news:", "update:", "latest:", "top 10", "top 5",
            "best startups", "startup list", "startup roundup", "startup news"
        ]
        
        if any(pattern in text for pattern in article_patterns):
            logger.debug(f"Rejecting SERP result as article/news: {title[:50]}")
            return None
        
        # Extract potential startup name (very conservative)
        # Only use title if it looks like a company name, not a headline
        startup_name = None
        if title:
            # Remove common article prefixes
            clean_title = title.split(" - ")[0].split(" | ")[0].split(": ")[-1].strip()
            
            # Reject if it's too long (likely a headline)
            if len(clean_title) > 60:
                logger.debug(f"Rejecting SERP title as too long (likely headline): {clean_title[:50]}")
                return None
            
            # Reject if it contains common article words
            article_words = ["the", "a", "an", "how", "why", "what", "when", "where"]
            first_words = clean_title.lower().split()[:3]
            if any(word in first_words for word in article_words):
                logger.debug(f"Rejecting SERP title as article: {clean_title[:50]}")
                return None
            
            startup_name = clean_title
        
        if not startup_name or len(startup_name) < 2:
            return None
        
        # Return minimal data for lead creation only
        return {
            "startup_name": startup_name,
            "short_description": snippet[:200] if snippet else title[:200],
            "confidence_score": 0.2,  # Align with lead confidence expectations
        }
    
    @staticmethod
    def create_manual_review_record(
        session: Session,
        search_result: models.SearchResult,
        reason: str
    ):
        """Persist manual review queue record."""
        query = session.get(models.SearchQuery, search_result.query_id)
        run_id = query.run_id if query else None

        manual_item = ManualReviewItem(
            run_id=run_id,
            search_result_id=search_result.id,
            url=search_result.url,
            reason=reason or "blocked",
            status=ManualReviewStatus.PENDING
        )
        session.add(manual_item)
        session.commit()
        logger.info(f"Manual review queued: {search_result.url} - {reason}")
    
    @staticmethod
    def should_try_secondary_sources(url: str) -> bool:
        """
        Determine if we should try secondary sources for a blocked URL
        Returns True if URL pattern suggests alternative sources might exist
        """
        # Patterns that might have public alternatives
        secondary_source_patterns = [
            "github.com",
            "crunchbase.com",
            "linkedin.com",
            "producthunt.com",
            "appstore",
            "play.google.com"
        ]
        
        url_lower = url.lower()
        return any(pattern in url_lower for pattern in secondary_source_patterns)
    
    @staticmethod
    async def process_blocked_page(
        session: Session,
        search_result: models.SearchResult,
        page_raw: models.PageRaw,
        strict_robots: bool
    ) -> Optional[Dict]:
        """
        Process a blocked page using approved fallback scenarios
        
        Returns extracted data if fallback succeeds, None otherwise
        """
        # Fallback 1: SERP-only extraction (creates leads only, not full startups)
        serp_data = FallbackHandler.extract_from_serp_result(search_result)
        query = session.get(models.SearchQuery, search_result.query_id)
        run_id = query.run_id if query else None
        
        if serp_data and serp_data.get("startup_name") and run_id:
            # Only create a lead, never a full StartupExtracted record
            logger.info(f"Recording SERP-only lead (not full startup) for blocked page: {search_result.url}")
            record_lead(
                run_id=run_id,
                name=serp_data["startup_name"],
                language=query.language if query else None,
                source_url=search_result.url,
                snippet=serp_data.get("short_description", ""),
                reason=models.LeadReason.SERP_ONLY,
                confidence=serp_data.get("confidence_score", 0.2),
            )
            return {
                **serp_data,
                "source": "serp_lead",
                "source_url": search_result.url,
            }
        
        # Fallback 2: Check secondary public sources (GitHub, App Store)
        candidate_name = serp_data["startup_name"] if serp_data else (search_result.title or "")
        secondary = await SecondarySourceFetcher.fetch_alternative(candidate_name.strip())
        if secondary and run_id:
            logger.info(f"Recording secondary-source lead for blocked page: {search_result.url}")
            payload = {
                "startup_name": secondary.get("startup_name") or candidate_name.strip(),
                "short_description": secondary.get("short_description"),
                "source_url": secondary.get("source_url") or search_result.url,
                "confidence_score": 0.25,
                "source": secondary.get("provider") or "secondary_source",
            }
            record_lead(
                run_id=run_id,
                name=payload["startup_name"],
                language=query.language if query else None,
                source_url=payload["source_url"],
                snippet=payload.get("short_description") or "",
                reason=models.LeadReason.SECONDARY_SOURCE,
                confidence=payload["confidence_score"],
            )
            return payload
        
        # Fallback 3: Add to manual review queue
        reason = page_raw.fetch_error or page_raw.fetch_status
        FallbackHandler.create_manual_review_record(
            session, search_result, reason
        )
        
        return None

