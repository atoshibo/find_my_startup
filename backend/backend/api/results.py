from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from typing import List, Optional
from pydantic import BaseModel
from backend.db.database import get_session
from backend.db.models import (
    Run,
    ConceptCluster,
    StartupExtracted,
    StartupCanonical,
    MomentumScore,
    ReplicabilityScore,
)
import json

router = APIRouter()


class ConceptResponse(BaseModel):
    id: int
    concept_name: str
    domain: Optional[str]
    business_model: Optional[str]
    description: str
    market_size_proxy: Optional[float]
    competition_difficulty: Optional[str]
    competitor_examples: List[str]
    traction_confidence: float
    replicability_score: float
    momentum_score: float
    startup_count: int

    class Config:
        from_attributes = True


class StartupResponse(BaseModel):
    id: int
    startup_name: str
    canonical_name: Optional[str]
    concept_label: Optional[str]
    sector: Optional[str]
    short_description: str
    traction_signals: dict
    funding_signals: dict
    price_or_business_model: Optional[str]
    geo: Optional[str]
    source_urls: List[str]
    confidence_score: float
    momentum_score: Optional[float]
    replicability_score: Optional[float]
    can_build_under_100k: Optional[bool]

    class Config:
        from_attributes = True


@router.get("/runs/{run_id}/concepts", response_model=List[ConceptResponse])
async def get_concepts(
    run_id: int,
    session: Session = Depends(get_session),
    min_replicability: Optional[float] = None,
    min_traction: Optional[float] = None
):
    """Get concepts for a run with optional filters"""
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    statement = select(ConceptCluster).where(ConceptCluster.run_id == run_id)
    
    if min_replicability is not None:
        statement = statement.where(ConceptCluster.replicability_score >= min_replicability)
    if min_traction is not None:
        statement = statement.where(ConceptCluster.traction_confidence >= min_traction)
    
    statement = statement.order_by(ConceptCluster.replicability_score.desc())
    concepts = session.exec(statement).all()
    
    return [
        ConceptResponse(
            id=concept.id,
            concept_name=concept.concept_name,
            domain=concept.domain,
            business_model=concept.business_model,
            description=concept.description,
            market_size_proxy=concept.market_size_proxy,
            competition_difficulty=concept.competition_difficulty,
            competitor_examples=json.loads(concept.competitor_examples),
            traction_confidence=concept.traction_confidence,
            replicability_score=concept.replicability_score,
            momentum_score=concept.momentum_score,
            startup_count=len(json.loads(concept.startup_ids))
        )
        for concept in concepts
    ]


@router.get("/runs/{run_id}/startups", response_model=List[StartupResponse])
async def get_startups(
    run_id: int,
    session: Session = Depends(get_session),
    concept_id: Optional[int] = None,
    sector: Optional[str] = None
):
    """Get startups for a run with optional filters"""
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    statement = select(StartupExtracted).where(StartupExtracted.run_id == run_id)
    
    if concept_id:
        concept = session.get(ConceptCluster, concept_id)
        if concept:
            startup_ids = json.loads(concept.startup_ids)
            statement = statement.where(StartupExtracted.id.in_(startup_ids))
    
    if sector:
        statement = statement.where(StartupExtracted.sector == sector)
    
    statement = statement.order_by(StartupExtracted.confidence_score.desc())
    startups = session.exec(statement).all()

    canonical_ids = [s.canonical_id for s in startups if s.canonical_id]
    canonical_map = {}
    if canonical_ids:
        canonicals = session.exec(
            select(StartupCanonical).where(StartupCanonical.id.in_(canonical_ids))
        ).all()
        canonical_map = {c.id: c for c in canonicals}

    momentum_map = {}
    replicability_map = {}
    if canonical_ids:
        momentum = session.exec(
            select(MomentumScore).where(MomentumScore.canonical_id.in_(canonical_ids))
        ).all()
        replicability = session.exec(
            select(ReplicabilityScore).where(ReplicabilityScore.canonical_id.in_(canonical_ids))
        ).all()
        momentum_map = {m.canonical_id: m.total_score for m in momentum}
        replicability_map = {
            r.canonical_id: (r.score, r.can_build_under_100k) for r in replicability
        }
    
    responses: List[StartupResponse] = []
    for startup in startups:
        canonical = canonical_map.get(startup.canonical_id)
        rep_score, rep_flag = replicability_map.get(startup.canonical_id, (None, None))
        responses.append(
            StartupResponse(
                id=startup.id,
                startup_name=startup.startup_name,
                canonical_name=canonical.canonical_name if canonical else None,
                concept_label=startup.concept_label,
                sector=startup.sector,
                short_description=startup.short_description,
                traction_signals=json.loads(startup.traction_signals),
                funding_signals=json.loads(startup.funding_signals),
                price_or_business_model=startup.price_or_business_model,
                geo=startup.geo,
                source_urls=json.loads(startup.source_urls),
                confidence_score=startup.confidence_score,
                momentum_score=momentum_map.get(startup.canonical_id),
                replicability_score=rep_score,
                can_build_under_100k=rep_flag,
            )
        )
    return responses


