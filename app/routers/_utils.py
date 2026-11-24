"""
Shared helpers for all CRUD routers.
"""

import hashlib
import json
from typing import Any, Callable, Iterable, NamedTuple, Optional, Type, TypeVar

from fastapi import HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.archimate_model import ArchimateModel

T = TypeVar("T")

DEFAULT_PAGE_SIZE = 100


class Paging(NamedTuple):
    limit: int
    offset: int


def paging_dependency(default_limit: int = DEFAULT_PAGE_SIZE) -> Callable[..., Paging]:
    """
    Build the `limit`/`offset` dependency for a list endpoint. Every list
    endpoint must take its paging from here, so the bounds cannot differ
    between routers; tests/test_paging.py enforces that.
    """

    def _paging(
        limit: int = Query(
            min(default_limit, settings.max_page_size),
            ge=1,
            le=settings.max_page_size,
            description="Maximum number of items to return",
        ),
        offset: int = Query(0, ge=0, description="Number of items to skip"),
    ) -> Paging:
        return Paging(limit, offset)

    _paging.is_paging_dependency = True  # type: ignore[attr-defined]
    _paging.default_limit = min(default_limit, settings.max_page_size)  # type: ignore[attr-defined]
    return _paging


paging = paging_dependency()


# ------------------------------------------------------------------ list parameters

MAX_IDS = 1000


def invalid_query(name: str, message: str) -> RequestValidationError:
    """A 422 VALIDATION_ERROR for a query parameter that FastAPI cannot check by itself."""
    return RequestValidationError([{"loc": ("query", name), "msg": message, "type": "value_error"}])


def split_csv(value: Optional[str]) -> list[str]:
    """The non-empty items of a comma-separated parameter, in order, without repeats."""
    if not value:
        return []
    return list(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))


def csv_choices(name: str, value: Optional[str], allowed: Iterable[str]) -> list[str]:
    """A comma-separated parameter whose items must come from `allowed`; anything else is a 422."""
    allowed = list(allowed)
    items = split_csv(value)
    unknown = [item for item in items if item not in allowed]
    if unknown:
        raise invalid_query(
            name, f"unknown value(s): {', '.join(unknown)}. Allowed: {', '.join(allowed)}."
        )
    return items


def csv_ids(name: str, value: Optional[str]) -> Optional[list[int]]:
    """
    A comma-separated list of ids. None when the parameter is absent, so that
    "no filter" and "an empty list" stay different.
    """
    if value is None:
        return None
    items = split_csv(value)
    if len(items) > MAX_IDS:
        raise invalid_query(name, f"at most {MAX_IDS} ids may be given, got {len(items)}.")
    try:
        return [int(item) for item in items]
    except ValueError:
        raise invalid_query(name, "must be a comma-separated list of integer ids.") from None


IDS_DESCRIPTION = (
    f"Comma-separated ids, at most {MAX_IDS}. Only these items are returned; "
    "ids that do not exist in the model are ignored."
)


INCLUDE_DESCRIPTION = (
    "Comma-separated extras to add to every element. `degree` adds "
    "`degree: { outgoing, incoming }`, the number of relationships the element is the source and "
    "the target of."
)

PROPERTY_OP_DESCRIPTION = (
    "How `propertyValue` is compared: `eq` (default; equal, without regard to case), `ne` (not "
    "equal; also true for an item without the property), `contains`, `gt`, `lt` (as numbers for a "
    "property of type number or currency, where a value that is not a number never matches; as "
    "text otherwise, which orders ISO dates correctly), `exists` (the item has the property) or "
    "`missing` (it does not). `exists` and `missing` need no value."
)


def wants_degree(include: Optional[str]) -> bool:
    return "degree" in csv_choices("include", include, ("degree",))


def property_filter(owner, name: Optional[str], value: Optional[str], op: Optional[str]):
    """
    The condition for the `property` / `propertyValue` / `propertyOp`
    parameters of a list, or None when no property is named.
    """
    from app.services.predicates import PROPERTY_OPS, PROPERTY_OPS_WITHOUT_VALUE, property_condition

    if name is None:
        if value is not None or op is not None:
            raise invalid_query("property", "is needed when propertyValue or propertyOp is given.")
        return None
    (op,) = csv_choices("propertyOp", op, PROPERTY_OPS) or [None]
    if op is None:
        # As in the search: a property without a value means "has the property".
        op = "exists" if value is None else "eq"
    if op not in PROPERTY_OPS_WITHOUT_VALUE and value is None:
        raise invalid_query("propertyValue", f"is needed for propertyOp={op}.")
    return property_condition(owner, name, op, value)


