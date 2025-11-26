# Global Startup Radar

A production-ready, local-first application for automated large-scale, multilingual web discovery and structured analysis of real existing startups with visible traction.

## Overview

Global Startup Radar automates the discovery and analysis of startups across multiple languages, extracting structured data about companies, their traction, funding, and business models. It respects ethical web scraping practices, supports multiple search providers, and provides a comprehensive UI for exploring discovered startups.

> Momentum v2 Blueprint: see `docs/BLUEPRINT_V2.md` for the full target architecture (secondary signals, momentum scoring, replicability analysis, clustering v2). This README summarises the runnable system while the blueprint keeps the long-term scope aligned.

### Momentum v2 Highlights

- **Entity Linking** – deduplicate multi-language mentions into canonical startup profiles per run.
- **Secondary Signals** – GitHub, Hacker News, Product Hunt, App Store, RSS, and registry collectors populate `startup_signals`.
- **Momentum Scoring** – weighted blend of funding/news/tech/user buzz to rank rising startups.
- **Replicability Scoring** – LLM-assisted feasibility analysis for recreating a concept under ~€100k.
- **3D Clustering** – concept × sector × business-model groupings powered by UMAP/HDBSCAN (with DBSCAN fallback).
- **UI Enhancements** – momentum/replicability columns, canonical naming, and CSV exports reflecting the richer schema.

## Features

- **Multilingual Search**: You explicitly choose EN/FR/RU core templates and any subset of PT/ES/ZH/DE/IT/UK/PL exploration templates per run
- **Strict Anti-Circumvention Policy**: Respects robots.txt, rate limits, and **never** attempts to bypass paywalls, CAPTCHAs, or access restrictions
- **Multiple Search Providers**: Supports SerpAPI, Tavily, Brave Search, Bing Web Search, and direct crawling
- **Structured Extraction**: Uses LLM to extract structured startup data from web pages
- **Continuous Autonomous Scheduler**: Optional loop that auto-seeds topics and runs discovery 24/7 while respecting all safety guardrails
- **Manual Review & Lead Queue**: Blocked URLs automatically flow into an auditable queue and create low-confidence “leads” instead of polluting startup tables
- **Concept Clustering**: Groups startups by concept and ranks by traction, replicability, and market size
- **Local-First**: Runs entirely on your machine, no paid cloud required
- **Reproducible**: Stores raw sources, parsed data, and model decisions

## Prerequisites

- Python 3.11+
- Node.js 18+
- Docker and Docker Compose (optional)
- **Mistral API key** (recommended for LLM extraction) OR OpenAI API key (optional fallback)

## Quick Start

### Using Docker Compose (Recommended)

1. Clone the repository and navigate to the project directory:
```bash
cd Scrapper_startapper
```

2. Copy the environment file:
```bash
cp .env.example .env
```

3. Edit `.env` and add your API keys:
```env
# LLM Provider (Mistral is default and recommended)
MISTRAL_API_KEY=your_mistral_key_here
# OR use OpenAI as fallback:
# OPENAI_API_KEY=your_openai_key_here

# Search Providers (at least one recommended)
SERPAPI_KEY=your_serpapi_key_here  # Optional
TAVILY_API_KEY=your_tavily_key_here  # Optional
BRAVE_API_KEY=your_brave_key_here  # Optional
BING_API_KEY=your_bing_key_here  # Optional

# Secondary Source Toggles
SECONDARY_SOURCE_GITHUB=true
SECONDARY_SOURCE_APPLE=true
```

4. Start all services:
```bash
docker-compose up -d
```

5. Access the application:
- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs

### Free Mode (No Paid APIs Required)

You can run Global Startup Radar entirely in **Free Mode** without any paid API keys:

1. **Set Free Mode** in your `.env`:
   ```env
   FREE_MODE=true
   ```

2. **Free Mode Features**:
   - Uses only free search providers: **Hacker News Algolia** and **GitHub Search API**
   - Uses **local embeddings** (sentence-transformers) instead of paid API embeddings
   - Automatically reduces limits to avoid rate limits (max 5 pages per query, max 100 queries per run)
   - All other features work the same (extraction, clustering, scoring)

3. **Limitations in Free Mode**:
   - Lower rate limits (GitHub: 60 requests/hour without token, 5000/hour with `GITHUB_TOKEN`)
   - Fewer results per query (max 5 pages vs 10+ in paid mode)
   - Local embeddings require `sentence-transformers` and `torch` (installed automatically)
   - Clustering may be skipped if embeddings fail to load

4. **Running in Free Mode**:
   ```bash
   # Set in .env
   FREE_MODE=true
   
   # Optional: Add GitHub token for higher rate limits
   GITHUB_TOKEN=your_github_token_here
   
   # Start services
   docker-compose up -d
   ```

