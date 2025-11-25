import pytest
from sqlmodel import SQLModel, create_engine, Session, select

from gsr_worker.fetch.fallbacks import FallbackHandler
from gsr_worker.db import models
from gsr_worker.fetch.secondary_sources import SecondarySourceFetcher


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def create_search_entities(session):
    run = models.Run(
        seed_topics="[]",
        languages="[]"
    )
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
        title="Example Startup",
        snippet="Example snippet",
        rank=1,
        provider="test"
    )
    session.add(result)
    session.commit()
    session.refresh(result)

    page_raw = models.PageRaw(
        search_result_id=result.id,
        url=result.url,
        html_content="",
        fetch_status="blocked",
        fetch_error="Forbidden"
    )
    session.add(page_raw)
    session.commit()

    return run, query, result, page_raw


@pytest.mark.asyncio
async def test_serp_only_fallback(session, monkeypatch):
    _, _, result, page_raw = create_search_entities(session)

    fallback = await FallbackHandler.process_blocked_page(
        session=session,
        search_result=result,
        page_raw=page_raw,
        strict_robots=True
    )

    assert fallback is not None
    assert fallback["confidence_score"] == 0.2


@pytest.mark.asyncio
async def test_manual_review_created_when_no_fallback(session, monkeypatch):
    _, _, result, page_raw = create_search_entities(session)

    # Force fallback functions to return None
    monkeypatch.setattr(FallbackHandler, "extract_from_serp_result", lambda *_: None)

    async def _no_secondary(*_, **__):
        return None

    monkeypatch.setattr(SecondarySourceFetcher, "fetch_alternative", _no_secondary)

    fallback = await FallbackHandler.process_blocked_page(
        session=session,
        search_result=result,
        page_raw=page_raw,
        strict_robots=True
    )

    assert fallback is None
    items = session.exec(select(models.ManualReviewItem)).all()
    assert len(items) == 1
    assert items[0].reason == "Forbidden"