def make_response(schema: BaseModel, status_code: int = 200, warnings: list[str] | None = None) -> JSONResponse:
    """
    Serialize a Pydantic schema to JSONResponse using camelCase aliases. `warnings` (BL-51,
    RELATIONSHIP_RULES=lenient) are added as a `warnings` list when there are any.
    """
    from app.schemas.common import Versioned

    content = schema.model_dump(by_alias=True, mode="json")
    if warnings:
        content["warnings"] = warnings
    response = JSONResponse(content=content, status_code=status_code)
    if isinstance(schema, Versioned):
        response.headers["ETag"] = f'"{content["version"]}"'  # MU-7: the item's version
    return response


def end_type(db: Session, model_id: int, element_id: int | None, relationship_id: int | None) -> str | None:
    """The concept of a relationship's end for the table of allowed relationships (BL-51)."""
    from app.models.element import Element
    from app.services import rules

    if element_id is None:
        return rules.RELATIONSHIP if relationship_id is not None else None
    return db.query(Element.type).filter(Element.model_id == model_id, Element.id == element_id).scalar()


def get_or_404(db: Session, orm_class: Type[T], **filters: Any) -> T:
    """
    Query for a single ORM row matching *all* keyword filters.
    Raises HTTP 404 if not found.
    """
    obj = db.query(orm_class).filter_by(**filters).first()
    if obj is None:
        name = getattr(orm_class, "__name__", "Resource")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{name} not found.",
        )
    return obj  # type: ignore[return-value]


def commit_or_409(
    db: Session,
    message: str = "A resource with this identifier already exists in this model.",
) -> None:
    """
    Commit *db*, translating a unique/FK constraint violation into HTTP 409
    instead of letting it surface as a bare 500 (matches the behavior XMI
    import already has for duplicate xmiIdentifier — see IMPROVEMENTS.md BL-17).
    """
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=message,
        ) from exc


def bump_revision(db: Session, model_id: int) -> None:
    """
    Add one to the model's revision. Call it in every handler that changes a
    model or its content, before the commit, so that the change and the new
    revision are saved together or not at all. Clients cache derived results
    per revision (see etag_for).
    """
    db.query(ArchimateModel).filter(ArchimateModel.id == model_id).update(
        {ArchimateModel.revision: ArchimateModel.revision + 1},
        synchronize_session=False,
    )


def etag_for(model: ArchimateModel, **params: Any) -> str:
    """
    ETag of a response that depends only on a model's content and on the
    request parameters: "m{model}-r{revision}-{hash}". The hash covers the
    parameters and the model's etag_salt, so a model that gets the id of a
    deleted one (SQLite reuses the highest id) has other ETags than it had
    at the same revision (BL-43).
    """
    normalised = json.dumps(
        {"params": params, "salt": model.etag_salt}, sort_keys=True, separators=(",", ":"), default=str
    )
    digest = hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]
    return f'"m{model.id}-r{model.revision}-{digest}"'


def not_modified(request: Request, etag: str) -> bool:
    """True when the client's If-None-Match header already names this ETag."""
    header = request.headers.get("if-none-match")
    if not header:
        return False
    if header.strip() == "*":
        return True
    candidates = {tag.strip().removeprefix("W/") for tag in header.split(",")}
    return etag in candidates


def conditional(request: Request, model: ArchimateModel, endpoint: str, params: dict, build: Callable[[], Any]):
    """
    Answer a request whose result depends only on the model's content and on
    `params`: with 304 when the client already has it (If-None-Match), and
    otherwise with what `build` returns, a JSON-ready value or a Response.
    Either way the response carries the ETag for the model's revision.
    """
    from fastapi.responses import Response

    headers = {"ETag": etag_for(model, endpoint=endpoint, **params), "Cache-Control": "no-cache"}
    if not_modified(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    result = build()
    response = result if isinstance(result, Response) else JSONResponse(result)
    response.headers.update(headers)
    return response


def not_found_ids(what: str, ids: Iterable[int]) -> HTTPException:
    """404 that names the ids that do not exist in the model."""
    ids = sorted(ids)
    shown = ", ".join(str(i) for i in ids[:20]) + (f" and {len(ids) - 20} more" if len(ids) > 20 else "")
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found in this model: {shown}.")
