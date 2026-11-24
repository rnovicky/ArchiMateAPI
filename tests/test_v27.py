"""
Release 2.7.0: lines without ends in the export (BL-41). The XSD lets a Line
leave out its source and target; Archi refuses such a file. The export counts
them (X-Open-Lines), GET …/export/check lists them, and omitOpenLines=true
leaves them out with the connections that end on them.
"""

from __future__ import annotations

import pytest
from lxml import etree

from .conftest import writable

AM = "{http://www.opengroup.org/xsd/archimate/3.0/}"


def _connection_ids(xml: bytes) -> list[str]:
    return [c.get("identifier") for c in etree.fromstring(xml).iter(f"{AM}connection")]


@pytest.fixture()
def with_open_lines(synthetic):
    """The synthetic model with, in the Overview: a line without ends, one without a target,
    and a line that ends on the first one."""
    s = synthetic
    url = f"{s.base}/views/{s.views['v-overview']}/connections"
    nodes = s.node_ids("v-overview")
    with writable(s.views["v-overview"]):  # as a file would have them
        free = s.client.post(url, json={"xmiIdentifier": "l-free", "type": "Line",
                                        "bendpoints": [{"x": 20, "y": 420}, {"x": 700, "y": 420}]})
        half = s.client.post(url, json={"xmiIdentifier": "l-half", "type": "Line", "sourceNodeId": nodes["n-ov-goal"]})
        on_free = s.client.post(url, json={"xmiIdentifier": "l-on-free", "type": "Line",
                                           "sourceNodeId": nodes["n-ov-shop"], "targetConnectionId": free.json()["id"]})
    assert [r.status_code for r in (free, half, on_free)] == [201, 201, 201], (free.text, half.text, on_free.text)
    return s


def test_a_model_without_open_lines_has_nothing_to_warn_about(synthetic):
    s = synthetic
    assert s.client.get(f"{s.base}/export/check").json() == {"openLines": [], "omitted": 0, "warnings": []}
    resp = s.client.get(f"{s.base}/export")
    assert resp.status_code == 200
    assert resp.headers["x-open-lines"] == "0"
    assert resp.content == s.client.get(f"{s.base}/export", params={"omitOpenLines": "true"}).content


def test_check_lists_the_open_lines(with_open_lines):
    s = with_open_lines
    body = s.client.get(f"{s.base}/export/check").json()
    view = {"viewId": s.views["v-overview"], "viewXmiIdentifier": "v-overview", "viewName": "Overview"}
    ids = s.connection_ids("v-overview")
    assert body["openLines"] == [
        {"id": ids["l-free"], "xmiIdentifier": "l-free", "missing": ["source", "target"], **view},
        {"id": ids["l-half"], "xmiIdentifier": "l-half", "missing": ["target"], **view},
    ]
    assert body["omitted"] == 3, "the two lines and the line that ends on l-free"
    assert body["warnings"] == [
        "View 'Overview': line l-free has no source and no target; the file is valid, but Archi cannot import it.",
        "View 'Overview': line l-half has no target; the file is valid, but Archi cannot import it.",
    ]


def test_export_writes_them_and_counts_them(with_open_lines):
    s = with_open_lines
    resp = s.client.get(f"{s.base}/export")
    assert resp.headers["x-open-lines"] == "2"
    assert {"l-free", "l-half", "l-on-free"} <= set(_connection_ids(resp.content))
    # valid by the XSD: the import (which validates) takes the file
    dry = s.client.post("/api/v2/models/import", params={"replace": "true", "dryRun": "true"},
                        files={"file": ("m.xml", resp.content, "application/xml")})
    assert dry.status_code == 200, dry.text


def test_omit_open_lines_leaves_them_out_with_what_ends_on_them(with_open_lines):
    s = with_open_lines
    full = _connection_ids(s.client.get(f"{s.base}/export").content)
    resp = s.client.get(f"{s.base}/export", params={"omitOpenLines": "true"})
    assert resp.status_code == 200
    assert resp.headers["x-open-lines"] == "2", "found in the model, though not written"
    assert _connection_ids(resp.content) == [c for c in full if c not in {"l-free", "l-half", "l-on-free"}]
    dry = s.client.post("/api/v2/models/import", params={"replace": "true", "dryRun": "true"},
                        files={"file": ("m.xml", resp.content, "application/xml")})
    assert dry.status_code == 200, dry.text
    assert s.client.get(f"{s.base}/export/check").json()["omitted"] == 3, "the model itself is unchanged"


def test_connections_on_a_kept_connection_stay(with_open_lines):
    s = with_open_lines
    xml = s.client.get(f"{s.base}/export", params={"omitOpenLines": "true"}).content
    assert {"c-ov-goal-assoc", "c-ov-req-flow", "c-ov-bent"} <= set(_connection_ids(xml))


def test_unknown_model(client):
    assert client.get("/api/v2/models/999999/export/check").status_code == 404
    assert client.get("/api/v2/models/999999/export", params={"omitOpenLines": "true"}).status_code == 404


def test_a_browser_on_another_origin_can_read_the_count(client, synthetic):
    from .conftest import CORS_ORIGIN

    resp = client.get(f"{synthetic.base}/export", headers={"Origin": CORS_ORIGIN})
    assert "x-open-lines" in resp.headers["access-control-expose-headers"].lower()
