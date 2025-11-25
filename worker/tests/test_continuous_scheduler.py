import asyncio

import pytest
from sqlmodel import SQLModel, Session, create_engine, select

from gsr_worker.continuous.scheduler import ContinuousScheduler
from gsr_worker.db import database, models


@pytest.fixture(autouse=True)
def in_memory_db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def _get_session():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "get_session", _get_session)
    yield


@pytest.mark.asyncio
async def test_scheduler_creates_run(monkeypatch):
    scheduler = ContinuousScheduler()
    scheduler.enabled = True
    async def _fake_topics():
        return ["auto topic"]

    monkeypatch.setattr(scheduler.auto_seed, "generate_topics", _fake_topics)
    await scheduler._maybe_schedule_run()

    with next(database.get_session()) as session:
        runs = session.exec(select(models.Run)).all()
        assert len(runs) == 1
        assert runs[0].continuous_auto is True
        assert runs[0].seed_topics != "[]"

