import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.notification import NotificationOut, UnreadCount
from app.services import notifications as service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(unread_only: bool = False, limit: int = Query(default=30, ge=1, le=100), db: Session = Depends(get_db)):
    return service.list_notifications(db, unread_only, limit)


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(db: Session = Depends(get_db)):
    return {"count": service.unread_count(db)}


@router.post("/read-all", response_model=UnreadCount)
def read_all(db: Session = Depends(get_db)):
    service.mark_all_read(db)
    return {"count": 0}


@router.post("/{notification_id}/read", response_model=NotificationOut)
def read_one(notification_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.mark_read(db, notification_id)