5. **Testing Free Mode**:
   ```bash
   # Run the end-to-end test harness
   python tools/test_end_to_end_free_mode.py \
     --seed-topics "retail tech" "AI compliance" \
     --free-mode
   ```

The test harness will create a run, wait for completion, export results, and generate a detailed test report (`TEST_REPORT_FREE_MODE.md`).

### LLM Providers

- **Default**: Mistral GPT (chat + `mistral-embed` for embeddings) using `MISTRAL_API_KEY`.
- **Optional**: OpenAI (`OPENAI_API_KEY`) – switch via `LLM_PROVIDER=openai`.
- **Embeddings**: 
  - In **Free Mode**: Local embeddings using `sentence-transformers` (CPU-friendly, no API key required)
  - In **Paid Mode**: Mistral by default (set `MISTRAL_API_KEY`). Set `EMBEDDING_PROVIDER=openai` for OpenAI embeddings.

### Blocked / Robots Policy

- Robots.txt is checked **before** every fetch. Disallowed URLs are immediately marked `robots_blocked`.
- HTTP 401/403/429, CAPTCHAs, auth walls, and paywalls are treated as **hard blocks**. No bypass, stealth, or Selenium shims are used.
- Blocked URLs trigger safe fallbacks:
  - SERP-only extraction (low-confidence placeholder records)
  - Secondary sources (GitHub, Product Hunt, Hacker News, App Stores, RSS, open registries)
  - Manual review queue in the UI
- Every skipped domain is logged so you can audit compliance later.

### Continuous Autonomous Mode

- Set `CONTINUOUS_MODE=true` to keep discovering without manual seeds.
- Configure cadence via `RUN_INTERVAL_MINUTES` (default 180).
- Topic seeds are generated from Product Hunt, Hacker News, GitHub, and curated RSS feeds. Tune via `AUTO_SEED_SOURCES` and `AUTO_SEED_MAX_TOPICS`.
- The frontend “New Run” page includes a Continuous Mode toggle plus a status card showing the last auto topics and the next scheduled run.
- Each topic can spawn its own run (set `AUTO_SEED_SPLIT_BY_TOPIC=true`) so you can over-provision work across multiple worker shards.

### Scaling & Parallelism

- The worker process now spins up `WORKER_CONCURRENCY` (fallback `MAX_WORKERS`) asynchronous shards inside each container. Increase the value (or run `docker compose up --scale worker=4 -d`) to fan out across languages/topics.
- Per-subsystem semaphores (`MAX_CONCURRENT_SEARCHES`, `MAX_CONCURRENT_FETCHES`, etc.) let you saturate the machine while still respecting robots.txt and per-domain throttling.

### Local Development

#### Backend Setup

1. Navigate to backend directory:
```bash
cd backend
```

2. Create virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Set up environment variables (copy from `.env.example`)

5. Initialize database:
```bash
python -m backend.db.init_db
```

6. Run the backend:
```bash
uvicorn backend.main:app --reload --port 8000
```

#### Worker Setup

1. Navigate to worker directory:
```bash
cd worker
```

2. Use the same virtual environment or create a new one

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Run the worker:
```bash
python -m gsr_worker.main
```

#### Frontend Setup

1. Navigate to frontend directory:
```bash
cd frontend
```

2. Install dependencies:
```bash
npm install
```

3. Run the development server:
```bash
npm run dev
```

## Usage

### Starting a Discovery Run

1. Open the frontend at http://localhost:3000
2. Click "New Run" in the navigation
3. Decide whether to toggle **Continuous Mode**. When enabled, seed topics become optional and the worker re-runs discovery automatically using auto-generated prompts.
4. Fill in the form:
   - **Seed Topics**: Required unless continuous mode is active.
   - **Core Languages**: Pick at least one of EN/FR/RU (no defaults are preselected).
   - **Exploration Languages**: Pick any subset of PT/ES/ZH/DE/IT/UK/PL.
   - **Max Pages per Query** and **Strict Robots** as needed.
5. Click "Start Discovery Run" or "Start Continuous Run".
5. Monitor progress in the "Runs" page
6. View results in the "Results" page once complete and use the **Manual Review** tab to inspect any blocked URLs

### Example Run Commands

You can also trigger runs via the API:

```bash
curl -X POST http://localhost:8000/api/v1/runs \
  -H "Content-Type: application/json" \
  -d '{
    "seed_topics": ["AI for retail operations", "field data collection"],
    "max_pages_per_query": 10,
    "languages_core": ["en"],
    "languages_explore": ["pt","es","de"],
    "strict_robots": true
  }'
```

