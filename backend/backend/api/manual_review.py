from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select
from typing import List, Optional
from pydantic import BaseModel
from backend.db.database import get_session
from backend.db.models import ManualReviewItem, ManualReviewStatus, Run

router = APIRouter()


class ManualReviewResponse(BaseModel):
    id: int
    run_id: int
    search_result_id: Optional[int]
    url: str
    reason: str
    status: ManualReviewStatus
    notes: Optional[str]
    created_at: Optional[str]
    updated_at: Optional[str]

    class Config:
        from_attributes = True


class ManualReviewUpdate(BaseModel):
    status: Optional[ManualReviewStatus] = None
    notes: Optional[str] = None


@router.get("/runs/{run_id}/manual_review", response_model=List[ManualReviewResponse])
async def list_manual_review_items(run_id: int, session: Session = Depends(get_session)):
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")

    statement = select(ManualReviewItem).where(ManualReviewItem.run_id == run_id).order_by(
        ManualReviewItem.created_at.desc()
    )
    items = session.exec(statement).all()
    return items


@router.patch("/manual_review/{item_id}", response_model=ManualReviewResponse)
async def update_manual_review_item(
    item_id: int,
    payload: ManualReviewUpdate,
    session: Session = Depends(get_session)
):
    item = session.get(ManualReviewItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Manual review item not found")

    if payload.status is not None:
        item.status = payload.status
    if payload.notes is not None:
        item.notes = payload.notes

    session.add(item)
    session.commit()
    session.refresh(item)

    return item


