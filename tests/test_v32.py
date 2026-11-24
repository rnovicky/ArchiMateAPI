"""
Release 3.2.0: the impact analysis as a semicolon CSV (BL-48).

`csvDelimiter` on POST …/graph/impact chooses the field separator of the
CSV answer: "," (the default, as before) or ";".
"""

from __future__ import annotations

import pytest

from .test_graph_helpers import s  # noqa: F401  (the fixture)

CSV = {"Accept": "text/csv"}


def test_semicolon_csv(s):
    body = {"start": [s.elements["app-kafka"]], "direction": "impact", "maxDepth": 3}
    comma = s.post("impact", body, headers=CSV)
    semicolon = s.post("impact", {**body, "csvDelimiter": ";"}, headers=CSV)
    assert comma.status_code == semicolon.status_code == 200
    assert semicolon.text.split("\r\n")[0] == '"level";"name";"type";"layer";"via relationship";"from";"xmi identifier"'
    # the same rows, only the separator differs (no field holds a quote, comma or semicolon here)
    assert semicolon.text.replace('";"', '","') == comma.text
    assert len(semicolon.text.split("\r\n")) > 2


def test_comma_by_default_and_on_request(s):
    body = {"start": [s.elements["app-kafka"]]}
    assert s.post("impact", body, headers=CSV).text.startswith('"level","name"')
    assert s.post("impact", {**body, "csvDelimiter": ","}, headers=CSV).text.startswith('"level","name"')


@pytest.mark.parametrize("delimiter", ["|", "\t", ";;", ""])
def test_other_delimiters_are_refused(s, delimiter):
    resp = s.post("impact", {"start": [s.elements["app-kafka"]], "csvDelimiter": delimiter}, headers=CSV)
    assert resp.status_code == 422


def test_the_json_answer_ignores_it(s):
    body = {"start": [s.elements["app-kafka"]]}
    assert s.post("impact", {**body, "csvDelimiter": ";"}).json()["results"] == s.post("impact", body).json()["results"]
