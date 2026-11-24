"""Helpers that read the application's route table, shared by several test modules."""

from __future__ import annotations

import re
from typing import Iterator

from fastapi.routing import APIRoute

from app.main import app

_PARAM_RE = re.compile(r"\{([^}]+)\}")
_VERSION_RE = re.compile(r"^/api/(v\d+)")


def api_routes() -> list[APIRoute]:
    """Every route under /api/, in registration order."""
    return [r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/api/")]


def operations() -> Iterator[tuple[str, str]]:
    """(method, path template) for every operation under /api/."""
    for route in api_routes():
        for method in sorted(route.methods - {"HEAD"}):
            yield method, route.path


def is_paged(route: APIRoute) -> bool:
    return any(
        getattr(d.call, "is_paging_dependency", False) for d in route.dependant.dependencies
    )


def paged_routes() -> list[APIRoute]:
    return [r for r in api_routes() if is_paged(r)]


def default_limit(route: APIRoute) -> int:
    """The default `limit` of a paged route, as its paging dependency declares it."""
    return next(
        d.call.default_limit
        for d in route.dependant.dependencies
        if getattr(d.call, "is_paging_dependency", False)
    )


def version_of(path: str) -> str:
    return _VERSION_RE.match(path).group(1)


def without_version(path: str) -> str:
    return _VERSION_RE.sub("", path)


def normalize(path: str) -> str:
    """Collapse parameter names, so {model_id} and {modelId} compare equal."""
    return _PARAM_RE.sub("{}", path)


def fill(path: str, values: dict[str, int] | None = None, default: int | None = None) -> str:
    """
    Replace the path parameters with ids. A parameter missing from `values`
    takes `default`; without a default that is an error, so that a new route
    with a new parameter name makes the calling test fail until it is covered.
    """
    values = values or {}

    def _replace(match: re.Match) -> str:
        name = match.group(1)
        if name in values:
            return str(values[name])
        if default is None:
            raise KeyError(f"No test id for path parameter '{name}' in {path}")
        return str(default)

    return _PARAM_RE.sub(_replace, path)