### Data Location

All data is stored locally:

- **Database**: `backend/data/startup_radar.db` (SQLite) or configured Postgres
- **Raw HTML**: `backend/data/raw_pages/{run_id}/`
- **Exports**: `backend/data/exports/{run_id}/` (worker now emits CSV/JSON/Markdown snapshots automatically at the end of every run)

## Architecture

### Directory Structure

```
.
├── backend/           # FastAPI backend service
│   ├── backend/
│   │   ├── api/       # API routes
│   │   ├── core/      # Core business logic
│   │   ├── db/        # Database models and migrations
│   │   └── main.py    # FastAPI app entry point
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/          # React frontend
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   └── App.tsx
│   ├── package.json
│   └── Dockerfile
├── worker/            # Background processing pipeline
│   ├── worker/
│   │   ├── search/    # Search orchestrator
│   │   ├── fetch/     # Page fetcher
│   │   ├── extract/   # Entity extraction
│   │   └── cluster/   # Concept clustering
│   ├── requirements.txt
│   └── Dockerfile
├── shared/            # Shared schemas
│   └── schemas/       # Pydantic models
├── docker-compose.yml
├── .env.example
└── README.md
```

### Key Components

1. **Search Orchestrator**: Generates multilingual queries and fetches results from multiple providers
2. **Page Fetcher**: Respects robots.txt, fetches pages with Playwright, extracts clean text
3. **Entity Extractor**: Uses LLM to extract structured startup data
4. **Concept Clustering**: Groups startups by concept using embeddings
5. **Ranking System**: Ranks concepts by traction, replicability, and market size

## Continuous Mode

The system supports **continuous autonomous mode** where it automatically generates seed topics and runs discovery periodically:

1. **Enable Continuous Mode**:
   ```env
   CONTINUOUS_MODE=true
   RUN_INTERVAL_MINUTES=180  # Run every 3 hours
   ```

2. **Create a Continuous Run via API**:
   ```bash
   curl -X POST http://localhost:8000/api/v1/runs/continuous \
     -H "Content-Type: application/json" \
     -d '{
       "languages_core": ["en"],
       "max_pages_per_query": 5,
       "strict_robots": true,
       "free_mode": true
     }'
   ```

3. **Auto-Seed Sources**: Configure which sources to use for automatic topic generation:
   ```env
   AUTO_SEED_SOURCES=producthunt,hn,github,news
   AUTO_SEED_MAX_TOPICS=30
   ```

The worker will automatically process pending continuous runs and generate new topics from successful previous runs.

## Adding a New Search Provider

1. Create a new provider class in `worker/gsr_worker/search/providers/`:
```python
from gsr_worker.search.base import SearchProvider

class MySearchProvider(SearchProvider):
    async def search(self, query: str, lang: str, max_results: int) -> List[SearchResult]:
        # Implement search logic
        pass
```

2. Register it in `worker/gsr_worker/search/orchestrator.py`:
```python
from gsr_worker.search.providers.my_provider import MySearchProvider

providers = [
    SerpAPIProvider(),
    TavilyProvider(),
    MySearchProvider(),  # Add here
]
```

3. Add API key to `.env.example` and environment configuration

## Adding More Languages

1. Add language templates in `worker/gsr_worker/search/query_generator.py`:
```python
LANGUAGE_TEMPLATES = {
    # ... existing languages
    "es": ["startup de {topic}", "empresa {topic}", ...],
}
```

2. Update language detection in the query generator
3. The system will automatically detect and expand to new languages found in results

## LLM Providers

Global Startup Radar supports multiple LLM providers for entity extraction:

### Mistral AI (Recommended - Default)

Mistral is the default and recommended provider. It offers excellent performance and cost-effectiveness.

