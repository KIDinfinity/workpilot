from fastapi import FastAPI

from app.core.config import get_settings
from app.routes import health


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="WorkPilot API", version=settings.app_version)
    app.include_router(health.router)
    return app


app = create_app()
