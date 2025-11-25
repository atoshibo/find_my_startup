# Global Startup Radar - Pipeline Documentation

## Current State (Pre-Refactor)

### Architecture Overview

The system consists of three main components:
- **Backend** (FastAPI): API endpoints, database management
- **Worker** (Python Async): Discovery pipeline processing
- **Frontend** (Next.js): User interface

### Current Pipeline Flow

```
1. Seed Generation
   ↓
2. Multilingual Query Generation (EN/FR/RU/PT/ES/ZH/DE/IT/UK/PL)
   ↓
3. Search Aggregation (SerpAPI, Tavily, Brave, Bing, HackerNews)
   ↓
4. Page Fetching (Playwright/httpx, robots.txt checking)
   ↓
5. Page Classification (Company/Article/Directory/Irrelevant)
   ↓
6. Entity Extraction (LLM-based, Mistral/OpenAI)
   ↓
7. Entity Linking (Canonicalization)
   ↓
8. Secondary Signals Collection
   ↓
9. Momentum Scoring
   ↓
10. Replicability Scoring
   ↓
11. Concept Clustering (Embeddings → UMAP → HDBSCAN)
   ↓
12. Export & UI
```

### Known Issues (Being Fixed)

1. **Fallback Garbage**: SERP snippets create fake startups (e.g., "Retail tech startup Fabric firing 15%...")
2. **Embedding Provider Failures**: "No embedding provider available" errors
3. **Limited Page Classification**: Not fully integrated with graph expansion
4. **No Graph Expansion**: Articles mentioning startups don't trigger new searches
5. **LLM Extraction on Non-Startups**: Extracts from articles, creating low-confidence entries
6. **Missing 2-Pass Validation**: No validation to filter out article titles as startup names
7. **GPU Underutilization**: Local embeddings don't use CUDA when available
8. **Incomplete Language Support**: Some languages missing proper templates

---

## Target Blueprint (Post-Refactor)

### Enhanced Pipeline Flow

```
1. Seed Generation
   ├─ Manual seed topics (simple mode)
   ├─ Pre-configured domains (retail, AI ops, field data)
   └─ Continuous mode (cron-like runs)
   ↓
2. Multilingual Query Generation
   ├─ Languages: en, fr, ru, es, pt, de, it, pl, uk, zh
   ├─ Startup-oriented templates (not generic articles)
   └─ Translation with aggressive caching
   ↓
3. Search Aggregation
   ├─ All providers optional (graceful degradation)
   ├─ Deduplication with robust URL normalization
   └─ Provider priority: SerpAPI > Tavily > Brave > Bing > HN
   ↓
4. Page Fetching (Strict Ethics)
   ├─ robots.txt strict checking (when enabled)
   ├─ Clear status classification:
   │  ├─ success
   │  ├─ robots_blocked
   │  ├─ http_blocked (403/401/429)
   │  ├─ timeout
   │  └─ captcha_or_paywall
   └─ NO circumvention attempts
   ↓
5. Page Classification (Critical New Step)
   ├─ Primary Startup Page (company homepage, product page)
   ├─ Startup Profile Page (Crunchbase, AngelList, ProductHunt)
   ├─ Article/List Mentioning Startups (TechCrunch, listicles)
   └─ Noise/Irrelevant (generic blogs, non-startup content)
   ↓
6. Graph Expansion from Articles/Lists (NEW)
   ├─ Extract startup names + URLs from article text
   ├─ Schedule new queries: "startup_name official site"
   └─ Fetch and classify expanded pages
   ↓
7. LLM Entity Extraction (Improved)
   ├─ Two-pass extraction:
   │  ├─ Pass 1: Extract candidate JSON
   │  └─ Pass 2: Validate (is this really a startup?)
   ├─ Filter mega-corporations (Apple, Google, etc.)
   └─ Strict JSON parsing with retry logic
   ↓
8. Canonicalization & De-duplication
   ├─ Name similarity matching
   ├─ Domain name matching
   ├─ Social links matching
   └─ Avoid merging different companies with similar names
   ↓
9. Embeddings & Concept Clustering (Fixed)
   ├─ EmbeddingProvider abstraction:
   │  ├─ Mistral embeddings (preferred)
   │  ├─ OpenAI embeddings (optional)
   │  └─ Local CPU/GPU embeddings (sentence-transformers)
   ├─ GPU support via torch.cuda when available
   ├─ Batch processing for efficiency
   └─ UMAP + HDBSCAN clustering
   ↓
10. Scoring Heuristics (Documented)
    ├─ Momentum Score:
    │  ├─ Recency of articles/updates
    │  ├─ Number of distinct sources
    │  └─ Growth signals ("rapid growth", "expansion", "raising...")
    ├─ Replicability Score:
    │  ├─ B2B SaaS → higher
    │  ├─ Clear niche problem → higher
    │  └─ No huge hardware/biotech → higher
    └─ Can_build_under_100k:
       ├─ Simple web/SaaS MVP → True
       └─ Deep infra/hardware/regulated pharma → False
   ↓
11. Export & UI
    ├─ Cluster-level CSV/JSON
    ├─ Startup-level CSV/JSON
    └─ Filters: can_build_under_100k, min_replicability_score, etc.
```

