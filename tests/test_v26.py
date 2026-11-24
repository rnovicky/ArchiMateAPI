"""
Release 2.6.0: folders by their path of labels in POST …/resolve (BL-40), for
folders without an XMI identifier, such as all folders exported by Archi.
"""

from __future__ import annotations

import pytest

from .test_v23 import SYNTHETIC


def resolve(s, **body):
    return s.client.post(f"{s.base}/resolve", json=body)


def _folders(s) -> dict[tuple, int]:
    """Path of labels -> id, for every folder of the model; the first where sibling folders share a label."""
    out = {}

    def walk(items, path):
        for o in items:
            if o.get("label") is None:
                continue
            here = (*path, o["label"])
            out.setdefault(here, o["id"])
            walk(o.get("children") or [], here)

    walk(s.client.get(f"{s.base}/organizations").json(), ())
    return out


def test_paths(synthetic):
    folders = _folders(synthetic)
    resp = resolve(synthetic, folderPaths=[["Application", "ERP domain"], ["Application"], ["Application", "Gone"], ["Gone"]])
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"folderPaths": [folders[("Application", "ERP domain")], folders[("Application",)], None, None]}


def test_every_folder(synthetic):
    folders = _folders(synthetic)
    paths = list(folders)
    body = resolve(synthetic, folderPaths=[list(p) for p in paths]).json()
    assert body["folderPaths"] == [folders[p] for p in paths]


def test_with_identifiers(synthetic):
    body = resolve(synthetic, xmiIdentifiers=["app-erp"], folderPaths=[["Business"]]).json()
    assert body == {
        "items": {"app-erp": {"kind": "element", "id": synthetic.elements["app-erp"]}},
        "notFound": [],
        "folderPaths": [_folders(synthetic)[("Business",)]],
    }


def test_a_label_names_a_folder_not_an_item(synthetic):
    # labels are those of folders; an element's name is not a path
    assert resolve(synthetic, folderPaths=[["Application", "ERP"]]).json() == {"folderPaths": [None]}


def test_same_label_twice_takes_the_first(synthetic):
    first = synthetic.client.post(f"{synthetic.base}/organizations", json={"label": "Twice", "sortOrder": 0}).json()
    synthetic.client.post(f"{synthetic.base}/organizations", json={"label": "Twice", "sortOrder": 1})
    assert resolve(synthetic, folderPaths=[["Twice"]]).json() == {"folderPaths": [first["id"]]}


def test_after_a_replace_the_paths_give_the_new_ids(synthetic):
    assert synthetic.client.post(
        "/api/v2/models/import", params={"replace": "true"}, files={"file": ("m.xml", SYNTHETIC, "application/xml")},
    ).status_code == 200
    now = _folders(synthetic)
    assert resolve(synthetic, folderPaths=[["Application", "ERP domain"]]).json() == {"folderPaths": [now[("Application", "ERP domain")]]}


def test_errors(synthetic):
    assert resolve(synthetic).status_code == 422, "nothing to resolve"
    assert resolve(synthetic, folderPaths=[[]]).status_code == 422, "an empty path"
    assert resolve(synthetic, folderPaths=[["a"]] * 1001).status_code == 422


@pytest.mark.real_model
def test_the_real_model(real_model):
    folders = _folders(real_model)
    paths = list(folders)
    body = resolve(real_model, folderPaths=[list(p) for p in paths]).json()
    assert body["folderPaths"] == [folders[p] for p in paths]
