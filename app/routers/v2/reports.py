"""
v2 report helpers (3.6.0): HLP-11, the relationship matrix, and HLP-12, the
hierarchy for landscape maps. API_IMPROVEMENTS_2.md specifies them; the
algorithms are in app/services/reports.py.

Both only read. They use POST because their input can be long; app/auth.py
lists them as operations for the `reader` role.
"""

import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth import authorize
from app.config import settings
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.routers._utils import conditional, get_or_404, invalid_query
from app.schemas.graph import HierarchyRequest, MatrixRequest
from app.services import graph, reports

router = APIRouter(prefix="/models", tags=["Graph"], dependencies=[Depends(authorize)])

# A grid CSV of more cells than this is refused; the list layout has no limit.
MAX_GRID_CELLS = 250_000


def _types(values) -> Optional[frozenset[str]]:
    return None if values is None else frozenset(t.value for t in values)


# ---------------------------------------------------------------------------
# HLP-11: relationship matrix
# ---------------------------------------------------------------------------

def _matrix_csv(body: MatrixRequest, rows: list[dict], columns: list[dict], cells: dict, rel_types: dict) -> Response:
    def label(item: dict) -> str:
        if body.csv_labels == "xmi":
            return item["xmiIdentifier"]
        name = item["name"] or ""
        return f"{name} ({item['type']})" if body.csv_labels == "name+type" else name

    out = io.StringIO()
    writer = csv.writer(out, delimiter=body.csv_delimiter, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    if body.csv_layout == "grid":
        writer.writerow([""] + [label(c) for c in columns])
        for row in rows:
            writer.writerow([label(row)] + [
                str(len(cells[(row["id"], c["id"])])) if (row["id"], c["id"]) in cells else "" for c in columns
            ])
    else:
        writer.writerow(["row", "row type", "column", "column type", "count", "relationship types", "intermediates"])
        for row in rows:
            for column in columns:
                paths = cells.get((row["id"], column["id"]))
                if not paths:
                    continue
                kinds = sorted({rel_types[rid] for rels, _mid in paths for rid in rels})
                middle = sorted({m for _rels, mid in paths for m in mid})
                writer.writerow([label(row), row["type"], label(column), column["type"], len(paths),
                                 " ".join(kinds), " ".join(str(m) for m in middle)])
    return Response(
        content="﻿" + out.getvalue().removesuffix("\r\n"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="matrix.csv"'},
    )


@router.post(
    "/{model_id}/graph/matrix",
    summary="Get a relationship matrix",
    description=(
        "Which elements of the row set connect to which elements of the column set: directly "
        "(`via.types`, `via.direction`) or along a path pattern of 1 to 3 steps (`via.path`, with "
        "`intermediateTypes` per intermediate position). Junctions are passed within a step; a "
        "relationship that ends on a relationship reaches that relationship's element ends; paths "
        "never repeat an element. `cells` is sparse; each lists up to 20 paths, `count` is exact. "
        "With `Accept: text/csv`: the grid (or `csvLayout: list`, one row per cell), UTF-8 with a "
        "byte order mark (since 3.6.0)."
    ),
)
def get_matrix(
    model_id: int,
    body: MatrixRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    as_csv = "text/csv" in request.headers.get("accept", "")

    def build():
        reader = graph.GraphReader(db, model_id)
        limit = settings.max_graph_elements
        row_ids = reports.resolve_set(db, model_id, body.rows)
        column_ids = reports.resolve_set(db, model_id, body.columns)
        truncated = len(row_ids) > limit or len(column_ids) > limit
        row_ids, column_ids = row_ids[:limit], column_ids[:limit]
        via = body.via
        steps = ([(_types(s.types), s.direction) for s in via.path] if via.path is not None
                 else [(_types(via.types), via.direction)])
        middle = None if via.intermediate_types is None else [_types(t) for t in via.intermediate_types]
        cells, cut = reports.matrix(reader, row_ids, column_ids, steps, middle, settings.max_matrix_paths)
        truncated = truncated or cut

        names = reports.summaries_of(db, model_id, set(row_ids) | set(column_ids))
        used_rows = {r for r, _c in cells}
        used_columns = {c for _r, c in cells}
        rows = [names[i] for i in row_ids if body.include_empty or i in used_rows]
        columns = [names[i] for i in column_ids if body.include_empty or i in used_columns]
        if body.sort == "name":
            rows.sort(key=reports.name_key)
            columns.sort(key=reports.name_key)
        elif body.sort == "count":
            per_row: dict[int, int] = {}
            per_column: dict[int, int] = {}
            for (r, c), paths in cells.items():
                per_row[r] = per_row.get(r, 0) + len(paths)
                per_column[c] = per_column.get(c, 0) + len(paths)
            rows.sort(key=lambda x: (-per_row.get(x["id"], 0), *reports.name_key(x)))
            columns.sort(key=lambda x: (-per_column.get(x["id"], 0), *reports.name_key(x)))
        rel_types = {rid: reader.relationship(rid).type for paths in cells.values() for rels, _m in paths for rid in rels}

        if as_csv:
            if body.csv_layout == "grid" and len(rows) * len(columns) > MAX_GRID_CELLS:
                raise invalid_query("csvLayout", f"a grid of {len(rows)} x {len(columns)} cells is too large; use list")
            return _matrix_csv(body, rows, columns, cells, rel_types)

        out_cells = []
        for row in rows:
            for column in columns:
                paths = cells.get((row["id"], column["id"]))
                if not paths:
                    continue
                cell = {"row": row["id"], "column": column["id"], "count": len(paths)}
                if body.details:
                    cell["paths"] = [{"relationshipIds": list(rels), "intermediateIds": list(mid)}
                                     for rels, mid in paths[: reports.PATHS_PER_CELL]]
                out_cells.append(cell)
        return {
            "rows": rows, "columns": columns, "cells": out_cells,
            "via": body.via.model_dump(mode="json", by_alias=True, exclude_none=True),
            "totals": {"rows": len(rows), "columns": len(columns), "cells": len(out_cells),
                       "paths": sum(c["count"] for c in out_cells)},
            "truncated": truncated,
        }

    return conditional(request, model, "matrix", {**body.model_dump(mode="json"), "csv": as_csv}, build)


# ---------------------------------------------------------------------------
# HLP-12: hierarchy for landscape maps
# ---------------------------------------------------------------------------

@router.post(
    "/{model_id}/graph/hierarchy",
    summary="Get the hierarchy below root elements",
    description=(
        "The elements below the roots along the nesting relationships, in their order "
        "(`out`: the source is the parent; `in`: the target is the parent, e.g. the applications "
        "that realize a capability). Every element is placed once, under its preferred parent "
        "(first by the order of `nesting`, then by relationship id; roots in their order); the "
        "other links are listed in `otherParents`. With `topLevelOnly`, roots below another root "
        "appear only there. Children are ordered by name; `properties` are returned per element "
        "(preferred `lang`, then no language, then the first value), and `propertyValues` lists "
        "the values found, for one legend. `more`: the last level has children that `maxDepth` "
        "cut off (since 3.6.0)."
    ),
)
def get_hierarchy(
    model_id: int,
    body: HierarchyRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)

    def build() -> dict:
        reader = graph.GraphReader(db, model_id)
        limit = settings.max_graph_elements
        every_root = reports.resolve_set(db, model_id, body.roots)
        names = reports.summaries_of(db, model_id, every_root)
        roots = sorted(every_root, key=lambda i: reports.name_key(names[i]))[:limit]
        rules = [(r.type.value, r.direction) for r in body.nesting]
        top, parent_of, other_parents, more, truncated = reports.hierarchy(
            reader, roots, rules, child_types=_types(body.child_types), max_depth=body.max_depth,
            top_level_only=body.top_level_only, limit=limit,
        )
        truncated = truncated or len(roots) < len(every_root)
        every = set(top) | set(parent_of)
        names.update(reports.summaries_of(db, model_id, every - set(names)))
        values = reports.property_values(db, model_id, every, body.properties, body.lang)
        children_of: dict[int, list[int]] = {}
        for child, (parent, _rel, _index) in parent_of.items():
            children_of.setdefault(parent, []).append(child)

        def node(element_id: int) -> tuple[dict, int]:
            item = dict(names[element_id])
            if body.properties:
                item["properties"] = values.get(element_id, {})
            if element_id in parent_of:
                _parent, rel_id, index = parent_of[element_id]
                item["via"] = {"relationshipId": rel_id, "type": rules[index][0]}
            kids = sorted(children_of.get(element_id, []), key=lambda i: reports.name_key(names[i]))
            built = [node(k) for k in kids]
            descendants = sum(1 + d for _n, d in built)
            if body.counts:
                item["descendants"] = descendants
            if element_id in more:
                item["more"] = True
            item["children"] = [n for n, _d in built]
            return item, descendants

        found: dict[str, set] = {name: set() for name in body.properties}
        for props in values.values():
            for name, value in props.items():
                found[name].add(value)
        return {
            "roots": [node(r)[0] for r in sorted(top, key=lambda i: reports.name_key(names[i]))],
            "otherParents": [{"id": c, "parentId": p, "relationshipId": r, "type": rules[i][0]}
                             for c, p, r, i in other_parents],
            "propertyValues": {name: sorted(v) for name, v in found.items()},
            "truncated": truncated,
        }

    return conditional(request, model, "hierarchy", body.model_dump(mode="json"), build)
