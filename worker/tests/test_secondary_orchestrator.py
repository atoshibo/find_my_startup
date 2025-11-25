import asyncio

import pytest

from gsr_worker.secondary.orchestrator import SecondarySignalOrchestrator


class DummyCollector:
    provider = "dummy"

    def __init__(self):
        self.called = False

    def is_available(self) -> bool:
        return True

    async def collect(self, canonical):
        self.called = True
        return {"ok": True}


def test_sanitize_name():
    orchestrator = SecondarySignalOrchestrator()
    assert orchestrator._sanitize_name("Peloton - Founders (New)!") == "Peloton Founders New"


@pytest.mark.asyncio
async def test_low_confidence_canonicals_skipped(monkeypatch):
    orchestrator = SecondarySignalOrchestrator()
    dummy = DummyCollector()
    orchestrator.collectors = [dummy]

    await orchestrator._process_canonical(
        {
            "id": 1,
            "canonical_name": "Example AI",
            "summary": "",
            "aliases": [],
            "sanitized_query": "Example AI",
            "confidence": 0.2,
        }
    )
    assert dummy.called is False


