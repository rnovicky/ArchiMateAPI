"""
v2 search: ranked, paged per kind, with filters, over elements,
relationships and views (API-6).
"""

import json
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.routers._utils import (
    INCLUDE_DESCRIPTION,
    PROPERTY_OP_DESCRIPTION,
    Paging,
    csv_choices,
    get_or_404,
    invalid_query,
    paging_dependency,
    property_filter,
    wants_degree,
)
from app.schemas import ElementRead, RelationshipRead, ViewRead
from app.schemas.enums import ElementType, RelationshipType
from app.services import summaries
from app.services.layers import LAYERS, types_in_layers
from app.services.recipe_script import compile as recipe_compile
from app.services.recipe_script.syntax import ScriptError
from app.services.predicates import (
    contains,
    equals,
    has_property,
    starts_with,
    word_starts_with,
)

router = APIRouter(prefix="/models", tags=["Search"], dependencies=[Depends(authorize)])

SEARCH_PAGE_SIZE = 50
search_paging = paging_dependency(SEARCH_PAGE_SIZE)

KINDS = ("elements", "relationships", "views")
FIELDS = ("name", "documentation", "properties")

# What each kind is read from, and as what it is returned.
_KIND = {
    "elements": (Element, ElementRead),
    "relationships": (Relationship, RelationshipRead),
    "views": (View, ViewRead),
}

# The rank of an item that no part of the CASE matched; never returned,
# because the WHERE clause asks for a match.
_NO_RANK = 9


def _match_columns(owner, q: str, fields: list[str], property_name: Optional[str]):
    """
    (rank, {field: matched as 0/1}, condition) for one kind, on the folded copies of its texts (BL-54,
    3.13.1: no call of Python from SQL per row, app/models/folding.py). The rank is the
    best of: 1 name equals q, 2 name starts with q, 3 a later word of the name
    starts with q, 4 name contains q, 5 a property value contains q,
    6 documentation contains q.
    """
    whens = []
    matched = {}
    if "name" in fields:
        in_name = contains(owner.name_folded, q, folded=True)
        whens += [
            (equals(owner.name_folded, q, folded=True), 1),
            (starts_with(owner.name_folded, q, folded=True), 2),
            (word_starts_with(owner.name_folded, q, folded=True), 3),
            (in_name, 4),
        ]
        matched["name"] = in_name
    if "properties" in fields:
        in_properties = has_property(owner, name=property_name, value_contains=q)
        whens.append((in_properties, 5))
        matched["properties"] = in_properties
    if "documentation" in fields:
        in_documentation = contains(owner.documentation_folded, q, folded=True)
        whens.append((in_documentation, 6))
        matched["documentation"] = in_documentation

    rank = case(*whens, else_=_NO_RANK)
    flags = {field: case((condition, 1), else_=0).label(f"in_{field}") for field, condition in matched.items()}
    return rank.label("rank"), flags, or_(*matched.values())


def _search_kind(
    db: Session,
    kind: str,
    model_id: int,
    q: str,
    fields: list[str],
    filters: list,
    property_name: Optional[str],
    p: Paging,
) -> dict:
    owner, schema = _KIND[kind]
    conditions = [owner.model_id == model_id, *filters]
    by_name = (owner.name.is_(None), owner.name_folded, owner.id)

    if q:
        rank, flags, matches = _match_columns(owner, q, fields, property_name)
        conditions.append(matches)
        query = select(owner.id, rank, *flags.values()).where(*conditions).order_by(rank, *by_name)
    else:
        query = select(owner.id).where(*conditions).order_by(*by_name)

    total = db.execute(select(func.count()).select_from(owner).where(*conditions)).scalar()
    hits = db.execute(query.offset(p.offset).limit(p.limit)).all()

    ids = [hit.id for hit in hits]
    rows = {
        row.id: row
        for row in db.query(owner)
        .options(selectinload(owner.property_values).selectinload(PropertyValue.property_definition))
        .filter(owner.id.in_(ids))
    }

    items = []
    for hit in hits:
        if hit.id not in rows:  # deleted between the two queries (a database without one snapshot per request)
            continue
        item = schema.model_validate(rows[hit.id]).model_dump(by_alias=True, mode="json")
        if q:
            item["match"] = {
                "fields": [field for field in FIELDS if getattr(hit, f"in_{field}", 0)],
                "rank": hit.rank,
            }
        else:
            item["match"] = {"fields": [], "rank": 0}
        items.append(item)
    return {"items": items, "total": total, "limit": p.limit, "offset": p.offset}


