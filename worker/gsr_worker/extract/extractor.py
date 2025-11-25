"""
Entity extraction using LLM with provider abstraction
"""
import asyncio
import logging
import json
import os
from typing import Dict, List, Optional
from sqlmodel import Session, select
from gsr_worker.db.database import get_session
from gsr_worker.db import models
from gsr_worker.extract.llm_clients import get_llm_client, ChatMessage, BaseLLMClient
from gsr_worker.extract.page_classifier import PageClassifier, PageType
from gsr_worker import settings
from gsr_worker.leads import record_lead
from gsr_worker.job_claiming import claim_next_page_for_extraction

logger = logging.getLogger(__name__)

LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.3"))


class EntityExtractor:
    """Extracts structured startup data from pages using LLM"""
    
    def __init__(self):
        try:
            self.llm_client = get_llm_client()
            logger.info(f"EntityExtractor initialized with {self.llm_client.__class__.__name__}")
        except ValueError as e:
            logger.error(f"Failed to initialize LLM client: {e}")
            self.llm_client = None
        self.page_classifier = PageClassifier()
    
    async def extract_entities(
        self,
        run_id: int,
        page_clean: models.PageClean,
        language: str,
        source_url: str,
        snippet: str,
    ) -> Optional[Dict]:
        """Extract entities from a cleaned page using LLM with JSON mode"""
        if not self.llm_client:
            logger.error("LLM client not available")
            return None

        page_type = await self.page_classifier.classify_page(page_clean, url=source_url)
        
        # Handle articles and directories - these will be expanded via graph expansion
        if page_type in (PageType.ARTICLE, PageType.DIRECTORY):
            # Extract mentions and record as leads (graph expansion will handle finding official pages)
            mentions = await self.page_classifier.extract_mentions(page_clean)
            for mention in mentions:
                name = mention.get("name", "").strip()
                if name:
                    record_lead(
                        run_id=run_id,
                        name=name,
                        language=language,
                        source_url=source_url,
                        reason=models.LeadReason.ARTICLE_MENTION,
                        snippet=snippet or page_clean.title,
                        confidence=0.15,
                    )
            return None
        
        if page_type == PageType.IRRELEVANT:
            return None
        
        # Only extract from PRIMARY_STARTUP or STARTUP_PROFILE pages
        if page_type not in (PageType.COMPANY_PRIMARY, PageType.STARTUP_PROFILE):
            logger.debug(f"Skipping extraction for page type {page_type.value}")
            return None
        
        # Prepare prompt
        prompt = f"""Extract structured information about a startup/company from the following web page content.

Title: {page_clean.title}
Description: {page_clean.meta_description}
Main Text: {page_clean.main_text[:3000]}

Extract the following information in JSON format:
{{
    "startup_name": "Company/startup name (required)",
    "concept_label": "Main concept/product category (e.g., 'AI for retail ops', 'field data collection')",
    "sector": "Industry sector (e.g., 'SaaS', 'E-commerce', 'Healthcare')",
    "short_description": "Brief description (2-3 sentences)",
    "traction_signals": {{
        "customers": "Number or mention of customers/users",
        "revenue": "Revenue mentions (ARR, MRR, etc.)",
        "users": "User count or mention",
        "partnerships": "Partnership mentions",
        "awards": "Awards or recognition",
        "other": "Other traction indicators"
    }},
    "funding_signals": {{
        "stage": "Funding stage if mentioned (pre-seed, seed, series A, etc.)",
        "investors": "Investor names if mentioned",
        "amount": "Funding amount if mentioned",
        "date": "Funding date if mentioned"
    }},
    "price_or_business_model": "Pricing model or business model if visible",
    "geo": "Geographic location (country/city) if mentioned",
    "source_urls": ["URL of this page"],
    "confidence_score": 0.0-1.0 based on how clear the information is
}}

If information is not available, use null or empty strings. Be conservative with confidence scores.
Only extract if this appears to be a real startup/company with visible traction. If it's just a blog post or generic content, set confidence_score to 0.0.
RETURN VALID JSON ONLY. No markdown, no code blocks, just pure JSON."""
        
        messages = [
            ChatMessage(role="system", content="You are an expert at extracting structured information about startups from web content. Always return valid JSON."),
            ChatMessage(role="user", content=prompt)
        ]
        
        try:
            # Pass 1: Extract candidate JSON
            result_text = await self.llm_client.chat(
                messages=messages,
                response_format={"type": "json_object"},
                temperature=LLM_TEMPERATURE,
                max_tokens=1400
            )
            
            result = json.loads(result_text)
            
            # Pass 2: Validate the extraction
            validated_result = await self._validate_extraction(result, page_clean, source_url)
            
            if validated_result and validated_result.get("confidence_score", 0) > 0:
                validated_result["page_id"] = page_clean.id
                return validated_result
            else:
                logger.debug(f"Validation failed or low confidence for page {page_clean.id}")
                return None
                
        except json.JSONDecodeError as e:
            logger.warning(f"JSON parse error for page {page_clean.id}, attempting retry: {e}")
            # Retry with repair prompt
            try:
                repair_prompt = prompt + "\n\nIMPORTANT: RETURN VALID JSON ONLY. No markdown formatting, no code blocks, no explanations. Just the raw JSON object."
                repair_messages = [
                    ChatMessage(role="system", content="You are an expert at extracting structured information about startups from web content. Always return valid JSON."),
                    ChatMessage(role="user", content=repair_prompt)
                ]
                result_text = await self.llm_client.chat(
                    messages=repair_messages,
                    response_format={"type": "json_object"},
                    temperature=0.1,  # Lower temperature for retry
                    max_tokens=1400
                )
                result = json.loads(result_text)
                
                if result.get("confidence_score", 0) > 0 and result.get("startup_name"):
                    return result
                else:
                    logger.debug(f"Low confidence after retry for page {page_clean.id}")
                    return None
            except Exception as retry_error:
                logger.error(f"Extraction failed after retry for page {page_clean.id}: {retry_error}")
                return None
        except Exception as e:
            logger.error(f"Error extracting entities for page {page_clean.id}: {e}")
            return None
    
    async def process_run(self, run_id: int, fetch_done: asyncio.Event):
        """
        Process cleaned pages for a run with cooperative locking.
        Multiple extractor workers share an LLM semaphore so we can keep GPUs/CPUs
        saturated without overrunning the upstream model limits.
        """
        processed = 0
        processed_lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_LLM_CALLS)
        worker_count = max(1, settings.EXTRACTION_WORKER_COUNT)

        async def worker_loop():
            nonlocal processed
            idle_cycles = 0
            while True:
                with next(get_session()) as session:
                    claimed = claim_next_page_for_extraction(session, run_id)
                if not claimed:
                    if fetch_done.is_set():
                        break
                    idle_cycles = min(idle_cycles + 1, 5)
                    await asyncio.sleep(0.15 * idle_cycles)
                    continue
                idle_cycles = 0
                await self._process_page(run_id, claimed.id, semaphore)
                async with processed_lock:
                    processed += 1

        workers = [asyncio.create_task(worker_loop()) for _ in range(worker_count)]
        await asyncio.gather(*workers)
        logger.info(
            "Extraction stage complete for run %s (%s pages across %s workers)",
            run_id,
            processed,
            worker_count,
        )

    async def _process_page(self, run_id: int, page_clean_id: int, semaphore: asyncio.Semaphore):
        with next(get_session()) as session:
            row = session.exec(
                select(
                    models.PageClean,
                    models.SearchQuery.language,
                    models.SearchResult.url,
                    models.SearchResult.snippet,
                )
                .select_from(models.PageClean)
                .join(models.PageRaw, models.PageClean.page_raw_id == models.PageRaw.id)
                .join(models.SearchResult, models.PageRaw.search_result_id == models.SearchResult.id)
                .join(models.SearchQuery, models.SearchResult.query_id == models.SearchQuery.id)
                .where(models.PageClean.id == page_clean_id)
            ).first()

        if not row:
            logger.warning("PageClean %s not found for extraction", page_clean_id)
            self._update_page_status(page_clean_id, models.PageCleanStatus.FAILED)
            return

        page_clean, language, url, snippet = row
        try:
            entities = await self._extract_with_semaphore(
                run_id, page_clean, language, url, snippet or "", semaphore
            )
        except Exception as exc:  # pragma: no cover - defensive
            logger.error("Extraction failure for page %s: %s", page_clean_id, exc)
            self._update_page_status(page_clean_id, models.PageCleanStatus.FAILED)
            return

        with next(get_session()) as session:
            if entities and entities.get("startup_name"):
                geo_value = entities.get("geo")
                if isinstance(geo_value, (list, dict)):
                    geo_value = json.dumps(geo_value)
                elif geo_value is not None:
                    geo_value = str(geo_value)
                startup = models.StartupExtracted(
                    run_id=run_id,
                    page_clean_id=entities["page_id"],
                    startup_name=entities["startup_name"],
                    concept_label=entities.get("concept_label"),
                    sector=entities.get("sector"),
                    short_description=entities.get("short_description", ""),
                    traction_signals=json.dumps(entities.get("traction_signals", {})),
                    funding_signals=json.dumps(entities.get("funding_signals", {})),
                    price_or_business_model=entities.get("price_or_business_model"),
                    geo=geo_value,
                    source_urls=json.dumps(entities.get("source_urls", [])),
                    confidence_score=entities.get("confidence_score", 0.0),
                )
                session.add(startup)
            page_clean_db = session.get(models.PageClean, page_clean_id)
            if page_clean_db:
                page_clean_db.extraction_status = models.PageCleanStatus.COMPLETED
                session.add(page_clean_db)
            session.commit()

    async def _extract_with_semaphore(
        self,
        run_id: int,
        page: models.PageClean,
        language: str,
        source_url: str,
        snippet: str | None,
        semaphore: asyncio.Semaphore,
    ):
        async with semaphore:
            return await self.extract_entities(
                run_id, page, language, source_url, snippet or ""
            )

    async def _validate_extraction(
        self,
        candidate: Dict,
        page_clean: models.PageClean,
        source_url: str
    ) -> Optional[Dict]:
        """
        Pass 2: Validate that the extracted candidate is really a startup,
        not an article title or mega-corporation.
        """
        startup_name = candidate.get("startup_name", "").strip()
        if not startup_name:
            return None
        
        # Filter out obvious article titles
        name_lower = startup_name.lower()
        article_indicators = [
            "firing", "layoffs", "raises", "shuts down", "closes", "acquired",
            "announces", "reports", "says", "breaking", "news", "update",
            "top 10", "top 5", "best startups", "startup list"
        ]
        if any(indicator in name_lower for indicator in article_indicators):
            logger.debug(f"Rejected as article title: {startup_name}")
            return None
        
        # Filter out mega-corporations (these are not target startups)
        mega_corps = [
            "apple", "google", "microsoft", "amazon", "meta", "facebook",
            "tesla", "netflix", "uber", "airbnb", "salesforce", "oracle",
            "ibm", "intel", "nvidia", "adobe", "cisco", "dell", "hp"
        ]
        if name_lower in mega_corps or any(corp in name_lower for corp in mega_corps):
            logger.debug(f"Rejected as mega-corporation: {startup_name}")
            # Lower confidence instead of rejecting completely
            candidate["confidence_score"] = min(candidate.get("confidence_score", 0.5) * 0.3, 0.2)
            candidate["too_large_corporation"] = True
        
        # Validate with LLM if available
        if self.llm_client:
            validation_prompt = f"""Validate if this is a real startup/company (not an article title or mega-corp):

Startup Name: {startup_name}
Description: {candidate.get('short_description', '')[:200]}
Page Title: {page_clean.title}
Page URL: {source_url}

Return JSON:
{{
    "is_valid_startup": true/false,
    "is_article_title": true/false,
    "is_mega_corporation": true/false,
    "reasoning": "brief explanation",
    "adjusted_confidence": 0.0-1.0
}}

Be strict: reject article titles, news headlines, and mega-corporations like Apple/Google."""
            
            try:
                validation_messages = [
                    ChatMessage(role="system", content="You validate startup extractions. Return valid JSON."),
                    ChatMessage(role="user", content=validation_prompt)
                ]
                validation_text = await self.llm_client.chat(
                    messages=validation_messages,
                    response_format={"type": "json_object"},
                    temperature=0.1,
                    max_tokens=300
                )
                validation = json.loads(validation_text)
                
                if not validation.get("is_valid_startup", True):
                    logger.debug(f"LLM validation rejected: {startup_name} - {validation.get('reasoning', '')}")
                    return None
                
                # Adjust confidence based on validation
                adjusted_conf = validation.get("adjusted_confidence")
                if adjusted_conf is not None:
                    candidate["confidence_score"] = float(adjusted_conf)
                
            except Exception as e:
                logger.warning(f"Validation LLM call failed: {e}, using heuristic validation")
        
        # Final confidence check
        confidence = float(candidate.get("confidence_score", 0.0))
        if confidence < 0.3:  # Minimum threshold
            logger.debug(f"Confidence too low after validation: {confidence}")
            return None
        
        return candidate
    
    def _update_page_status(self, page_clean_id: int, status: models.PageCleanStatus):
        with next(get_session()) as session:
            page_clean = session.get(models.PageClean, page_clean_id)
            if not page_clean:
                return
            page_clean.extraction_status = status
            session.add(page_clean)
            session.commit()

