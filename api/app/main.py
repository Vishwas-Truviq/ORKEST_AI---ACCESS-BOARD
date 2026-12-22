from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.background import BackgroundTask

from .config import Settings, get_settings
from .distribution import KeepAwake
from .pg_repository import PostgresRepository
from .repository import Repository
from .routes.activate import router as activate_router
from .routes.admin import router as admin_router
from .security import RateLimiter, validate_pepper


def create_app(*, repo: Repository | None = None, settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    if cfg.expected_replicas > 1 and not cfg.allow_process_local_rate_limit:
        raise RuntimeError(
            "The activation rate limiter is process-local, so EXPECTED_REPLICAS > 1 would multiply the quota. "
            "Run a single instance, enforce a shared limit at the ingress and set "
            "ALLOW_PROCESS_LOCAL_RATE_LIMIT=true to acknowledge it."
        )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if repo is not None:
            application.state.repo = repo
            yield
            return
        validate_pepper(cfg.access_code_pepper)
        if not cfg.database_url:
            raise RuntimeError("DATABASE_URL must be configured.")
        pg = PostgresRepository(cfg.database_url, cfg.access_code_pepper)
        application.state.repo = pg
        try:
            yield
        finally:
            pg.close()

    app = FastAPI(
        title="Orkest AI Enterprise Access Board API",
        version="0.1.0",
        lifespan=lifespan,
    )
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings
    app.state.rate_limiter = RateLimiter(
        limit=cfg.rate_limit_per_minute,
        fail_limit=cfg.rate_limit_fail_limit,
        lock_seconds=cfg.rate_limit_lock_seconds,
    )
    if repo is not None:
        app.state.repo = repo

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    keep_awake = KeepAwake()

    @app.api_route("/health", methods=["GET", "HEAD"])
    def health() -> JSONResponse:
        """For the uptime monitor: keeps the database awake and, after the answer is sent, the license server (InstaBox) too."""
        wake = BackgroundTask(keep_awake.ping, cfg)
        try:
            ok = bool(app.state.repo.ping())
        except Exception:
            ok = False
        if not ok:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "degraded", "database": "error"},
                background=wake,
            )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"status": "ok", "database": "ok"},
            background=wake,
        )

    app.include_router(admin_router)
    app.include_router(activate_router)
    return app


app = create_app()
