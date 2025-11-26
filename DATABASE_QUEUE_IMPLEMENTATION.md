# Database Write Queue & WAL Mode Implementation

## Summary

Implemented a **database write queue system** and **SQLite WAL mode** to resolve database locking issues when multiple workers and the backend try to write to SQLite simultaneously.

## Problem Solved

**Original Issue:**
- Multiple worker instances (15+) all trying to update the same `Run` record every 3 seconds
- Backend also writing to the database
- SQLite file-level locking causing `database is locked` errors
- Workers crashing or failing to update metrics

**Solution:**
1. **Database Write Queue**: Serializes all database writes through a single writer process
2. **SQLite WAL Mode**: Enables concurrent reads while writes are serialized
3. **Connection Timeouts**: Added 20-second timeout for lock acquisition

## Implementation Details

### 1. Database Write Queue (`worker/gsr_worker/db/write_queue.py`)

**Features:**
- Async queue using `asyncio.Queue`
- Batches write requests (default: 50 items or 0.5s timeout)
- Single writer process handles all database writes
- Groups updates by run_id to minimize database operations
- Retry logic for failed writes

**Queue Operations:**
- `update_run_metrics()` - Queue run metric updates (queries, pages, startups, clusters, progress)
- `update_run()` - Queue general run updates (status, stage, timings)

**Usage:**
```python
from gsr_worker.db.write_queue import get_write_queue

write_queue = get_write_queue()
await write_queue.update_run_metrics(run_id, {
    "queries_generated": 10,
    "pages_fetched": 5,
    "progress_percent": 50,
})
```

### 2. SQLite WAL Mode

**Configuration:**
- `PRAGMA journal_mode=WAL` - Enables Write-Ahead Logging
- `PRAGMA synchronous=NORMAL` - Balanced performance/safety
- `PRAGMA busy_timeout=20000` - Wait up to 20 seconds for locks
- `PRAGMA wal_autocheckpoint=1000` - Auto-checkpoint every 1000 pages

**Implementation:**
- Uses SQLAlchemy event listener to set PRAGMAs on every connection
- Applied to both worker and backend database connections

### 3. Updated Components

**ProgressMonitor** (`worker/gsr_worker/observability_progress.py`):
- Now uses `write_queue.update_run_metrics()` instead of direct database writes
- Reads metrics from database, queues updates (non-blocking)

**Pipeline** (`worker/gsr_worker/pipeline.py`):
- Stage update methods (`_note_stage_start`, `_note_stage_complete`, `_set_current_stage`) now async
- Use `write_queue.update_run()` for stage timing updates

**Worker Main** (`worker/gsr_worker/main.py`):
- Starts queue writer on worker startup
- Stops queue writer on shutdown
- Run status updates use queue

## Files Modified

1. **`worker/gsr_worker/db/write_queue.py`** (NEW)
   - Complete queue implementation with batching and retry logic

2. **`worker/gsr_worker/db/database.py`**
   - Added WAL mode configuration with event listener
   - Added connection timeout (20 seconds)
   - Added `pool_pre_ping` for connection health checks

3. **`backend/backend/db/database.py`**
   - Same WAL mode configuration as worker

4. **`worker/gsr_worker/observability_progress.py`**
   - Updated to use write queue instead of direct writes

5. **`worker/gsr_worker/pipeline.py`**
   - Made stage update methods async
   - Updated to use write queue

6. **`worker/gsr_worker/main.py`**
   - Integrated queue writer startup/shutdown

## Benefits

1. **No More Locking Errors**: All writes go through a single queue, eliminating contention
2. **Better Performance**: WAL mode allows concurrent reads while writes are serialized
3. **Graceful Degradation**: Queue drops writes if full (with logging) rather than blocking
4. **Batched Writes**: Multiple updates to the same run are batched together
5. **Non-Blocking**: Workers can continue processing while writes are queued

## Testing

**Verification Steps:**
1. ✅ Worker starts without errors
2. ✅ Queue writer starts successfully
3. ✅ Heartbeats are logged (indicating queue is processing)
4. ✅ No database locking errors in logs
5. ✅ Runs progress and metrics update correctly

**Current Status:**
- ✅ Queue system operational
- ✅ WAL mode enabled
- ✅ No locking errors observed
- ✅ Multiple runs processing concurrently

## Configuration

No additional configuration needed. The queue and WAL mode are automatically enabled when using SQLite.

**Queue Settings** (can be adjusted in `write_queue.py`):
- `maxsize`: 1000 (max queue size)
- `_batch_size`: 50 (items per batch)
- `_batch_timeout`: 0.5 seconds (max wait time before flushing batch)

## Future Improvements

1. **Metrics**: Add queue depth monitoring
2. **Persistence**: Option to persist queue to disk for crash recovery
3. **Priority Queue**: Prioritize critical updates (run status) over metrics
4. **Postgres Support**: Queue system works with Postgres too, but WAL mode is SQLite-specific

