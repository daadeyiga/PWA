from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.tracking import SessionOut, StartRequest, StopRequest, TrackingState
from app.services import tracking as service

router = APIRouter(prefix="/tracking", tags=["tracking"])


@router.get("/active", response_model=TrackingState)
def active(db: Session = Depends(get_db)):
    return service.get_state(db)


@router.post("/start", response_model=TrackingState)
def start(body: StartRequest, db: Session = Depends(get_db)):
    return service.start(db, body.task_id)


@router.post("/pause", response_model=TrackingState)
def pause(db: Session = Depends(get_db)):
    return service.pause(db)


@router.post("/resume", response_model=TrackingState)
def resume(db: Session = Depends(get_db)):
    return service.resume(db)


@router.post("/stop", response_model=TrackingState)
def stop(body: StopRequest | None = None, db: Session = Depends(get_db)):
    return service.stop(db, body.complete if body else False)


@router.get("/sessions", response_model=list[SessionOut])
def sessions(from_: date = Query(alias="from"), to: date = Query(), db: Session = Depends(get_db)):
    """Work sessions that touch the days from..to (inclusive), newest first."""
    return service.list_sessions(db, from_, to)