def _select_elements(db: Session, model_id: int, text: str, allowed: Optional[set], p: Paging) -> dict:
    """3.30.0: the elements a selection of the recipe-script language matches, by name, a page of them."""
    try:
        selection = recipe_compile.parse_selection(text)
        found = recipe_compile.select(selection, recipe_compile.ModelData(db, model_id))
    except ScriptError as e:
        where = f"column {e.column}: " if e.column else ""
        raise invalid_query("select", where + e.message) from None
    if allowed is not None:
        found = [e for e in found if e.type in allowed]
    page = found[p.offset:p.offset + p.limit]
    rows = {
        row.id: row
        for row in db.query(Element)
        .options(selectinload(Element.property_values).selectinload(PropertyValue.property_definition))
        .filter(Element.id.in_([e.id for e in page]))
    }
    items = []
    for e in page:
        if e.id in rows:
            item = ElementRead.model_validate(rows[e.id]).model_dump(by_alias=True, mode="json")
            item["match"] = {"fields": [], "rank": 0}
            items.append(item)
    return {"items": items, "total": len(found), "limit": p.limit, "offset": p.offset}


def _property_groups(raw: str) -> list[list[dict]]:
    """3.20.0: the `properties` parameter, checked: a list of 1-10 groups, each of 1-10 conditions."""
    def bad(message: str):
        return invalid_query("properties", message)
    try:
        groups = json.loads(raw)
    except ValueError:
        raise bad("must be JSON: a list of groups, each a list of conditions.") from None
    if not isinstance(groups, list) or not 1 <= len(groups) <= 10:
        raise bad("must be a list of 1 to 10 groups.")
    for group in groups:
        if not isinstance(group, list) or not 1 <= len(group) <= 10:
            raise bad("each group must be a list of 1 to 10 conditions.")
        for c in group:
            if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"].strip() or set(c) - {"name", "op", "value"}:
                raise bad('each condition must be an object with "name" and optionally "op" and "value".')
            if any(c.get(k) is not None and not isinstance(c[k], str) for k in ("op", "value")):
                raise bad('"op" and "value" must be text.')
    return groups


