import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db
from app.schemas.goal import GoalCreate, GoalDetail, GoalOut, GoalUpdate
from app.services import goals as service

router = APIRouter(prefix="/goals", tags=["goals"])


@router.get("", response_model=list[GoalOut])
def list_goals(
    status: Literal["in_progress", "completed", "overdue"] | None = None,
    period: Literal["daily", "weekly", "monthly", "long_term"] | None = None,
    include_archived: bool = False,
    db: Session = Depends(get_db),
):
    return service.list_goals(db, status, period, include_archived)


@router.post("", response_model=GoalDetail, status_code=201)
def create_goal(body: GoalCreate, db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    return service.create_goal(db, user.id, body.model_dump())


@router.get("/{goal_id}", response_model=GoalDetail)
def get_goal(goal_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.get_goal(db, goal_id)


@router.patch("/{goal_id}", response_model=GoalDetail)
def update_goal(goal_id: uuid.UUID, body: GoalUpdate, db: Session = Depends(get_db)):
    return service.update_goal(db, goal_id, body.model_dump(exclude_unset=True))


@router.post("/{goal_id}/archive", response_model=GoalDetail)
def archive_goal(goal_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.archive_goal(db, goal_id, True)


@router.post("/{goal_id}/restore", response_model=GoalDetail)
def restore_goal(goal_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.archive_goal(db, goal_id, False)


@router.put("/{goal_id}/tasks/{task_id}", response_model=GoalDetail)
def link_task(goal_id: uuid.UUID, task_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.link_task(db, goal_id, task_id)


@router.delete("/{goal_id}/tasks/{task_id}", response_model=GoalDetail)
def unlink_task(goal_id: uuid.UUID, task_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.unlink_task(db, goal_id, task_id)