@router.get("/runs/{run_id}/export/csv")
async def export_csv(run_id: int, session: Session = Depends(get_session)):
    """Export run results as CSV"""
    import pandas as pd
    from io import StringIO
    
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Get all startups
    statement = select(StartupExtracted).where(StartupExtracted.run_id == run_id)
    startups = session.exec(statement).all()
    
    canonical_ids = [s.canonical_id for s in startups if s.canonical_id]
    canonical_map = {}
    momentum_map = {}
    replicability_map = {}
    if canonical_ids:
        canonicals = session.exec(
            select(StartupCanonical).where(StartupCanonical.id.in_(canonical_ids))
        ).all()
        canonical_map = {c.id: c for c in canonicals}
        momentum = session.exec(
            select(MomentumScore).where(MomentumScore.canonical_id.in_(canonical_ids))
        ).all()
        replicability = session.exec(
            select(ReplicabilityScore).where(ReplicabilityScore.canonical_id.in_(canonical_ids))
        ).all()
        momentum_map = {m.canonical_id: m.total_score for m in momentum}
        replicability_map = {
            r.canonical_id: (r.score, r.can_build_under_100k) for r in replicability
        }

    data = []
    for startup in startups:
        canonical = canonical_map.get(startup.canonical_id)
        rep_score, rep_flag = replicability_map.get(startup.canonical_id, (None, None))
        data.append({
            "startup_name": startup.startup_name,
            "canonical_name": canonical.canonical_name if canonical else None,
            "concept_label": startup.concept_label,
            "sector": startup.sector,
            "business_model": startup.price_or_business_model,
            "description": startup.short_description,
            "traction_signals": startup.traction_signals,
            "funding_signals": startup.funding_signals,
            "geo": startup.geo,
            "source_urls": startup.source_urls,
            "confidence_score": startup.confidence_score,
            "momentum_score": momentum_map.get(startup.canonical_id),
            "replicability_score": rep_score,
            "can_build_under_100k": rep_flag,
        })
    
    df = pd.DataFrame(data)
    output = StringIO()
    df.to_csv(output, index=False)
    
    from fastapi.responses import Response
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=run_{run_id}_startups.csv"}
    )


@router.get("/runs/{run_id}/export/clusters/csv")
async def export_clusters_csv(run_id: int, session: Session = Depends(get_session)):
    """Export concept clusters for a run as CSV with all required fields"""
    import pandas as pd
    from io import StringIO
    
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Get all concept clusters
    statement = select(ConceptCluster).where(ConceptCluster.run_id == run_id)
    concepts = session.exec(statement).all()
    
    data = []
    for concept in concepts:
        competitor_examples = json.loads(concept.competitor_examples)
        data.append({
            "concept_name": concept.concept_name,
            "domain": concept.domain,
            "description": concept.description,
            "market_size_proxy": concept.market_size_proxy,
            "competition_difficulty": concept.competition_difficulty,
            "competitor_examples": ", ".join(competitor_examples[:5]),  # Top 5 as comma-separated
            "momentum_score": concept.momentum_score,
            "replicability_score": concept.replicability_score,
            "can_build_under_100k": concept.replicability_score > 0.55,  # Heuristic threshold
            "traction_confidence": concept.traction_confidence,
            "startup_count": len(json.loads(concept.startup_ids)),
        })
    
    df = pd.DataFrame(data)
    output = StringIO()
    df.to_csv(output, index=False)
    
    from fastapi.responses import Response
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=run_{run_id}_clusters.csv"}
    )


