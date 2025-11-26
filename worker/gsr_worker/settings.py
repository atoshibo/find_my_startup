"""
Centralised runtime settings for the worker.
Derives concurrency settings from CPU count while allowing env overrides.
"""
from __future__ import annotations

import os
import multiprocessing


CPU_CORES = max(1, multiprocessing.cpu_count())


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if not value:
        return default
    try:
        return max(1, int(value))
    except ValueError:
        return default


def _env_list(name: str, default: list[str]) -> list[str]:

    value = os.getenv(name)
    if not value:
        return list(default)
    return [item.strip() for item in value.split(",") if item.strip()]


MAX_WORKERS = _env_int(
    "WORKER_CONCURRENCY",
    _env_int("MAX_WORKERS", min(CPU_CORES * 2, 32)),
)
MAX_CONCURRENT_SEARCHES = _env_int("MAX_CONCURRENT_SEARCHES", min(CPU_CORES * 2, 64))
MAX_CONCURRENT_FETCHES = _env_int("MAX_CONCURRENT_FETCHES", min(CPU_CORES * 3, 128))
MAX_CONCURRENT_EXTRACTIONS = _env_int("MAX_CONCURRENT_EXTRACTIONS", min(CPU_CORES, 32))
MAX_CONCURRENT_LLM_CALLS = _env_int("MAX_CONCURRENT_LLM_CALLS", min(CPU_CORES, 32))
MAX_CONCURRENT_SECONDARY_CALLS = _env_int(
    "MAX_CONCURRENT_SECONDARY_CALLS", min(CPU_CORES * 2, 64)
)
FETCH_WORKER_COUNT = _env_int(
    "FETCH_WORKER_COUNT",
    min(MAX_CONCURRENT_FETCHES, max(2, CPU_CORES)),
)
EXTRACTION_WORKER_COUNT = _env_int(
    "EXTRACTION_WORKER_COUNT",
    min(MAX_CONCURRENT_EXTRACTIONS, max(1, CPU_CORES // 2 or 1)),
)

# Domain throttle (seconds between hits) to preserve ethical scraping
RATE_LIMIT_PER_DOMAIN = float(os.getenv("RATE_LIMIT_PER_DOMAIN", "5"))

ALLOW_BLOCKED_PAGE_QUEUE = os.getenv("ALLOW_BLOCKED_PAGE_QUEUE", "false").lower() == "true"
allow_blocked_page_queue = ALLOW_BLOCKED_PAGE_QUEUE

# Secondary collectors toggles
ENABLE_GITHUB_COLLECTOR = os.getenv("ENABLE_GITHUB_COLLECTOR", "true").lower() == "true"
ENABLE_PRODUCTHUNT_COLLECTOR = (
    os.getenv("ENABLE_PRODUCTHUNT_COLLECTOR", "true").lower() == "true"
)
ENABLE_HN_COLLECTOR = os.getenv("ENABLE_HN_COLLECTOR", "true").lower() == "true"
ENABLE_APPSTORE_COLLECTOR = (
    os.getenv("ENABLE_APPSTORE_COLLECTOR", "true").lower() == "true"
)
ENABLE_NEWS_COLLECTOR = os.getenv("ENABLE_NEWS_COLLECTOR", "true").lower() == "true"
ENABLE_CORPORATE_COLLECTOR = (
    os.getenv("ENABLE_CORPORATE_COLLECTOR", "true").lower() == "true"
)

# Continuous mode configuration
CONTINUOUS_MODE = os.getenv("CONTINUOUS_MODE", "false").lower() == "true"
RUN_INTERVAL_MINUTES = _env_int("RUN_INTERVAL_MINUTES", 180)
AUTO_SEED_MAX_TOPICS = _env_int("AUTO_SEED_MAX_TOPICS", 30)
AUTO_SEED_SOURCES = [
    source.strip()
    for source in os.getenv(
        "AUTO_SEED_SOURCES", "producthunt,hn,github,news"
    ).split(",")
    if source.strip()
]
AVAILABLE_LANGUAGES = ["en", "fr", "ru", "pt", "es", "zh", "de", "it", "uk", "pl"]
CONTINUOUS_CORE_LANGUAGES = _env_list(
    "CONTINUOUS_CORE_LANGUAGES", AVAILABLE_LANGUAGES
)
CONTINUOUS_EXPLORATION_LANGUAGES = _env_list(
    "CONTINUOUS_EXPLORATION_LANGUAGES", []
)
AUTO_SEED_SPLIT_BY_TOPIC = os.getenv("AUTO_SEED_SPLIT_BY_TOPIC", "true").lower() == "true"
MAX_AUTO_RUNS_PER_CYCLE = _env_int("MAX_AUTO_RUNS_PER_CYCLE", 12)

# Language defaults
CORE_LANGUAGES = _env_list("CORE_LANGUAGES", AVAILABLE_LANGUAGES)
EXPLORATION_LANGUAGES = CORE_LANGUAGES[:]

# Free Mode configuration
FREE_MODE = os.getenv("FREE_MODE", "false").lower() == "true"

# Embeddings configuration
EMBEDDING_PROVIDER = os.getenv(
    "EMBEDDING_PROVIDER", "local" if FREE_MODE else ("mistral" if os.getenv("MISTRAL_API_KEY") else "local")
).lower()
MISTRAL_EMBED_MODEL = os.getenv("MISTRAL_EMBED_MODEL", "mistral-embed")
EMBED_BATCH_SIZE = _env_int("EMBED_BATCH_SIZE", 32)
EMBED_CONCURRENCY = _env_int("EMBED_CONCURRENCY", 4)
LOCAL_EMBED_MODEL = os.getenv("LOCAL_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

