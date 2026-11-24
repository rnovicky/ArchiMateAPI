import contextlib
import json
import logging
import re
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from sqlalchemy import text

# Import all ORM models so Base.metadata is populated.
import app.models  # noqa: F401
from app import context
from app.config import settings
from app.database import engine
from app.services import events
from app.services.model_links import LinkScheduler
from app.version import API_VERSIONS, APP_VERSION

logger = logging.getLogger(__name__)

from app.routers import v2  # noqa: E402  (after model import is intentional)
from app.routers import (  # noqa: E402
    elements,
    model_metadata,
    models,
    organizations,
    properties,
    property_definitions,
    relationships,
    views,
)

@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Starts the updates of linked models (BL-42) when the server is set up for them."""
    scheduler = LinkScheduler() if LinkScheduler.wanted() else None
    if scheduler is not None:
        scheduler.start()
    yield
    events.hub.close()
    if scheduler is not None:
        scheduler.stop()


app = FastAPI(
    lifespan=_lifespan,
    title="ArchiMate API",
    version=APP_VERSION,
    description=(
        "REST API for ArchiMate 3 models stored in a relational database, with import from "
        "and export to the ArchiMate 3 Open Exchange Format. See xmi_oas.json for the full "
        "description, which is what /openapi.json serves."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)


# ------------------------------------------------------------------ OpenAPI spec
#
# GET /openapi.json (and therefore /docs and /redoc) serve the hand-maintained
# xmi_oas.json rather than FastAPI's auto-generated schema. xmi_oas.json is the
# project's canonical API description — curated descriptions/examples beyond
# what route docstrings alone produce — and is kept in sync with the actual
# routes by hand; falls back to the auto-generated schema if the file is ever
# missing or invalid, so the app still starts and serves *some* spec.
#
# Every path in the file is written out under /api/v2.

_OAS_PATH = Path(__file__).resolve().parent.parent / "xmi_oas.json"


def _custom_openapi() -> dict:
    if app.openapi_schema:
        return app.openapi_schema
    try:
        with open(_OAS_PATH, encoding="utf-8") as f:
            app.openapi_schema = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "Could not load %s (%s) — falling back to the auto-generated OpenAPI schema.",
            _OAS_PATH, exc,
        )
        app.openapi_schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
    return app.openapi_schema


app.openapi = _custom_openapi


# ------------------------------------------------------------------ exception handlers

_HTTP_CODE_MAP: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    412: "PRECONDITION_FAILED",
    422: "UNPROCESSABLE_ENTITY",
    428: "PRECONDITION_REQUIRED",
    500: "INTERNAL_SERVER_ERROR",
    503: "SERVICE_UNAVAILABLE",
}


def _request_id(request: Request) -> dict:
    """MU-24: the request's id in an error answer, to find it in the log and the record of changes."""
    rid = getattr(request.state, "request_id", None)
    return {"requestId": rid} if rid else {}


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    code = getattr(exc, "code", None) or _HTTP_CODE_MAP.get(exc.status_code, "ERROR")
    content = {"code": code, "message": exc.detail, **_request_id(request)}
    if getattr(exc, "details", None) is not None:
        content["details"] = exc.details  # RelationshipNotAllowed (BL-51)
    if getattr(exc, "candidates", None) is not None:
        content["candidates"] = exc.candidates  # IdentifierConflict (BL-45)
    if getattr(exc, "undoes", None) is not None:
        content["undoes"] = exc.undoes  # EditsWouldBeUndone (BL-57)
    if hasattr(exc, "last_change"):  # PreconditionFailed (MU-7)
        content["current"] = exc.current
        content["lastChange"] = exc.last_change
    return JSONResponse(status_code=exc.status_code, content=content, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    details = [f"{' → '.join(str(l) for l in e['loc'])}: {e['msg']}" for e in exc.errors()]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "code": "VALIDATION_ERROR",
            "message": "Request validation failed.",
            "details": details,
            **_request_id(request),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unexpected error in %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"code": "INTERNAL_SERVER_ERROR", "message": "An unexpected error occurred.", **_request_id(request)},
    )


# ------------------------------------------------------------------ who and which request (MU-24, 3.11.0)

_request_logger = logging.getLogger("app.requests")
_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@app.middleware("http")
async def _caller(request: Request, call_next):
    """
    Gives every request an id (or takes the caller's X-Request-Id), notes its X-Client, answers with
    X-Request-Id, and logs one line per request with the user and the key's label (REQUEST_LOG).
    """
    asked = request.headers.get("x-request-id", "")
    rid = asked if _SAFE_ID.match(asked) else uuid.uuid4().hex[:16]
    client = (request.headers.get("x-client") or "").strip()[:100] or None
    request.state.request_id = rid
    context.begin(rid, client, request.headers.get("if-match"), request.method, request.url.path)
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-Id"] = rid
    if settings.request_log and request.url.path != "/health":
        principal = getattr(request.state, "principal", None)
        who = f"{principal.name}/{principal.key_label}" if principal and principal.key_label else (
            principal.name if principal else "-")
        _request_logger.info("%s %s %d %.0f ms user=%s client=%s rid=%s", request.method, request.url.path,
                             response.status_code, (time.perf_counter() - started) * 1000, who, client or "-", rid)
    return response


# ------------------------------------------------------------------ CORS

def configure_cors(application: FastAPI, origins: list[str], max_age: int) -> bool:
    """
    Allow browsers on the given origins to call the API. With no origins the
    middleware is not added at all. Credentials stay off: authentication is a
    header, not a cookie, which is also what makes "*" a valid origin.
    """
    if not origins:
        return False
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["X-API-Key", "Content-Type", "If-None-Match", "If-Match", "X-Client", "X-Request-Id"],
        expose_headers=["Content-Disposition", "ETag", "X-Open-Lines", "X-Request-Id"],
        allow_credentials=False,
        max_age=max_age,
    )
    return True


configure_cors(app, settings.cors_origin_list, settings.cors_max_age)


# ------------------------------------------------------------------ health check

@app.get("/health", tags=["Health"], summary="Health check")
def health_check() -> JSONResponse:
    """Returns 200 when the service can reach its database, 503 when it cannot."""
    body = {"status": "ok", "version": APP_VERSION, "apiVersions": list(API_VERSIONS)}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Health check: the database is not reachable.")
        body["status"] = "unavailable"
        return JSONResponse(body, status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    return JSONResponse(body)


# ------------------------------------------------------------------ routers

_CRUD_ROUTERS = [
    models.router,
    property_definitions.router,
    elements.router,
    relationships.router,
    model_metadata.router,
    views.router,
    properties.router,
    organizations.router,
]

for _router in [*v2.routers, *_CRUD_ROUTERS]:
    app.include_router(_router, prefix="/api/v2")
