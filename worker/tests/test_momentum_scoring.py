import json

import pytest
from sqlmodel import SQLModel, create_engine, Session, select

from gsr_worker.db import models, database
from gsr_worker.scoring.momentum import MomentumScorer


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


def test_momentum_scorer_persists_scores():
    scorer = MomentumScorer()
    with next(database.get_session()) as session:
        run = models.Run(seed_topics="[]", languages="[]")
        session.add(run)
        session.commit()
        session.refresh(run)

        canonical = models.StartupCanonical(run_id=run.id, canonical_name="Momentum Co.")
        session.add(canonical)
        session.commit()
        session.refresh(canonical)

        github_signal = models.StartupSignal(
            canonical_id=canonical.id,
            provider=models.SignalProvider.GITHUB,
            payload=json.dumps({"stars": 1200, "forks": 10, "pushed_at": "2024-01-01"}),
        )
        session.add(github_signal)
        session.commit()

    scorer.score_run(run.id)

    with next(database.get_session()) as session:
        record = session.exec(
            select(models.MomentumScore).where(models.MomentumScore.canonical_id == canonical.id)
        ).first()
        assert record is not None
        assert record.total_score > 0

