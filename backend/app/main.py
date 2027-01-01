import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api.routes.applications import router as applications_router
from app.api.routes.data import router as data_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.profile import router as profile_router
from app.api.routes.resumes import router as resumes_router
from app.api.routes.sources import router as sources_router
from app.api.security import ApiAccessGuard
from app.config import Settings, get_settings
from app.database.session import create_db_engine, create_session_factory, init_db
from app.logging_config import configure_logging
from app.services.file_storage import LocalFileStorage
from app.services.search_runs import (
    SearchRunManager,
    recover_interrupted_search_runs,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_FRONTEND_DIST = _REPO_ROOT / "frontend" / "dist"


def _frontend_dist(settings: Settings) -> Path:
    if settings.frontend_dist_path:
        return Path(settings.frontend_dist_path)
    return _DEFAULT_FRONTEND_DIST


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger(__name__)

    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    recovery = recover_interrupted_search_runs(
        session_factory,
        max_attempts=settings.search_run_max_attempts,
    )
    if recovery.requeued or recovery.failed:
        logger.warning(
            "recovered search runs: %d requeued, %d failed, %d already queued",
            recovery.requeued,
            recovery.failed,
            recovery.queued,
        )
    manager = SearchRunManager(session_factory, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if recovery.pending:
            manager.start()
        try:
            yield
        finally:
            manager.stop()

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        ApiAccessGuard,
        settings=settings,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.storage = LocalFileStorage(settings.storage_path)
    app.state.search_runs = manager

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(resumes_router, prefix="/api/v1")
    app.include_router(profile_router, prefix="/api/v1")
    app.include_router(jobs_router, prefix="/api/v1")
    app.include_router(applications_router, prefix="/api/v1")
    app.include_router(data_router, prefix="/api/v1")
    app.include_router(sources_router, prefix="/api/v1")

    # Serve the built frontend last so explicit API routes win. Unknown
    # non-API paths fall back to index.html for SPA routing; API paths and
    # file-like paths (assets) keep proper JSON/404 responses.
    dist = _frontend_dist(settings)
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="frontend")
        index_file = dist / "index.html"

        @app.exception_handler(404)
        async def _spa_fallback(request: Request, exc: HTTPException) -> Response:
            path = request.url.path
            last_segment = path.rstrip("/").rsplit("/", 1)[-1]
            if path.startswith("/api/") or "." in last_segment:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
            return FileResponse(index_file)

        logger.info("serving frontend from %s", dist)

    logger.info("app started environment=%s", settings.environment)
    return app
