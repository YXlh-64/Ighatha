"""FastAPI application: /api/v1 routes, uniform errors, security headers and the bundled SPA."""
from __future__ import annotations

import logging
import os
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .api import public, teams, households, logistics, review, donations, operations
from .api import admin, assistant
from .api import coordination
from .assistant.state import lifespan as assistant_lifespan
from .config import get_settings
from .db import database_error_reason
from .errors import AppError

log = logging.getLogger("relief")

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def _error(status: int, code: str, message: str, cid: str, field_errors=None, extra=None) -> JSONResponse:
    body = {"code": code, "message": message, "correlation_id": cid}
    if field_errors:
        body["field_errors"] = field_errors
    if extra:
        body.update({k: v for k, v in extra.items() if k not in body})
    return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})


def create_app() -> FastAPI:
    get_settings().validate_server()
    app = FastAPI(
        title="Connected Relief API",
        lifespan=assistant_lifespan,
        version="1.0.0",
        openapi_url="/api/v1/openapi.json",
        docs_url=None,  # Swagger UI loads remote assets; the OpenAPI JSON is served locally instead.
        redoc_url=None,
    )

    if get_settings().allowed_origins:
        from fastapi.middleware.cors import CORSMiddleware
        app.add_middleware(CORSMiddleware, allow_origins=list(get_settings().allowed_origins),
                           allow_credentials=True, allow_methods=["GET","POST","PATCH","PUT","DELETE"],
                           allow_headers=["Content-Type","X-CSRF-Token","Idempotency-Key"])

    @app.middleware("http")
    async def correlation_and_headers(request: Request, call_next):
        cid = request.headers.get("X-Correlation-ID", "")[:64] or uuid.uuid4().hex
        request.state.cid = cid
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = CSP
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def cid(request: Request) -> str:
        return getattr(request.state, "cid", uuid.uuid4().hex)

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        response = _error(exc.status, exc.code, exc.message, cid(request), exc.field_errors, exc.extra)
        if exc.status == 429:
            response.headers["Retry-After"] = "60"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        fields = {}
        for e in exc.errors():
            loc = ".".join(str(x) for x in e.get("loc", ()) if x not in ("body", "query", "path"))
            fields[loc or "_"] = e.get("msg", "invalid")
        return _error(422, "invalid", "Some fields are invalid.", cid(request), fields)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, str(exc.detail), cid(request))

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc: IntegrityError):
        log.info("integrity conflict cid=%s", cid(request))
        return _error(409, "conflict", "This change conflicts with the current state. Reload and retry.",
                      cid(request))

    @app.exception_handler(OperationalError)
    async def db_error(request: Request, exc: OperationalError):
        request_id = cid(request)
        sqlstate = getattr(exc.orig, "sqlstate", None)
        log.warning("database error cid=%s reason=%s sqlstate=%s", request_id,
                    database_error_reason(exc.orig), sqlstate or "unknown")
        return _error(503, "database_unavailable", "The database is unavailable. Retry shortly.", request_id)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        log.error("unhandled %s cid=%s", type(exc).__name__, cid(request))
        return _error(500, "internal_error", "Something went wrong. Your input was not lost; retry.",
                      cid(request))

    app.include_router(assistant.router, prefix="/api/v1")
    app.include_router(operations.router, prefix="/api/v1")
    app.include_router(donations.router, prefix="/api/v1")
    app.include_router(review.router, prefix="/api/v1")
    app.include_router(households.router, prefix="/api/v1")
    app.include_router(logistics.router, prefix="/api/v1")
    app.include_router(teams.router, prefix="/api/v1")
    app.include_router(public.router, prefix="/api/v1")
    app.include_router(coordination.router, prefix="/api/v1")
    app.include_router(admin.router, prefix="/api/v1")

    static_dir = get_settings().static_dir
    index = os.path.join(static_dir, "index.html")
    if os.path.isdir(os.path.join(static_dir, "assets")):
        app.mount("/assets", StaticFiles(directory=os.path.join(static_dir, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            raise AppError(404, "not_found", "unknown API route")
        candidate = os.path.realpath(os.path.join(static_dir, path))
        if path and os.path.commonpath([os.path.realpath(static_dir), candidate]) == os.path.realpath(static_dir) and os.path.isfile(candidate):
            return FileResponse(candidate)
        if os.path.isfile(index):
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"status": "API running; web bundle not built"}, status_code=200)

    return app


app = create_app()
