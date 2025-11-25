from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from typing import List, Optional
from pydantic import BaseModel
from backend.db.database import get_session
from backend.db.models import ConceptCluster, StartupExtracted
import json

router = APIRouter()


class ConceptDetailResponse(BaseModel):
    id: int
    concept_name: str
    domain: Optional[str]
    description: str
    market_size_proxy: Optional[float]
    competition_difficulty: Optional[str]
    competitor_examples: List[str]
    traction_confidence: float
    replicability_score: float
    startups: List[dict]

    class Config:
        from_attributes = True


@router.get("/concepts/{concept_id}", response_model=ConceptDetailResponse)
async def get_concept_detail(concept_id: int, session: Session = Depends(get_session)):
    """Get detailed information about a concept including all startups"""
    concept = session.get(ConceptCluster, concept_id)
    if not concept:
        raise HTTPException(status_code=404, detail="Concept not found")
    
    startup_ids = json.loads(concept.startup_ids)
    statement = select(StartupExtracted).where(StartupExtracted.id.in_(startup_ids))
    startups = session.exec(statement).all()
    
    startup_data = [
        {
            "id": s.id,
            "startup_name": s.startup_name,
            "sector": s.sector,
            "short_description": s.short_description,
            "traction_signals": json.loads(s.traction_signals),
            "funding_signals": json.loads(s.funding_signals),
            "geo": s.geo,
            "confidence_score": s.confidence_score
        }
        for s in startups
    ]
    
    return ConceptDetailResponse(
        id=concept.id,
        concept_name=concept.concept_name,
        domain=concept.domain,
        description=concept.description,
        market_size_proxy=concept.market_size_proxy,
        competition_difficulty=concept.competition_difficulty,
        competitor_examples=json.loads(concept.competitor_examples),
        traction_confidence=concept.traction_confidence,
        replicability_score=concept.replicability_score,
        startups=startup_data
    )

