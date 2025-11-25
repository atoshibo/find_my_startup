"""
CLI runner for processing BlockedPageTask entries with Playwright.

Usage:
    python -m tools.selenium_runner --once
    python -m tools.selenium_runner --loop --sleep 15
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.exc import OperationalError
from sqlmodel import Session, select

from gsr_worker.db import models
from gsr_worker.db.database import engine

LOGGER = logging.getLogger("selenium_runner")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)

SCREENSHOT_DIR = Path(os.getenv("BLOCKED_PAGE_SCREENSHOT_DIR", "data/blocked_screenshots"))
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

PLAYWRIGHT_TIMEOUT_MS = int(os.getenv("PLAYWRIGHT_TIMEOUT_MS", "30000"))


@contextmanager
def session_scope():
    session = Session(engine)
    try:
        yield session
    finally:
        session.close()


def _select_next_task(session: Session) -> Optional[models.BlockedPageTask]:
    """Fetch the next pending task, using SKIP LOCKED when available."""
    statement = (
        select(models.BlockedPageTask)
        .where(models.BlockedPageTask.status == models.BlockedPageStatus.PENDING)
        .order_by(models.BlockedPageTask.created_at)
        .with_for_update(skip_locked=True)
    )
    try:
        task = session.exec(statement).first()
        if task:
            LOGGER.info("Claimed task %s for run %s", task.id, task.run_id)
        return task
    except OperationalError as exc:
        # Database (e.g., SQLite) does not support FOR UPDATE SKIP LOCKED.
        LOGGER.debug("FOR UPDATE SKIP LOCKED not supported (%s); falling back", exc)
        fallback_stmt = (
            select(models.BlockedPageTask)
            .where(models.BlockedPageTask.status == models.BlockedPageStatus.PENDING)
            .order_by(models.BlockedPageTask.created_at)
        )
        task = session.exec(fallback_stmt).first()
        if task:
            LOGGER.info("Claimed task %s for run %s (no skip locked)", task.id, task.run_id)
        return task


def _mark_status(session: Session, task: models.BlockedPageTask, status: models.BlockedPageStatus, error: Optional[str] = None):
    task.status = status
    task.error_message = error
    task.updated_at = datetime.utcnow()
    session.add(task)
    session.commit()


def _capture_with_playwright(url: str) -> tuple[str, Optional[str], str]:
    """Fetch page using Playwright synchronously."""
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
    except ImportError as exc:  # pragma: no cover - dependency missing on host
        raise RuntimeError("Playwright is required to run this script. pip install playwright") from exc

    LOGGER.debug("Launching Playwright for %s", url)
    screenshot_path: Optional[str] = None

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=PLAYWRIGHT_TIMEOUT_MS)
        except PlaywrightTimeout as exc:
            browser.close()
            raise RuntimeError(f"Timeout loading {url}: {exc}") from exc

        html = page.content()
        final_url = page.url

        timestamp = int(time.time())
        safe_name = "".join(ch if ch.isalnum() else "_" for ch in (page.title() or "page"))[:60]
        screenshot_file = SCREENSHOT_DIR / f"{safe_name}_{timestamp}.png"
        try:
            page.screenshot(path=str(screenshot_file), full_page=True)
            screenshot_path = str(screenshot_file)
        except Exception as exc:  # pragma: no cover - screenshot optional
            LOGGER.warning("Failed to capture screenshot for %s: %s", url, exc)

        browser.close()
        return html, screenshot_path, final_url


def process_one_task() -> bool:
    """Process at most one blocked page task. Returns True if a task was processed."""
    with session_scope() as session:
        task = _select_next_task(session)
        if not task:
            LOGGER.info("No pending blocked-page tasks found.")
            return False

        _mark_status(session, task, models.BlockedPageStatus.PROCESSING)
        task_id = task.id

    with session_scope() as session:
        task = session.get(models.BlockedPageTask, task_id)
        if not task:
            LOGGER.warning("Task %s disappeared before processing", task_id)
            return False

        try:
            html, screenshot_path, final_url = _capture_with_playwright(task.url)
            task.html_snapshot = html
            task.screenshot_path = screenshot_path
            task.final_url = final_url
            _mark_status(session, task, models.BlockedPageStatus.COMPLETED)
            LOGGER.info("Completed task %s (%s)", task.id, task.url)
        except Exception as exc:
            LOGGER.error("Failed task %s (%s): %s", task.id, task.url, exc)
            _mark_status(session, task, models.BlockedPageStatus.FAILED, error=str(exc))
        return True


def main():
    parser = argparse.ArgumentParser(description="Process BlockedPageTask entries with Playwright.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--once", action="store_true", help="Process at most one task (default).")
    group.add_argument("--loop", action="store_true", help="Run forever, polling for new tasks.")
    parser.add_argument("--sleep", type=int, default=10, help="Seconds to sleep between loop iterations when no tasks.")

    args = parser.parse_args()
    if not args.once and not args.loop:
        args.once = True

    LOGGER.info("Starting selenium_runner in %s mode", "loop" if args.loop else "once")

    if args.loop:
        while True:
            processed = process_one_task()
            if not processed:
                time.sleep(args.sleep)
    else:
        processed = process_one_task()
        sys.exit(0 if processed else 1)


if __name__ == "__main__":
    main()

