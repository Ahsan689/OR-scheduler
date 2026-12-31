"""FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import audit, health, imports, metrics, predictions, schedule
from app.core.config import get_settings


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, debug=settings.debug)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(audit.router)
    app.include_router(imports.router)
    app.include_router(metrics.router)
    app.include_router(predictions.router)
    app.include_router(schedule.schedule_router)
    app.include_router(schedule.proposals_router)
    return app


app = create_app()