**Setup:**
1. Get your API key from [Mistral AI](https://mistral.ai)
2. Set in `.env`:
   ```env
   LLM_PROVIDER=mistral
   MISTRAL_API_KEY=your_key_here
   MISTRAL_MODEL=mistral-small-latest  # or mistral-medium-latest, mistral-large-latest
   ```

**Features:**
- JSON mode support for structured extraction
- Lower cost than OpenAI
- Fast response times
- Excellent multilingual support

### OpenAI (Optional Fallback)

OpenAI can be used as a fallback if Mistral is unavailable.

**Setup:**
```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_key_here
LLM_MODEL=gpt-4o-mini  # or gpt-4, gpt-3.5-turbo
```

### Switching Providers

The system automatically selects the provider based on:
1. `LLM_PROVIDER` environment variable
2. Available API keys (Mistral preferred if both exist)
3. Falls back to OpenAI if Mistral unavailable

## Blocked / Robots Policy

### Strict Anti-Circumvention Policy

**Global Startup Radar enforces a strict anti-circumvention scraping policy:**

1. **Robots.txt Compliance**: If `robots.txt` disallows a URL, we **DO NOT** fetch it at all. No exceptions.

2. **No Bypass Attempts**: If a site blocks access (401, 403, 429), shows CAPTCHA, paywall, or auth wall:
   - We **DO NOT** attempt Selenium/stealth/bypass techniques
   - We **DO NOT** use Playwright for evasion
   - We **DO NOT** retry with different user agents or headers
   - We mark the page as `blocked` and move to fallback scenarios

3. **Playwright Usage**: Playwright is **ONLY** used for legitimate JavaScript rendering on allowed pages, **NEVER** for bypassing blocks.

### Approved Fallback Scenarios

When a page is blocked, the system applies these ethical alternatives:

1. **SERP-Only Extraction**: Extract minimal information from search result snippets/titles
   - Creates low-confidence startup records from available SERP data
   - No page fetch required

2. **Secondary Allowed Sources**: Automatically query public, opt-in sources (GitHub repositories, Apple App Store listings, public press releases) while respecting robots.txt of those domains

3. **Manual Review Queue**: Blocked URLs are flagged for manual review
   - Stored in database with reason (robots_blocked, paywall, captcha, etc.)
   - Visible in the UI under each run’s “Manual Review” tab

### Blocked Status Codes

Pages are marked as `blocked` for:
- `robots_blocked`: Disallowed by robots.txt
- `blocked`: HTTP 401, 403, 429, CAPTCHA detected, paywall detected, auth required
- `error`: Network/timeout errors (non-blocking)

## Configuration

### Environment Variables

See `.env.example` for all available configuration options:

**LLM Configuration:**
- `LLM_PROVIDER`: `mistral` (default), `openai`, or `local`
- `MISTRAL_API_KEY`: Mistral API key (recommended)
- `MISTRAL_MODEL`: Model name (default: `mistral-small-latest`)
- `OPENAI_API_KEY`: OpenAI API key (optional fallback)
- `LLM_MODEL`: OpenAI model name (default: `gpt-4o-mini`)
- `LLM_TEMPERATURE`: Temperature for LLM (default: 0.3)

**Database:**
- `DATABASE_URL`: Database connection (default: SQLite)

**Search Providers:**
- `SERPAPI_KEY`, `TAVILY_API_KEY`, `BRAVE_API_KEY`, `BING_API_KEY`: At least one recommended

**Secondary Signal Collectors:**
- `ENABLE_GITHUB_COLLECTOR`, `ENABLE_PRODUCTHUNT_COLLECTOR`, `ENABLE_HN_COLLECTOR`, `ENABLE_APPSTORE_COLLECTOR`, `ENABLE_NEWS_COLLECTOR`, `ENABLE_CORPORATE_COLLECTOR`
- `GITHUB_TOKEN`, `PRODUCT_HUNT_TOKEN`: Optional API keys for richer signal payloads

**Rate Limiting & Concurrency:**
- `RATE_LIMIT_PER_DOMAIN`: Seconds between requests per domain (default: 5)
- `MAX_CONCURRENT_FETCHES`: Maximum parallel fetches (default: `min(8, CPU*2)`)
- `MAX_CONCURRENT_EXTRACTIONS`: Parallel LLM extractions (default: `min(4, CPU)`)
- `WORKER_CONCURRENCY` / `MAX_WORKERS`: Dynamic worker scaling cap (default: `min(CPU*2, 16)`)

## Testing

### Unit Tests (No Network Required)

Run unit tests for Mistral client (mocked):
```bash
cd worker
pytest tests/test_mistral_client.py -v
```

### Integration Tests (Requires API Keys)

Run integration tests with real Mistral API:
```bash
cd worker
# Set MISTRAL_API_KEY in environment
pytest tests/test_integration_mistral.py -v -m integration
```

Run all tests:
```bash
cd worker
pytest tests/ -v
```

### Frontend Tests

```bash
cd frontend
npm test
```

## Troubleshooting

### Database Issues

If you encounter database errors, try resetting:
```bash
cd backend
rm data/startup_radar.db
python -m backend.db.init_db
```

### Rate Limiting

If you hit rate limits, increase `RATE_LIMIT_PER_DOMAIN` in `.env` or reduce `max_pages_per_query`.

### Memory Issues

For large runs, consider:
- Reducing `max_pages_per_query`
- Using Postgres instead of SQLite
- Increasing Docker memory limits

## License

MIT

## Contributing

Contributions welcome! Please ensure all tests pass and code follows the existing style.

#   f i n d _ m y _ s t a r t u p 
 
 