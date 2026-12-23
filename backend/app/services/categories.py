import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.task import OPEN_STATUSES, Task


def _open_tasks_subquery():
    return (
        select(func.count(Task.id))
        .where(Task.category_id == Category.id, Task.deleted_at.is_(None), Task.status.in_(OPEN_STATUSES))
        .correlate(Category)
        .scalar_subquery()
    )


def _as_out(category: Category, open_tasks: int) -> dict:
    return {
        "id": category.id,
        "name": category.name,
        "color": category.color,
        "icon": category.icon,
        "archived_at": category.archived_at,
        "open_tasks": open_tasks,
    }


def _get(db: Session, category_id: uuid.UUID) -> Category:
    category = db.get(Category, category_id)  # row level security hides other users' rows
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    return category


def _open_task_count(db: Session, category_id: uuid.UUID) -> int:
    return db.scalar(
        select(func.count(Task.id)).where(
            Task.category_id == category_id, Task.deleted_at.is_(None), Task.status.in_(OPEN_STATUSES)
        )
    )


def _name_taken(db: Session, name: str, ignore_id: uuid.UUID | None = None) -> bool:
    query = select(Category.id).where(func.lower(Category.name) == name.lower())
    if ignore_id:
        query = query.where(Category.id != ignore_id)
    return db.scalar(query) is not None


def list_categories(db: Session, include_archived: bool) -> list[dict]:
    query = select(Category, _open_tasks_subquery()).order_by(Category.archived_at.is_not(None), func.lower(Category.name))
    if not include_archived:
        query = query.where(Category.archived_at.is_(None))
    return [_as_out(c, n) for c, n in db.execute(query)]


def create_category(db: Session, user_id: str, name: str, color: str, icon: str | None) -> dict:
    if _name_taken(db, name):
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a category with that name")
    category = Category(user_id=uuid.UUID(user_id), name=name, color=color, icon=icon)
    db.add(category)
    db.commit()
    return _as_out(category, 0)


def update_category(db: Session, category_id: uuid.UUID, changes: dict) -> dict:
    category = _get(db, category_id)
    if "name" in changes and changes["name"] is not None:
        if _name_taken(db, changes["name"], ignore_id=category.id):
            raise HTTPException(status.HTTP_409_CONFLICT, "You already have a category with that name")
        category.name = changes["name"]
    if changes.get("color") is not None:
        category.color = changes["color"]
    if "icon" in changes:
        category.icon = changes["icon"]
    db.commit()
    return _as_out(category, _open_task_count(db, category.id))


def archive_category(db: Session, category_id: uuid.UUID, reassign_to: uuid.UUID | None) -> dict:
    category = _get(db, category_id)
    if category.archived_at is not None:
        return _as_out(category, 0)

    active = db.scalar(select(func.count(Category.id)).where(Category.archived_at.is_(None)))
    if active <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Keep at least one active category")

    open_tasks = _open_task_count(db, category.id)
    open_habits = db.scalar(
        text("select count(*) from habits where category_id = :c and archived_at is null"), {"c": category.id}
    )

    if open_tasks or open_habits:
        if reassign_to is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"This category has {open_tasks} open tasks and {open_habits} habits. Choose where to move them.",
            )
        if reassign_to == category.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a different category to move them to")
        target = db.get(Category, reassign_to)
        if target is None or target.archived_at is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an active category to move them to")
        db.execute(
            update(Task)
            .where(Task.category_id == category.id, Task.deleted_at.is_(None), Task.status.in_(OPEN_STATUSES))
            .values(category_id=target.id)
        )
        db.execute(
            text("update habits set category_id = :t where category_id = :c and archived_at is null"),
            {"t": target.id, "c": category.id},
        )

    category.archived_at = datetime.now(timezone.utc)
    db.commit()
    return _as_out(category, 0)


def restore_category(db: Session, category_id: uuid.UUID) -> dict:
    category = _get(db, category_id)
    category.archived_at = None
    db.commit()
    return _as_out(category, _open_task_count(db, category.id))
