# Free Mode Implementation Summary

This document summarizes all changes made to implement Free Mode, local embeddings, continuous mode, and the test harness.

## Overview

The Global Startup Radar now supports a **Free Mode** that operates entirely without paid API keys, using only free/public APIs and local embeddings. The system gracefully degrades when embeddings are unavailable and includes a comprehensive test harness for end-to-end validation.

## Changes Made

### 1. Free Mode Configuration

**Files Modified:**
- `worker/gsr_worker/settings.py` - Added `FREE_MODE` configuration
- `env.example` - Added `FREE_MODE` setting with documentation

**Changes:**
- Added `FREE_MODE` environment variable (default: `false`)
- When `FREE_MODE=true`, the system:
  - Uses only free search providers (HN Algolia, GitHub)
  - Prefers local embeddings over API embeddings
  - Reduces limits to avoid rate limits (max 5 pages/query, max 100 queries/run)

### 2. Free Search Providers

**Files Created:**
- `worker/gsr_worker/search/providers/github.py` - GitHub Search API provider

**Files Modified:**
- `worker/gsr_worker/search/providers/__init__.py` - Added GitHubProvider export
- `worker/gsr_worker/search/orchestrator.py` - Filter providers based on FREE_MODE

**Changes:**
- Added `GitHubProvider` that uses GitHub's free REST API
- Supports optional `GITHUB_TOKEN` for higher rate limits (5000/hour vs 60/hour)
- `SearchOrchestrator` now filters providers:
  - **Free Mode**: Only HN Algolia and GitHub
  - **Paid Mode**: All available providers (SerpAPI, Tavily, Brave, Bing, HN, GitHub)
- Automatically limits query count and pages per query in free mode

### 3. Local Embeddings

**Files Modified:**
- `worker/gsr_worker/cluster/embedding_clients.py` - Added `LocalEmbeddingClient`
- `worker/gsr_worker/cluster/clusterer.py` - Graceful handling of missing embeddings
- `worker/gsr_worker/settings.py` - Added `LOCAL_EMBED_MODEL` setting
- `worker/requirements.txt` - Added `sentence-transformers` and `torch`

