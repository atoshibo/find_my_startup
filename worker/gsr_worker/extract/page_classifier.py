from __future__ import annotations

import json
import logging
import re
from enum import Enum
from typing import List, Optional, Dict
from urllib.parse import urlparse

from gsr_worker.extract.llm_clients import ChatMessage, get_llm_client, BaseLLMClient

logger = logging.getLogger(__name__)


class PageType(str, Enum):
    COMPANY_PRIMARY = "company_primary"  # Official company homepage, product page
    STARTUP_PROFILE = "startup_profile"  # Crunchbase, AngelList, ProductHunt, LinkedIn
    ARTICLE = "article"  # News/blog mentioning startups
    DIRECTORY = "directory"  # Listings, marketplaces
    IRRELEVANT = "irrelevant"  # Generic content, not startup-related


class PageClassifier:
    """
    Classifies pages into types using fast heuristics + LLM validation.
    Supports graph expansion by identifying articles that mention startups.
    """

    def __init__(self):
        try:
            self.llm_client: BaseLLMClient = get_llm_client()
        except ValueError as exc:
            logger.error("Unable to initialize PageClassifier LLM client: %s", exc)
            self.llm_client = None

    def _classify_by_url(self, url: str) -> Optional[PageType]:
        """Fast heuristic classification based on URL patterns"""
        if not url:
            return None
        
        url_lower = url.lower()
        parsed = urlparse(url)
        domain = parsed.netloc.lower()
        
        # Startup profile sites
        profile_domains = [
            "crunchbase.com", "angel.co", "angellist.com", "producthunt.com",
            "linkedin.com/company", "linkedin.com/in", "ycombinator.com/companies",
            "betalist.com", "indiehackers.com", "startupbase.io"
        ]
        if any(domain_pattern in domain for domain_pattern in profile_domains):
            return PageType.STARTUP_PROFILE
        
        # Directory/list sites
        directory_patterns = [
            "/list", "/directory", "/marketplace", "/category", "/browse",
            "/startups", "/companies", "/tools", "/products"
        ]
        if any(pattern in url_lower for pattern in directory_patterns):
            return PageType.DIRECTORY
        
        # Article/news patterns
        article_patterns = [
            "/article", "/post", "/blog", "/news", "/story", "/report",
            "/analysis", "/review", "/roundup", "/top-", "/best-"
        ]
        if any(pattern in url_lower for pattern in article_patterns):
            return PageType.ARTICLE
        
        # Company primary indicators
        company_patterns = [
            "/about", "/product", "/features", "/pricing", "/contact",
            "/team", "/careers", "/home", "/", "/index"
        ]
        # If it's a root domain or common company pages, likely primary
        if parsed.path in ["", "/", "/index.html", "/home"] or any(pattern in url_lower for pattern in company_patterns):
            # But check domain - if it's a news site, it's still an article
            news_domains = ["techcrunch.com", "theverge.com", "wired.com", "forbes.com", 
                          "bloomberg.com", "reuters.com", "wsj.com", "nytimes.com"]
            if not any(news_domain in domain for news_domain in news_domains):
                return PageType.COMPANY_PRIMARY
        
        return None

    def _classify_by_title(self, title: str) -> Optional[PageType]:
        """Fast heuristic classification based on title patterns"""
        if not title:
            return None
        
        title_lower = title.lower()
        
        # Article indicators
        article_indicators = [
            "top 10", "top 5", "best startups", "startup list", "startup roundup",
            "breaking:", "news:", "update:", "reports", "says", "according to",
            "announces", "raises", "firing", "layoffs", "acquired", "ipo"
        ]
        if any(indicator in title_lower for indicator in article_indicators):
            return PageType.ARTICLE
        
        # Directory indicators
        directory_indicators = [
            "directory", "marketplace", "browse", "catalog", "listings"
        ]
        if any(indicator in title_lower for indicator in directory_indicators):
            return PageType.DIRECTORY
        
        return None

    async def classify_page(self, page_clean, url: Optional[str] = None) -> PageType:
        """
        Classify a page using fast heuristics first, then LLM if needed.
        
        Args:
            page_clean: PageClean model instance
            url: Optional URL for heuristic classification
        """
        # Fast heuristic classification
        if url:
            url_type = self._classify_by_url(url)
            if url_type:
                logger.debug(f"Classified by URL as {url_type.value}: {url[:50]}")
                return url_type
        
        title_type = self._classify_by_title(page_clean.title)
        if title_type:
            logger.debug(f"Classified by title as {title_type.value}: {page_clean.title[:50]}")
            return title_type
        
        # Fall back to LLM if heuristics didn't work
        if not self.llm_client:
            # Default to company if no LLM available
            return PageType.COMPANY_PRIMARY

        content = (
            f"Title: {page_clean.title}\n"
            f"Meta: {page_clean.meta_description or ''}\n"
            f"Body: {page_clean.main_text[:1500]}"
        )
        messages = [
            ChatMessage(
                role="system",
                content=(
                    "You are a compliance reviewer that labels web pages for a startup discovery pipeline. "
                    "Return JSON with page_type in {company_primary, startup_profile, article, directory, irrelevant}. "
                    "company_primary = official company homepage, product page, or app listing. "
                    "startup_profile = Crunchbase, AngelList, ProductHunt, LinkedIn company page. "
                    "article = news/blog post discussing companies or startups. "
                    "directory = listings, marketplaces, category pages with multiple companies. "
                    "irrelevant = everything else (generic blogs, non-startup content)."
                ),
            ),
            ChatMessage(
                role="user",
                content=f"Classify the following page:\n{content}",
            ),
        ]
        try:
            response = await self.llm_client.chat(
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.0,
                max_tokens=200,
            )
            data = json.loads(response)
            value = data.get("page_type", PageType.IRRELEVANT.value)
            page_type = PageType(value) if value in PageType._value2member_map_ else PageType.IRRELEVANT
            logger.debug(f"LLM classified as {page_type.value}: {page_clean.title[:50]}")
            return page_type
        except Exception as exc:  # pragma: no cover - network/LLM failures
            logger.warning("Page classification failed, defaulting to company_primary: %s", exc)
            return PageType.COMPANY_PRIMARY

    async def extract_mentions(self, page_clean) -> List[Dict[str, str]]:
        """
        Extract startup names and optionally URLs from article/list pages.
        
        Returns list of dicts with 'name' and optionally 'url' keys.
        """
        if not self.llm_client:
            return []

        content = (
            f"Title: {page_clean.title}\n"
            f"Body: {page_clean.main_text[:3000]}"
        )
        messages = [
            ChatMessage(
                role="system",
                content=(
                    "Extract startup/company names and URLs from this article/list. "
                    "Return JSON with structure: {\"companies\": [{\"name\": \"Company Name\", \"url\": \"https://...\"}, ...]}. "
                    "Include 'url' only if explicitly mentioned in the text. "
                    "Extract up to 15 companies. "
                    "Ignore generic words, article titles, or non-company entities. "
                    "Focus on real startup/company names with visible traction."
                ),
            ),
            ChatMessage(
                role="user",
                content=f"Extract companies from:\n{content}",
            ),
        ]
        try:
            response = await self.llm_client.chat(
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.0,
                max_tokens=800,
            )
            data = json.loads(response)
            companies = data.get("companies", [])
            
            results = []
            for item in companies:
                if isinstance(item, dict):
                    name = item.get("name", "").strip()
                    url = item.get("url", "").strip()
                    if name and len(name) < 100:  # Sanity check
                        results.append({"name": name, "url": url if url else None})
                elif isinstance(item, str):
                    # Fallback: if LLM returns simple list
                    name = str(item).strip()
                    if name and len(name) < 100:
                        results.append({"name": name, "url": None})
            
            logger.info(f"Extracted {len(results)} company mentions from article")
            return results
        except Exception as exc:  # pragma: no cover
            logger.debug("Mention extraction failed: %s", exc)
            return []


