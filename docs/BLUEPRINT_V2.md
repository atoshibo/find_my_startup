# Global Startup Radar – Momentum v2 Blueprint

This document captures the target system design so implementation work can stay aligned with the end goal: automatically discovering **real startups with measurable momentum** that can be **replicated under ~100k€**.

## 1. High-Level Flow

```
Search Orchestrator (EN/FR/RU base + pt/es/zh/de/it/uk/pl expansion)
        ↓
Page Fetcher (strict robots.txt, anti-circumvention)
        ↓
Content Cleaner + Primary Extraction
        ↓
Entity Linking (canonical startup profiles)
        ↓
Secondary Signal Collectors (GitHub, Product Hunt, HN, Stores, News, Corporates)
        ↓
Signals Store (StartupSignals table)
        ↓
Momentum Scoring (multi-signal weighted model)
        ↓
Replicability Scoring (LLM assisted feasibility under 100k€)
        ↓
3D Clustering (concept × sector × business model)
        ↓
Exports + UI (English-only summaries, filters, rankings)
```

## 2. Modules to Implement / Extend

### 2.1 Search
- Keep EN/FR/RU templates.
- Auto-expand into pt, es, zh, de, it, uk, pl queries.
- Add new “momentum” keyword templates (e.g., “recent funding {topic}”).

### 2.2 Fetching
- Maintain strict robots.txt enforcement.
- Track `fetch_status` = `success`, `blocked`, `robots_blocked`, `serp_only`.
- Trigger fallbacks whenever blocked/disallowed.

### 2.3 Extraction
- Ensure English-only output from LLM.
- Support multiple startup mentions per page (one record per entity).

### 2.4 Entity Linking (`gsr_worker/linking/`)
- Normalise company names.
- Use fuzzy matching + embeddings to merge duplicates.
- Output canonical profile IDs used downstream.

### 2.5 Secondary Signals (`gsr_worker/secondary/`)
Collectors (async, rate-limited, public APIs only):
1. GitHub – stars, forks, releases, commits.
2. Product Hunt – upvotes, launch date.
3. Hacker News – mentions/scores.
4. App Store / Play Store – installs, ratings, last update.
5. News RSS – number of articles in last 90 days.
6. Open Corporates / registries – incorporation date.

Write results to `startup_signals` table keyed by canonical startup ID.

### 2.6 Momentum Scoring (`gsr_worker/scoring/momentum.py`)
Weighted sum:
| Signal | Weight |
| --- | --- |
| Funding recency | 0.30 |
| News velocity | 0.25 |
| GitHub activity | 0.15 |
| User traction (apps/stars) | 0.10 |
| Business signals (customers, partners) | 0.10 |
| Search visibility growth | 0.05 |
| Product update recency | 0.03 |
| Social buzz (PH/HN) | 0.02 |

### 2.7 Replicability Scoring (`gsr_worker/scoring/replicability.py`)
- LLM analyses complexity, moat, CAC, infra cost, OSS alternatives.
- Output `replicability_score` 0..1 and `can_build_under_100k` boolean (`score > 0.55`).

### 2.8 Clustering v2
- Use embeddings -> UMAP -> HDBSCAN to produce clusters labelled by concept/sector/business model.
- Store results in `concept_clusters` with additional metadata (dominant model, replicability stats).

### 2.9 UI / API
- Show Momentum + Replicability columns.
- Filters for momentum tier, replicability, traction type.
- Manual review tab lists blocked URLs + reasons.

## 3. Database Additions

- `startup_canonicals` – canonical entity per startup.
- `startup_signals` – JSON fields for each secondary collector.
- `momentum_scores` – per startup momentum output + breakdown.
- `replicability_scores` – LLM output, booleans.

(Actual SQLModel definitions will be added during implementation.)

## 4. Fallback Scenarios
1. SERP-only extraction (low confidence, English summary).
2. Secondary source lookup (GitHub/ProductHunt/etc.).
3. Manual review queue entry.

## 5. Testing / Verification
- Unit tests for collectors, linker, scoring modules.
- Integration test for full pipeline with mocked APIs.
- Docker compose run + sample discovery verifying:
  - language expansion,
  - fallbacks triggered,
  - momentum/replicability fields populated,
  - exports produced in English.

This blueprint must remain up-to-date; modify this file first whenever the target scope changes.