**Changes:**
- Implemented `LocalEmbeddingClient` using `sentence-transformers`
- Default model: `sentence-transformers/all-MiniLM-L6-v2` (CPU-friendly, ~80MB)
- Model is cached locally to avoid re-downloading
- Works on CPU (can use GPU if available)
- Updated `get_embedding_client()` to prioritize local embeddings in free mode
- Fallback chain: local → Mistral → OpenAI
- Clusterer now gracefully skips clustering if embeddings unavailable (logs warning, doesn't fail run)

### 4. Continuous Mode API

**Files Modified:**
- `backend/backend/api/runs.py` - Added `/api/v1/runs/continuous` endpoint

**Changes:**
- New `POST /api/v1/runs/continuous` endpoint for creating continuous runs
- Accepts `free_mode` parameter (defaults to global `FREE_MODE` setting)
- Automatically sets `continuous_auto=true`
- Reduces limits in free mode

### 5. Export Endpoints

**Files Modified:**
- `backend/backend/api/results.py` - Added JSON export endpoints

**Changes:**
- Added `GET /api/v1/runs/{run_id}/export/startups.json`
- Added `GET /api/v1/runs/{run_id}/export/concepts.json`
- Existing CSV endpoints remain unchanged

### 6. Test Harness

**Files Created:**
- `tools/test_end_to_end_free_mode.py` - Comprehensive end-to-end test script

**Features:**
- Checks API health
- Creates a run with specified seed topics
- Polls run status until completion
- Fetches metrics, startups, and concepts
- Exports CSV and JSON files
- Generates detailed markdown test report (`TEST_REPORT_FREE_MODE.md`)

**Usage:**
```bash
python tools/test_end_to_end_free_mode.py \
  --seed-topics "retail tech" "AI compliance" \
  --free-mode \
  --api-url http://localhost:8000
```

### 7. Documentation

**Files Modified:**
- `README.md` - Added comprehensive Free Mode section
- `env.example` - Added `FREE_MODE`, `GITHUB_TOKEN`, `LOCAL_EMBED_MODEL` with documentation

**Changes:**
- Added "Free Mode (No Paid APIs Required)" section to README
- Documented limitations and usage
- Added continuous mode documentation
- Updated embedding provider documentation

## Testing

### Manual Testing

1. **Set Free Mode**:
   ```bash
   echo "FREE_MODE=true" >> .env
   ```

2. **Start Services**:
   ```bash
   docker-compose up -d
   ```

3. **Create a Run**:
   ```bash
   curl -X POST http://localhost:8000/api/v1/runs \
     -H "Content-Type: application/json" \
     -d '{
       "seed_topics": ["retail tech"],
       "max_pages_per_query": 3,
       "languages_core": ["en"],
       "strict_robots": true
     }'
   ```

4. **Run Test Harness**:
   ```bash
   python tools/test_end_to_end_free_mode.py \
     --seed-topics "retail tech" "AI compliance" \
     --free-mode
   ```

### Expected Behavior

**In Free Mode:**
- ✅ Only HN Algolia and GitHub providers are used
- ✅ Local embeddings are loaded (first run downloads model)
- ✅ Query count is limited to 100
- ✅ Max pages per query is limited to 5
- ✅ Clustering works with local embeddings
- ✅ If embeddings fail, clustering is skipped gracefully (run still completes)
- ✅ Exports are generated (CSV, JSON, Markdown)

**If Embeddings Unavailable:**
- ⚠️ Warning logged: "No embedding provider available. Clustering skipped."
- ✅ Run still completes successfully
- ✅ Startups are extracted and available
- ✅ No clusters are formed (expected behavior)

## Known Limitations

1. **Rate Limits**:
   - GitHub: 60 requests/hour without token, 5000/hour with token
   - HN Algolia: Public API, rate limits apply
   - Solution: Use `GITHUB_TOKEN` for higher limits

2. **Local Embeddings**:
   - First run downloads model (~80MB)
   - Requires `sentence-transformers` and `torch` (installed automatically)
   - CPU-only by default (slower than GPU, but works)

3. **Fewer Results**:
   - Free mode limits queries and pages to avoid rate limits
   - May produce fewer startups than paid mode
   - This is expected and acceptable for free operation

## Future Enhancements

1. **Additional Free Providers**:
   - Reddit API
   - Twitter/X API (if free tier available)
   - Public startup directories

2. **Embedding Optimization**:
   - Model quantization for faster CPU inference
   - Batch processing optimization

3. **Rate Limit Management**:
   - Automatic backoff and retry
   - Per-provider rate limit tracking

## Files Changed Summary

### New Files
- `worker/gsr_worker/search/providers/github.py`
- `tools/test_end_to_end_free_mode.py`
- `FREE_MODE_IMPLEMENTATION.md` (this file)

### Modified Files
- `worker/gsr_worker/settings.py`
- `worker/gsr_worker/search/orchestrator.py`
- `worker/gsr_worker/search/providers/__init__.py`
- `worker/gsr_worker/cluster/embedding_clients.py`
- `worker/gsr_worker/cluster/clusterer.py`
- `worker/requirements.txt`
- `backend/backend/api/runs.py`
- `backend/backend/api/results.py`
- `env.example`
- `README.md`

## Verification Checklist

- [x] FREE_MODE configuration added
- [x] GitHub search provider implemented
- [x] SearchOrchestrator filters providers in free mode
- [x] LocalEmbeddingClient implemented
- [x] Embedding client factory prioritizes local in free mode
- [x] Clusterer gracefully handles missing embeddings
- [x] Continuous mode API endpoint added
- [x] JSON export endpoints added
- [x] Test harness created
- [x] Documentation updated
- [x] No linting errors

## Conclusion

The Free Mode implementation is complete and ready for testing. The system now:
- ✅ Works entirely without paid APIs
- ✅ Uses local embeddings by default in free mode
- ✅ Gracefully degrades when embeddings unavailable
- ✅ Includes comprehensive test harness
- ✅ Fully documented

All changes maintain backward compatibility - existing paid mode functionality is unchanged.

