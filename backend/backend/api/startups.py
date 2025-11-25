from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from typing import List, Optional
from pydantic import BaseModel
from backend.db.database import get_session
from backend.db.models import StartupExtracted

router = APIRouter()


@router.get("/startups/{startup_id}")
async def get_startup(startup_id: int, session: Session = Depends(get_session)):
    """Get detailed information about a specific startup"""
    startup = session.get(StartupExtracted, startup_id)
    if not startup:
        raise HTTPException(status_code=404, detail="Startup not found")
    
    import json
    return {
        "id": startup.id,
        "startup_name": startup.startup_name,
        "concept_label": startup.concept_label,
        "sector": startup.sector,
        "short_description": startup.short_description,
        "traction_signals": json.loads(startup.traction_signals),
        "funding_signals": json.loads(startup.funding_signals),
        "price_or_business_model": startup.price_or_business_model,
        "geo": startup.geo,
        "source_urls": json.loads(startup.source_urls),
        "confidence_score": startup.confidence_score,
        "created_at": startup.created_at
    }


