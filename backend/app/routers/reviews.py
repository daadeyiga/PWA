from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db
from app.schemas.review import ReflectionIn, ReviewOut, SummaryOut
from app.services import analytics, reviews as service

router = APIRouter(tags=["reviews"])


@router.get("/reviews", response_model=list[ReviewOut])
def list_reviews(from_: date = Query(alias="from"), to: date = Query(), db: Session = Depends(get_db)):
    """Saved daily reviews for the days from..to, newest first."""
    return service.list_reviews(db, from_, to)


@router.get("/reviews/{day}", response_model=ReviewOut)
def get_review(day: date, db: Session = Depends(get_db)):
    return service.get_review(db, day)


@router.get("/reviews/{day}/live", response_model=ReviewOut)
def live_review(day: date, db: Session = Depends(get_db)):
    """What the review would say if it were generated right now. Nothing is saved."""
    return service.live(db, day)


@router.post("/reviews/{day}/generate", response_model=ReviewOut)
def generate_review(day: date, db: Session = Depends(get_db), user: AuthUser = Depends(get_current_user)):
    """Work out the day and save it. Your reflection is kept if you regenerate."""
    return service.generate(db, user.id, day)


@router.put("/reviews/{day}/reflection", response_model=ReviewOut)
def reflection(day: date, body: ReflectionIn, db: Session = Depends(get_db)):
    return service.set_reflection(db, day, body.reflection)


@router.get("/analytics/summary", response_model=SummaryOut)
def analytics_summary(from_: date = Query(alias="from"), to: date = Query(), db: Session = Depends(get_db)):
    return analytics.summary(db, from_, to)
