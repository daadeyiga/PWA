import secrets

from fastapi import APIRouter, Header, HTTPException, status

from app.core.config import get_settings
from app.db.session import get_engine
from app.services import reviews

router = APIRouter(prefix="/internal/jobs", tags=["internal"], include_in_schema=False)

NOT_SET = {"", "change-me"}


@router.post("/daily-reviews")
def daily_reviews(x_cron_secret: str | None = Header(default=None)):
    """Called by the scheduler (every 15 minutes). Not for browsers: it needs the shared secret."""
    expected = get_settings().cron_secret
    if expected in NOT_SET:
        # never run with the placeholder secret: anyone could guess it
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "CRON_SECRET is not set")
    if x_cron_secret is None or not secrets.compare_digest(x_cron_secret.encode(), expected.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Forbidden")
    return reviews.run_daily_job(get_engine())
