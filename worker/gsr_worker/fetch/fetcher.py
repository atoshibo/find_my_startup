"""
Page fetcher with Playwright and safety checks
"""
import logging
import asyncio
import json
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse
from sqlmodel import Session
from gsr_worker.db.database import get_session
from gsr_worker.db import models
from gsr_worker.fetch.robots import RobotsChecker
from gsr_worker.fetch.fallbacks import FallbackHandler
from gsr_worker.fetch.blocked_queue import blocked_page_queue
from gsr_worker.job_claiming import claim_next_search_result
from gsr_worker import settings
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError
import httpx
from readability import Document
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class PageFetcher:
    """Fetches and cleans web pages"""
    
    def __init__(self):
        self.robots_checker = RobotsChecker()
        self.domain_last_fetch = {}  # Track last fetch time per domain
        self.semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_FETCHES)
    
    async def check_paywall(self, html: str) -> bool:
        """Simple paywall detection based on keywords"""
        paywall_keywords = [
            "subscribe to continue",
            "premium content",
            "paywall",
            "subscription required",
            "sign up to read",
            "members only"
        ]
        html_lower = html.lower()
        return any(keyword in html_lower for keyword in paywall_keywords)
    
    async def check_auth_wall(self, html: str) -> bool:
        """Simple auth wall detection"""
        auth_keywords = [
            "sign in to continue",
            "log in required",
            "authentication required",
            "please log in",
            "create account"
        ]
        html_lower = html.lower()
        return any(keyword in html_lower for keyword in auth_keywords)
    
    async def fetch_with_playwright(self, url: str) -> Optional[str]:
        """Fetch page using Playwright (for JS-heavy sites)"""
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.goto(url, wait_until="networkidle", timeout=30000)
                html = await page.content()
                await browser.close()
                return html
        except PlaywrightTimeoutError:
            logger.warning(f"Timeout fetching {url} with Playwright")
            return None
        except Exception as e:
            logger.error(f"Error fetching {url} with Playwright: {e}")
            return None
    
    async def fetch_with_httpx(self, url: str) -> Optional[str]:
        """Fetch page using httpx (faster for static sites)"""
        try:
            async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                }
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                return response.text
        except Exception as e:
            logger.debug(f"Error fetching {url} with httpx: {e}")
            return None
    
    async def check_captcha(self, html: str) -> bool:
        """Detect CAPTCHA or access denied patterns"""
        captcha_keywords = [
            "captcha",
            "recaptcha",
            "hcaptcha",
            "access denied",
            "access restricted",
            "verify you are human",
            "cloudflare",
            "checking your browser"
        ]
        html_lower = html.lower()
        return any(keyword in html_lower for keyword in captcha_keywords)
    
    async def fetch_page(self, url: str, strict_robots: bool) -> tuple[Optional[str], str, Optional[str]]:
        """
        Fetch a page with strict anti-circumvention policy
        Returns (html_content, fetch_status, error_message)
        
        STRICT POLICY: If robots.txt disallows, or site blocks/captchas/paywalls/403,
        DO NOT attempt any bypass. Mark as blocked and use fallbacks.
        """
        async with self.semaphore:
            # STRICT: Check robots.txt FIRST - if disallowed, do not fetch at all
            if strict_robots:
                can_fetch = await self.robots_checker.can_fetch(url, strict=True)
                if not can_fetch:
                    logger.info(f"Blocked by robots.txt: {url}")
                    return None, "robots_blocked", "Disallowed by robots.txt"
            
            # Rate limiting per domain
            parsed = urlparse(url)
            domain = parsed.netloc
            current_time = asyncio.get_event_loop().time()
            
            if domain in self.domain_last_fetch:
                time_since_last = current_time - self.domain_last_fetch[domain]
                if time_since_last < settings.RATE_LIMIT_PER_DOMAIN:
                    wait_time = settings.RATE_LIMIT_PER_DOMAIN - time_since_last
                    await asyncio.sleep(wait_time)
            
            self.domain_last_fetch[domain] = asyncio.get_event_loop().time()
            
            # Try httpx first (faster)
            html = None
            http_status = None
            try:
                async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
                    headers = {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    }
                    response = await client.get(url, headers=headers)
                    http_status = response.status_code
                    
                    # STRICT: If 401, 403, 429 - DO NOT retry or bypass
                    if http_status in [401, 403, 429]:
                        reason = f"HTTP {http_status}"
                        if http_status == 401:
                            reason = "Unauthorized (401)"
                        elif http_status == 403:
                            reason = "Forbidden (403)"
                        elif http_status == 429:
                            reason = "Rate limited (429)"
                        logger.info(f"Blocked by HTTP status {http_status}: {url}")
                        return None, "blocked", reason
                    
                    response.raise_for_status()
                    html = response.text
            except httpx.HTTPStatusError as e:
                # Already handled status codes above, but catch others
                if e.response.status_code >= 400:
                    logger.info(f"HTTP error {e.response.status_code}: {url}")
                    return None, "blocked", f"HTTP {e.response.status_code}"
            except Exception as e:
                logger.debug(f"httpx error for {url}: {e}")
            
            # STRICT: Playwright is ONLY for legitimate JS rendering, NOT for bypassing blocks
            # Only use if httpx failed for non-blocking reasons (timeout, network, etc.)
            if not html and http_status not in [401, 403, 429]:
                html = await self.fetch_with_playwright(url)
            
            if not html:
                return None, "error", "Failed to fetch page"
            
            # STRICT: Check for blocking patterns - if detected, DO NOT attempt bypass
            if await self.check_captcha(html):
                logger.info(f"CAPTCHA detected: {url}")
                return None, "blocked", "CAPTCHA detected"
            
            if await self.check_paywall(html):
                logger.info(f"Paywall detected: {url}")
                return None, "blocked", "Paywall detected"
            
            if await self.check_auth_wall(html):
                logger.info(f"Auth wall detected: {url}")
                return None, "blocked", "Authentication required"
            
            return html, "success", None
    
    def clean_page(self, html: str, url: str) -> dict:
        """Extract clean content from HTML"""
        try:
            # Use readability to extract main content
            doc = Document(html)
            clean_html = doc.summary()
            
            # Parse with BeautifulSoup
            soup = BeautifulSoup(clean_html, "lxml")
            main_text = soup.get_text(separator=" ", strip=True)
            
            # Extract title
            title = doc.title() or soup.find("title")
            if title:
                title = title.get_text() if hasattr(title, "get_text") else str(title)
            else:
                title = ""
            
            # Extract meta description
            meta_desc = soup.find("meta", attrs={"name": "description"})
            meta_description = meta_desc.get("content", "") if meta_desc else ""
            
            # Extract headings
            headings = [h.get_text() for h in soup.find_all(["h1", "h2", "h3"])]
            
            # Extract potential company names (heuristic: look for common patterns)
            company_candidates = []
            # Look for text in headers, strong tags, etc.
            for tag in soup.find_all(["strong", "b", "h1", "h2"]):
                text = tag.get_text().strip()
                if text and len(text) < 50 and text not in company_candidates:
                    company_candidates.append(text)
            
            # Extract keywords (simple: look for common startup-related terms)
            keywords = []
            text_lower = main_text.lower()
            startup_keywords = [
                "funding", "raised", "seed", "series", "customers", "users",
                "ARR", "MRR", "revenue", "traction", "partnership", "award"
            ]
            for keyword in startup_keywords:
                if keyword in text_lower:
                    keywords.append(keyword)
            
            return {
                "title": title,
                "meta_description": meta_description,
                "main_text": main_text,
                "headings": headings,
                "company_name_candidates": company_candidates[:10],  # Limit
                "keywords": keywords
            }
        except Exception as e:
            logger.error(f"Error cleaning page {url}: {e}")
            return {
                "title": "",
                "meta_description": "",
                "main_text": "",
                "headings": [],
                "company_name_candidates": [],
                "keywords": []
            }
    
    async def process_run(
        self,
        run_id: int,
        strict_robots: bool,
        search_done: asyncio.Event,
    ):
        """
        Process all pending search results for a run.
        Spawns multiple cooperative workers so new results can be fetched while
        search continues streaming more URLs into the database.
        """

        worker_count = max(1, settings.FETCH_WORKER_COUNT)
        processed = 0
        lock = asyncio.Lock()

        async def worker_loop(worker_idx: int):
            nonlocal processed
            idle_cycles = 0
            while True:
                with next(get_session()) as session:
                    claimed = claim_next_search_result(session, run_id)
                if not claimed:
                    if search_done.is_set():
                        break
                    idle_cycles = min(idle_cycles + 1, 5)
                    await asyncio.sleep(0.15 * idle_cycles)
                    continue

                # reset idle cycle once work is found
                idle_cycles = 0
                await self._process_search_result(claimed.id, strict_robots)
                async with lock:
                    processed += 1

        workers = [asyncio.create_task(worker_loop(idx)) for idx in range(worker_count)]
        await asyncio.gather(*workers)
        logger.info(
            "Fetch stage complete for run %s (%s pages processed by %s workers)",
            run_id,
            processed,
            worker_count,
        )
    
    async def _process_search_result(self, search_result_id: int, strict_robots: bool):
        """Fetch a single page and store it"""
        with next(get_session()) as session:
            search_result = session.get(models.SearchResult, search_result_id)
            if not search_result:
                return
            query = session.get(models.SearchQuery, search_result.query_id)
            run_id = query.run_id if query else None
            url = search_result.url
            provider = search_result.provider
        html = None
        fetch_status = "failed"
        error = None
        try:
            html, fetch_status, error = await self.fetch_page(url, strict_robots)
        except Exception as exc:  # pragma: no cover - defensive
            error = str(exc)
            logger.error("Unexpected error fetching %s: %s", url, exc)

        with next(get_session()) as session:
            search_result = session.get(models.SearchResult, search_result_id)
            if not search_result:
                return

            page_raw = models.PageRaw(
                search_result_id=search_result.id,
                url=url,
                html_content=html or "",
                fetch_status=fetch_status,
                fetch_error=error,
                robots_allowed=strict_robots,
            )
            session.add(page_raw)
            session.commit()
            session.refresh(page_raw)

            blocked_statuses = {"robots_blocked", "blocked", "paywall", "auth_required", "captcha"}

            if fetch_status in blocked_statuses:
                logger.debug("Page blocked (%s) for %s (%s)", fetch_status, url, provider)
                if settings.ALLOW_BLOCKED_PAGE_QUEUE and run_id:
                    blocked_page_queue.enqueue(
                        run_id=run_id,
                        url=url,
                        reason=fetch_status,
                        search_result_id=search_result.id,
                        html_snapshot=html or None,
                        final_url=page_raw.url,
                        error_message=error,
                    )
                else:
                    await FallbackHandler.process_blocked_page(
                        session, search_result, page_raw, strict_robots
                    )
                search_result.status = models.SearchResultStatus.FAILED
                search_result.last_error = error or fetch_status
                search_result.updated_at = datetime.utcnow()
                session.add(search_result)
                session.commit()
                return

            if fetch_status == "success" and html:
                cleaned = self.clean_page(html, url)
                page_clean = models.PageClean(
                    page_raw_id=page_raw.id,
                    title=cleaned["title"],
                    meta_description=cleaned["meta_description"],
                    main_text=cleaned["main_text"],
                    headings=json.dumps(cleaned["headings"]),
                    company_name_candidates=json.dumps(cleaned["company_name_candidates"]),
                    keywords=json.dumps(cleaned["keywords"]),
                    extraction_status=models.PageCleanStatus.READY_FOR_EXTRACTION,
                )
                session.add(page_clean)
                search_result.status = models.SearchResultStatus.SUCCESS
                search_result.last_error = None
            else:
                search_result.status = models.SearchResultStatus.FAILED
                search_result.last_error = error or fetch_status

            search_result.updated_at = datetime.utcnow()
            session.add(search_result)
            session.commit()

