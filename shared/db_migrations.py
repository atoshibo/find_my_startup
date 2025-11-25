"""
Shared helpers for keeping lightweight SQLite schemas in sync without Alembic.

We only add idempotent ALTER TABLE statements so multiple services (backend +
worker) can safely call these migrations on startup.
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.engine import Engine


def _table_columns(engine: Engine, table: str) -> set[str]:
    with engine.connect() as conn:
        if engine.url.get_backend_name().startswith("sqlite"):
            result = conn.execute(text(f"PRAGMA table_info('{table}')"))
            return {row[1] for row in result.fetchall()}
        inspector_rows = conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = :table"
            ),
            {"table": table},
        )
        return {row[0] for row in inspector_rows.fetchall()}


def ensure_run_observability_columns(engine: Engine) -> None:
    """
    Adds the new observability/progress columns to the run table if they do not
    exist yet. Safe to call multiple times.
    """

    desired_columns = {
        "current_stage": "TEXT DEFAULT 'pending'",
        "progress_percent": "INTEGER DEFAULT 0",
        "stage_timings": "TEXT DEFAULT '{}'",
        "last_heartbeat_at": "TIMESTAMP NULL",
        "started_at": "TIMESTAMP NULL",
        "completed_at": "TIMESTAMP NULL",
    }

    existing = _table_columns(engine, "run")
    missing = {name: ddl for name, ddl in desired_columns.items() if name not in existing}

    if not missing:
        return

    with engine.begin() as conn:
        for column_name, ddl in missing.items():
            conn.execute(text(f"ALTER TABLE run ADD COLUMN {column_name} {ddl}"))


def upsert_stage_timings(engine: Engine, run_id: int, stage: str, key: str) -> None:
    """
    Utility for older migrations/scripts that may need to backfill timing data.
    Currently unused but kept for completeness.
    """

    payload = {"ts": datetime.utcnow().isoformat(), "stage": stage, "key": key}
    statement = text(
        "UPDATE run SET stage_timings = json_set("
        "COALESCE(NULLIF(stage_timings, ''), '{}'), "
        "json_quote(:json_path), json_quote(:value)"
        ") WHERE id = :run_id"
    )
    with engine.begin() as conn:
        conn.execute(
            statement,
            {
                "run_id": run_id,
                "json_path": f"$.{stage}.{key}",
                "value": payload["ts"],
            },
        )


