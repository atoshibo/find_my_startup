import io

import pytest
import asyncio
from sqlmodel import SQLModel, Session, create_engine

from backend.db import database, models
from backend.api import results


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


def _seed_run():
    with next(database.get_session()) as session:
        run = models.Run(seed_topics="[]", languages="[]")
        session.add(run)
        session.commit()
        session.refresh(run)

        query = models.SearchQuery(run_id=run.id, query_text="test", language="en")
        session.add(query)
        session.commit()
        session.refresh(query)

        result = models.SearchResult(
            query_id=query.id,
            url="https://example.com",
            title="Example",
            snippet="snippet",
            rank=1,
            provider="test",
        )
        session.add(result)
        session.commit()
        session.refresh(result)

        page_raw = models.PageRaw(
            search_result_id=result.id,
            url=result.url,
            html_content="<html></html>",
            fetch_status="success",
        )
        session.add(page_raw)
        session.commit()
        session.refresh(page_raw)

        page_clean = models.PageClean(
            page_raw_id=page_raw.id,
            title="Example",
            main_text="Example text",
            headings="[]",
            company_name_candidates="[]",
            keywords="[]",
        )
        session.add(page_clean)
        session.commit()
        session.refresh(page_clean)

        startup = models.StartupExtracted(
            run_id=run.id,
            page_clean_id=page_clean.id,
            startup_name="AutoCo",
            short_description="Testing export pipeline",
            traction_signals="{}",
            funding_signals="{}",
            source_urls="[]",
            confidence_score=0.7,
        )
        session.add(startup)
        session.commit()
        return run.id


def test_export_returns_startups_without_clusters():
    run_id = _seed_run()
    with next(database.get_session()) as session:
        response = asyncio.run(results.export_csv(run_id, session))
    csv_content = response.body.decode()
    assert "AutoCo" in csv_content
    assert "startup_name" in csv_content.splitlines()[0]

