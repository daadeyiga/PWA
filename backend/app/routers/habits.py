import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db
from app.schemas.habit import HabitCreate, HabitOut, HabitUpdate, HeatDay, LogRequest
from app.services import habits as service

router = APIRouter(prefix="/habits", tags=["habits"])


@router.get("", response_model=list[HabitOut])
def list_habits(include_archived: bool = False, db: Session = Depends(get_db)):
    return service.list_habits(db, include_archived)


@router.get("/heatmap", response_model=list[HeatDay])
def heatmap(weeks: Annotated[int, Query(ge=1, le=52)] = 12, db: Session = Depends(get_db)):
    """For each of the last N weeks of days: how many habits were due and how many were done."""
    return service.heatmap(db, weeks)


@router.post("", response_model=HabitOut, status_code=201)
def create_habit(body: HabitCreate, db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    return service.create_habit(db, user.id, body.model_dump())


@router.patch("/{habit_id}", response_model=HabitOut)
def update_habit(habit_id: uuid.UUID, body: HabitUpdate, db: Session = Depends(get_db)):
    return service.update_habit(db, habit_id, body.model_dump(exclude_unset=True))


@router.post("/{habit_id}/archive", response_model=HabitOut)
def archive_habit(habit_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.archive_habit(db, habit_id, True)


@router.post("/{habit_id}/restore", response_model=HabitOut)
def restore_habit(habit_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.archive_habit(db, habit_id, False)


@router.put("/{habit_id}/logs/{day}", response_model=HabitOut)
def set_log(habit_id: uuid.UUID, day: date, body: LogRequest | None = None, db: Session = Depends(get_db)):
    """Mark a day done (or skipped). Doing it twice is fine."""
    return service.set_log(db, habit_id, day, body.status if body else "done")


@router.delete("/{habit_id}/logs/{day}", response_model=HabitOut)
def delete_log(habit_id: uuid.UUID, day: date, db: Session = Depends(get_db)):
    """Untick a day."""
    return service.delete_log(db, habit_id, day)
