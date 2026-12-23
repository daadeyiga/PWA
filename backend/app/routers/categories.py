import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db
from app.schemas.category import ArchiveRequest, CategoryCreate, CategoryOut, CategoryUpdate
from app.services import categories as service

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoryOut])
def list_categories(include_archived: bool = False, db: Session = Depends(get_db)):
    return service.list_categories(db, include_archived)


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    body: CategoryCreate, db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)
):
    return service.create_category(db, user.id, body.name, body.color, body.icon)


@router.patch("/{category_id}", response_model=CategoryOut)
def update_category(category_id: uuid.UUID, body: CategoryUpdate, db: Session = Depends(get_db)):
    return service.update_category(db, category_id, body.model_dump(exclude_unset=True))


@router.post("/{category_id}/archive", response_model=CategoryOut)
def archive_category(
    category_id: uuid.UUID, body: ArchiveRequest | None = None, db: Session = Depends(get_db)
):
    return service.archive_category(db, category_id, body.reassign_to if body else None)


@router.post("/{category_id}/restore", response_model=CategoryOut)
def restore_category(category_id: uuid.UUID, db: Session = Depends(get_db)):
    return service.restore_category(db, category_id)
