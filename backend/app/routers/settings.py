from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db
from app.schemas.settings import JournalIn, JournalOut, SettingsOut, SettingsPatch
from app.services import journal, settings as service

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    return service.get(db, user.id)


@router.patch("/settings", response_model=SettingsOut)
def patch_settings(body: SettingsPatch, db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    return service.update(db, user.id, body)


@router.post("/settings/reset", response_model=SettingsOut)
def reset_settings(db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    return service.reset_preferences(db, user.id)


@router.get("/journal", response_model=list[JournalOut])
def list_journal(
    from_: date | None = Query(default=None, alias="from"),
    to: date | None = None,
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return journal.list_entries(db, from_, to, q, limit)


@router.get("/journal/{day}", response_model=JournalOut)
def get_journal(day: date, db: Session = Depends(get_db)):
    return journal.get_entry(db, day)


@router.put("/journal/{day}", response_model=JournalOut)
def put_journal(day: date, body: JournalIn, db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    return journal.save_entry(db, user.id, day, body)


@router.delete("/journal/{day}", status_code=status.HTTP_204_NO_CONTENT)
def delete_journal(day: date, db: Session = Depends(get_db)):
    journal.delete_entry(db, day)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
