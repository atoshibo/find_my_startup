import json

import pytest
from sqlmodel import SQLModel, create_engine, Session, select

from gsr_worker.db import models, database
from gsr_worker.linking.linker import EntityLinker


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


def _seed_page(session: Session) -> models.PageClean:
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
        title="Test",
        main_text="Some content",
        headings="[]",
        company_name_candidates="[]",
        keywords="[]",
    )
    session.add(page_clean)
    session.commit()
    session.refresh(page_clean)
    return run, page_clean


def test_entity_linker_merges_aliases():
    linker = EntityLinker()
    with next(database.get_session()) as session:
        run, page = _seed_page(session)
        extraction_a = models.StartupExtracted(
            run_id=run.id,
            page_clean_id=page.id,
            startup_name="Acme AI",
            short_description="Builds AI tools",
            traction_signals="{}",
            funding_signals="{}",
            source_urls="[]",
        )
        extraction_b = models.StartupExtracted(
            run_id=run.id,
            page_clean_id=page.id,
            startup_name="AcmeAI",
            short_description="Another description",
            traction_signals="{}",
            funding_signals="{}",
            source_urls="[]",
        )
        session.add(extraction_a)
        session.add(extraction_b)
        session.commit()

    linker.link_run(run.id)

    with next(database.get_session()) as session:
        canonicals = session.exec(
            select(models.StartupCanonical).where(models.StartupCanonical.run_id == run.id)
        ).all()
        assert len(canonicals) == 1
        canonical = canonicals[0]
        assert canonical.canonical_name == "Acme AI"
        assert "AcmeAI" in json.loads(canonical.aliases)
        linked = session.exec(
            select(models.StartupExtracted).where(models.StartupExtracted.canonical_id == canonical.id)
        ).all()
        assert len(linked) == 2