@router.get(
    "/{model_id}/search",
    summary="Search a model",
    description=(
        "Searches elements, relationships and views. `q` is matched as a substring, without "
        "regard to case, and literally: `%` and `_` are not wildcards. The result has one paged "
        "group per requested kind; `limit` and `offset` apply to each group separately.\n\n"
        "Every item carries `match`: the `fields` in which `q` was found, and a `rank`, lower "
        "being better: 1 the name equals `q`; 2 the name starts with it; 3 a later word of the "
        "name starts with it (after a space, `-`, `_`, `.`, `(` or `[`); 4 the name contains it; "
        "5 a property value contains it; 6 the documentation contains it. Items are ordered by "
        "rank, then name, then `id`.\n\n"
        "The filters narrow the result and are combined with AND. Without `q`, a group lists "
        "every item that passes the filters applying to its kind, with `match.rank` 0; a group "
        "to which no given filter applies is empty. Without `q` and without filters the result "
        "is empty."
    ),
)
def search_model(
    model_id: int,
    q: str = Query("", description="Search text. May be empty when a filter is given."),
    kinds: Optional[str] = Query(
        None, description="Comma-separated: `elements`, `relationships`, `views`. Default: `elements,relationships`."
    ),
    in_: Optional[str] = Query(
        None,
        alias="in",
        description=(
            "Comma-separated fields that `q` is matched against: `name`, `documentation`, "
            "`properties` (property values). Default: `name,documentation`."
        ),
    ),
    element_types: Optional[str] = Query(
        None, alias="elementTypes", description="Comma-separated element types. Narrows the elements."
    ),
    relationship_types: Optional[str] = Query(
        None, alias="relationshipTypes", description="Comma-separated relationship types. Narrows the relationships."
    ),
    layers: Optional[str] = Query(
        None,
        description=(
            "Comma-separated layers: " + ", ".join(f"`{layer}`" for layer in LAYERS) + ". Narrows the "
            "elements; together with `elementTypes`, an element must pass both."
        ),
    ),
    property: Optional[str] = Query(
        None,
        description=(
            "Name of a property definition, compared without regard to case. Keeps the items "
            "that have a value of this property. With `in=properties`, `q` is also matched "
            "against the values of this property only."
        ),
    ),
    property_value: Optional[str] = Query(
        None,
        alias="propertyValue",
        description=(
            "Needs `property`. Keeps the items for which that property has exactly this value, "
            "compared without regard to case, or meets `propertyOp`."
        ),
    ),
    property_op: Optional[str] = Query(None, alias="propertyOp", description=PROPERTY_OP_DESCRIPTION),
    properties: Optional[str] = Query(
        None,
        max_length=4000,
        description=(
            "Several property conditions (3.20.0), instead of `property`: a JSON list of groups, each a list of "
            "conditions `{\"name\", \"op\", \"value\"}` (`op` and `value` as `propertyOp` and `propertyValue`). "
            "An item passes when it meets every condition of at least one group: "
            "`[[{\"name\":\"Owner\",\"op\":\"eq\",\"value\":\"Sales\"},{\"name\":\"Cost\"}],[{\"name\":\"Status\",\"op\":\"missing\"}]]` "
            "is (Owner = Sales AND Cost is set) OR Status is not set. At most 10 groups of 10 conditions."
        ),
    ),
    select_: Optional[str] = Query(
        None,
        alias="select",
        max_length=4000,
        description=(
            "A selection of elements in the language of recipe scripts (3.30.0, RECIPE_SCRIPTS.md, Selections), "
            "instead of `q`: `BusinessService, ApplicationService in layer Business where @Owner = \"Sales\" and not "
            "@Retired`. It may also start with `where`, `in` or a condition, which select among all elements. Only "
            "the elements group is filled, in the order of the names; `elementTypes` and `layers` narrow it further. "
            "A selection the API cannot read answers 422 with the column of the problem."
        ),
    ),
    include: Optional[str] = Query(None, description=INCLUDE_DESCRIPTION),
    p: Paging = Depends(search_paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    with_degree = wants_degree(include)

    wanted_kinds = csv_choices("kinds", kinds, KINDS) or ["elements", "relationships"]
    fields = csv_choices("in", in_, FIELDS) or ["name", "documentation"]
    element_type_list = csv_choices("elementTypes", element_types, [t.value for t in ElementType])
    relationship_type_list = csv_choices(
        "relationshipTypes", relationship_types, [t.value for t in RelationshipType]
    )
    layer_list = csv_choices("layers", layers, LAYERS)
    if property_value is not None and property is None:
        raise invalid_query("propertyValue", "needs `property`, the name of the property it is a value of.")

    text = q.strip()
    if select_ is not None:
        if text or property is not None or properties is not None:
            raise invalid_query("select", "cannot be combined with `q`, `property` or `properties`; put the conditions "
                                          "into the selection.")
        result = {"query": q, "select": select_}
        empty = {"items": [], "total": 0, "limit": p.limit, "offset": p.offset}
        for kind in KINDS:
            if kind in wanted_kinds:
                result[kind] = dict(empty)
        if "elements" in wanted_kinds:
            allowed = set(element_type_list) if element_type_list else None
            if layer_list:
                in_layers = set(types_in_layers(layer_list))
                allowed = in_layers if allowed is None else allowed & in_layers
            result["elements"] = _select_elements(db, model_id, select_, allowed, p)
            if with_degree:
                items = result["elements"]["items"]
                degrees = summaries.degrees(db, model_id, [item["id"] for item in items])
                for item in items:
                    item["degree"] = degrees[item["id"]]
        return JSONResponse(result)

    # The filters that apply to each kind.
    filters: dict[str, list] = {kind: [] for kind in KINDS}
    if element_type_list:
        filters["elements"].append(Element.type.in_(element_type_list))
    if layer_list:
        filters["elements"].append(Element.type.in_(types_in_layers(layer_list)))
    if relationship_type_list:
        filters["relationships"].append(Relationship.type.in_(relationship_type_list))
    if property_op is not None and property is None:
        raise invalid_query("propertyOp", "needs `property`, the name of the property it compares.")
    if property is not None:
        for kind in KINDS:
            filters[kind].append(property_filter(_KIND[kind][0], property, property_value, property_op))
    if properties is not None:
        if property is not None:
            raise invalid_query("properties", "cannot be combined with `property`; put that condition into `properties`.")
        groups = _property_groups(properties)
        for kind in KINDS:
            owner = _KIND[kind][0]
            filters[kind].append(or_(*[
                and_(*[property_filter(owner, c["name"], c.get("value"), c.get("op")) for c in group]) for group in groups
            ]))

    result: dict = {"query": q}
    for kind in KINDS:
        if kind not in wanted_kinds:
            continue
        if not text and not filters[kind]:
            result[kind] = {"items": [], "total": 0, "limit": p.limit, "offset": p.offset}
            continue
        result[kind] = _search_kind(db, kind, model_id, text, fields, filters[kind], property, p)
    if with_degree and "elements" in result:
        items = result["elements"]["items"]
        degrees = summaries.degrees(db, model_id, [item["id"] for item in items])
        for item in items:
            item["degree"] = degrees[item["id"]]
    return JSONResponse(result)
