import logging
from pathlib import Path
from time import perf_counter

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.logging_config import configure_logging
from app.routes.auth import router as auth_router
from app.routes.bot_status import router as bot_status_router
from app.routes.games import router as games_router
from app.routes.guilds import router as guilds_router
from app.routes.health import router as health_router
from app.routes.settings import router as settings_router


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(title=settings.app_name)
    request_logger = logging.getLogger("dashboard.requests")
    frontend_origins = {
        settings.frontend_origin,
        settings.frontend_auth_success_url,
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    }

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        session_cookie=settings.session_cookie_name,
        same_site="lax",
        https_only=False,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(frontend_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def log_dashboard_request(request, call_next):
        started_at = perf_counter()
        path = request.url.path
        method = request.method
        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = (perf_counter() - started_at) * 1000
            request_logger.exception(
                "Dashboard request failed: method=%s path=%s duration_ms=%.2f",
                method,
                path,
                elapsed_ms,
            )
            raise

        elapsed_ms = (perf_counter() - started_at) * 1000
        request_logger.info(
            "Dashboard request completed: method=%s path=%s status=%s duration_ms=%.2f",
            method,
            path,
            response.status_code,
            elapsed_ms,
        )
        return response

    app.include_router(auth_router)
    app.include_router(bot_status_router)
    app.include_router(games_router)
    app.include_router(guilds_router)
    app.include_router(settings_router)
    app.include_router(health_router)

    app_static_dir = Path(__file__).resolve().parent / "static"
    if app_static_dir.exists():
        app.mount("/static", StaticFiles(directory=app_static_dir), name="app_static")

    static_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if static_dir.exists():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="dashboard")

    return app


app = create_app()
