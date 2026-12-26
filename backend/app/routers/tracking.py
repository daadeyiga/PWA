from datetime import date

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.tracking import ManualSessionIn, ManualSessionPatch, SessionOut, StartRequest, StopRequest, TrackingState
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
def sessions(
    from_: date = Query(alias="from"),
    to: date = Query(),
    category_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    source: Literal["live", "manual"] | None = None,
    db: Session = Depends(get_db),
):
    """Work sessions that touch the days from..to (inclusive), newest first."""
    return service.list_sessions(db, from_, to, category_id, task_id, source)


@router.post("/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def add_manual(body: ManualSessionIn, db: Session = Depends(get_db)):
    """Log time you forgot to track. It counts as work, like live time."""
    return service.create_manual(db, body)


@router.patch("/sessions/{session_id}", response_model=SessionOut)
def edit_manual(session_id: uuid.UUID, body: ManualSessionPatch, db: Session = Depends(get_db)):
    return service.update_manual(db, session_id, body)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_manual(session_id: uuid.UUID, db: Session = Depends(get_db)):
    service.delete_manual(db, session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
