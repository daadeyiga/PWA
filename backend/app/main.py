from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import activity, categories, goals, habits, internal, me, notifications, reviews, schedules, tasks, tracking
from app.routers import settings as settings_router


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="MyProductivity API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(me.router)
    app.include_router(categories.router)
    app.include_router(tasks.router)
    app.include_router(schedules.router)
    app.include_router(tracking.router)
    app.include_router(habits.router)
    app.include_router(goals.router)
    app.include_router(reviews.router)
    app.include_router(notifications.router)
    app.include_router(activity.router)
    app.include_router(settings_router.router)
    app.include_router(internal.router)

    return app


app = create_app()
