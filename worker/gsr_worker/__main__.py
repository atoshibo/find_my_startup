"""
Entry point for worker module
"""
from worker.main import process_pending_runs
import asyncio

if __name__ == "__main__":
    asyncio.run(process_pending_runs())