### Key Improvements

1. **No More Garbage Startups**
   - Fallback handler only records leads (not full startups) from SERP snippets
   - 2-pass validation filters out article titles
   - Graph expansion finds real startup pages instead of using snippets

2. **Robust Embedding System**
   - Multiple provider fallbacks
   - GPU acceleration when available
   - Clear error messages when no provider available

3. **Better Page Classification**
   - Fast heuristics (URL patterns, title patterns)
   - LLM-based classification (batched)
   - Graph expansion from articles to real startup pages

4. **Multilingual Support**
   - All 10 languages supported
   - Startup-oriented query templates
   - All extracted text normalized to English

5. **Resource Utilization**
   - Async concurrency with proper limits
   - GPU support for embeddings
   - CPU scaling based on available cores

6. **Ethics & Legal**
   - Strict robots.txt respect
   - No anti-scraping tricks
   - Clear blocking status classification
   - Alternative source lookup (legal methods only)

---

## Implementation Status

### ✅ Completed
- Basic pipeline structure
- Search orchestrator with multiple providers
- Page fetcher with robots.txt support
- Entity extractor with LLM
- Basic clustering with embeddings
- Momentum and replicability scoring

### 🔄 In Progress (This Refactor)
- Fix fallback handler (stop creating garbage)
- Enhance page classifier
- Implement graph expansion
- Add 2-pass LLM validation
- Fix embedding provider (GPU support)
- Extend language support
- Improve scoring heuristics
- Update exports

### 📋 Future Enhancements
- Continuous mode improvements
- Advanced de-duplication
- Better concept naming
- Enhanced UI filters

---

## Configuration

### Environment Variables

**Search Providers:**
- `SERPAPI_API_KEY`
- `TAVILY_API_KEY`
- `BRAVE_API_KEY`
- `BING_API_KEY`

**LLM Providers:**
- `MISTRAL_API_KEY` (preferred)
- `OPENAI_API_KEY` (optional)

**Embedding Providers:**
- `MISTRAL_API_KEY` (for Mistral embeddings)
- `OPENAI_API_KEY` (for OpenAI embeddings)
- `EMBEDDING_PROVIDER` (mistral/openai/local)

**Concurrency:**
- `MAX_CONCURRENT_FETCHES` (default: CPU_CORES * 3)
- `MAX_CONCURRENT_LLM_CALLS` (default: CPU_CORES)
- `EMBED_BATCH_SIZE` (default: 32)

**Ethics:**
- `STRICT_ROBOTS` (default: true)
- `RATE_LIMIT_PER_DOMAIN` (default: 5 seconds)

---

## Testing

### Unit Tests
- Query generation with all languages
- Page classification heuristics
- Embedding provider fallbacks
- Scoring heuristics

### Integration Tests
- Full pipeline with mocked APIs
- Graph expansion from articles
- 2-pass extraction validation
- Clustering with synthetic data

### End-to-End Tests
- Docker compose run
- Real API keys (optional)
- Verify non-empty exports
- Check for garbage entries

---

## Troubleshooting

### "No embedding provider available"
- Check API keys for Mistral/OpenAI
- Verify sentence-transformers installation
- Check GPU availability if using local embeddings

### "Pipeline fails after query generation"
- Verify at least one search provider API key
- Check network connectivity
- Review worker logs for specific errors

### "Too many garbage startups in exports"
- Ensure page classification is working
- Check 2-pass validation is enabled
- Verify graph expansion is finding real pages

---

**Last Updated:** 2025-01-XX
**Version:** 2.0 (Post-Refactor)