@router.get("/runs/{run_id}/export/startups.json")
async def export_startups_json(run_id: int, session: Session = Depends(get_session)):
    """Export run startups as JSON"""
    from fastapi.responses import JSONResponse
    
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Get all startups
    statement = select(StartupExtracted).where(StartupExtracted.run_id == run_id)
    startups = session.exec(statement).all()
    
    canonical_ids = [s.canonical_id for s in startups if s.canonical_id]
    canonical_map = {}
    momentum_map = {}
    replicability_map = {}
    if canonical_ids:
        canonicals = session.exec(
            select(StartupCanonical).where(StartupCanonical.id.in_(canonical_ids))
        ).all()
        canonical_map = {c.id: c for c in canonicals}
        momentum = session.exec(
            select(MomentumScore).where(MomentumScore.canonical_id.in_(canonical_ids))
        ).all()
        replicability = session.exec(
            select(ReplicabilityScore).where(ReplicabilityScore.canonical_id.in_(canonical_ids))
        ).all()
        momentum_map = {m.canonical_id: m.total_score for m in momentum}
        replicability_map = {
            r.canonical_id: (r.score, r.can_build_under_100k) for r in replicability
        }

    data = []
    for startup in startups:
        canonical = canonical_map.get(startup.canonical_id)
        rep_score, rep_flag = replicability_map.get(startup.canonical_id, (None, None))
        data.append({
            "id": startup.id,
            "startup_name": startup.startup_name,
            "canonical_name": canonical.canonical_name if canonical else None,
            "concept_label": startup.concept_label,
            "sector": startup.sector,
            "business_model": startup.price_or_business_model,
            "description": startup.short_description,
            "traction_signals": json.loads(startup.traction_signals) if startup.traction_signals else {},
            "funding_signals": json.loads(startup.funding_signals) if startup.funding_signals else {},
            "geo": json.loads(startup.geo) if startup.geo else [],
            "source_urls": json.loads(startup.source_urls) if startup.source_urls else [],
            "confidence_score": startup.confidence_score,
            "momentum_score": momentum_map.get(startup.canonical_id),
            "replicability_score": rep_score,
            "can_build_under_100k": rep_flag,
        })
    
    return JSONResponse(content=data)


@router.get("/runs/{run_id}/export/concepts.json")
async def export_concepts_json(run_id: int, session: Session = Depends(get_session)):
    """Export concept clusters as JSON"""
    from fastapi.responses import JSONResponse
    
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    # Get all concept clusters
    statement = select(ConceptCluster).where(ConceptCluster.run_id == run_id)
    concepts = session.exec(statement).all()
    
    data = []
    for concept in concepts:
        competitor_examples = json.loads(concept.competitor_examples) if concept.competitor_examples else []
        startup_ids = json.loads(concept.startup_ids) if concept.startup_ids else []
        data.append({
            "id": concept.id,
            "concept_name": concept.concept_name,
            "domain": concept.domain,
            "business_model": concept.business_model,
            "description": concept.description,
            "market_size_proxy": concept.market_size_proxy,
            "competition_difficulty": concept.competition_difficulty,
            "competitor_examples": competitor_examples,
            "momentum_score": concept.momentum_score,
            "replicability_score": concept.replicability_score,
            "traction_confidence": concept.traction_confidence,
            "startup_count": len(startup_ids),
            "startup_ids": startup_ids,
        })
    
    return JSONResponse(content=data)


