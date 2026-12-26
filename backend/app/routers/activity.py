import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.task import Task, TaskEvent

router = APIRouter(tags=["activity"])


class ActivityOut(BaseModel):
    id: uuid.UUID
    event_type: str
    task_id: uuid.UUID
    task_title: str
    created_at: datetime


@router.get("/activity", response_model=list[ActivityOut])
def recent_activity(limit: int = Query(default=10, ge=1, le=50), db: Session = Depends(get_db)):
    """The latest things that happened to your tasks, newest first."""
    rows = db.execute(
        select(TaskEvent, Task.title)
        .join(Task, (Task.id == TaskEvent.task_id) & (Task.user_id == TaskEvent.user_id))
        .where(Task.deleted_at.is_(None))
        .order_by(TaskEvent.created_at.desc(), TaskEvent.id)
        .limit(limit)
    ).all()
    return [
        {"id": e.id, "event_type": e.event_type, "task_id": e.task_id, "task_title": title, "created_at": e.created_at}
        for e, title in rows
    ]
