import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db
from app.schemas.task import Status, TaskCreate, TaskDetail, TaskOut, TaskUpdate
from app.services import tasks as service

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("", response_model=list[TaskOut])
def list_tasks(
    status: Annotated[list[Status] | None, Query()] = None,
    category_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    due_from: date | None = None,
    due_to: date | None = None,
    overdue: bool = False,
    sort: Literal["due_date", "priority", "created_at", "title"] = "due_date",
    descending: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    db: Session = Depends(get_db),
):
    return service.list_tasks(db, status, category_id, q, due_from, due_to, overdue, sort, descending, limit, offset)


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(body: TaskCreate, db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    return service.create_task(db, user.id, body.model_dump())


@router.get("/{task_id}", response_model=TaskDetail)
def get_task(task_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.get_task(db, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: uuid.UUID, body: TaskUpdate, db: Session = Depends(get_db)):
    return service.update_task(db, task_id, body.model_dump(exclude_unset=True))


@router.post("/{task_id}/complete", response_model=TaskOut)
def complete_task(task_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.complete_task(db, task_id)


@router.post("/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.cancel_task(db, task_id)


@router.post("/{task_id}/reopen", response_model=TaskOut)
def reopen_task(task_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.reopen_task(db, task_id)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: uuid.UUID, db: Session = Depends(get_db)):
    service.delete_task(db, task_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
