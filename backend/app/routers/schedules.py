import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.schedule import ScheduleCreate, ScheduleOut, ScheduleUpdate
from app.services import schedules as service

router = APIRouter(prefix="/schedules", tags=["planner"])


@router.get("", response_model=list[ScheduleOut])
def list_schedules(
    from_: date = Query(alias="from"),
    to: date = Query(),
    db: Session = Depends(get_db),
):
    """Planned blocks that touch the days from..to (inclusive), days counted in the user's time zone."""
    return service.list_schedules(db, from_, to)


@router.post("", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
def create_schedule(body: ScheduleCreate, db: Session = Depends(get_db)):
    return service.create_schedule(db, body.task_id, body.start_at, body.end_at)


@router.patch("/{schedule_id}", response_model=ScheduleOut)
def move_schedule(schedule_id: uuid.UUID, body: ScheduleUpdate, db: Session = Depends(get_db)):
    return service.move_schedule(db, schedule_id, body.start_at, body.end_at)


@router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(schedule_id: uuid.UUID, db: Session = Depends(get_db)):
    service.delete_schedule(db, schedule_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
