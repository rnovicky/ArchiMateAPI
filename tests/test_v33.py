"""
Release 3.3.0: the organization tree without its items (BL-49).

`foldersOnly=true` on GET …/organizations leaves out the items that
reference elements, relationships and views; the folders keep their nesting
and, with `counts=true`, counts that still cover the items. The ArchiMate MCP
server lists the sub-folders of a folder this way, without loading every item
of a large model.
"""

from __future__ import annotations


def _walk(nodes):
    for node in nodes:
        yield node
        yield from _walk(node["children"])


def test_folders_only(synthetic):
    full = synthetic.client.get(f"{synthetic.base}/organizations").json()
    folders = synthetic.client.get(f"{synthetic.base}/organizations?foldersOnly=true").json()
    is_item = lambda n: any(n.get(k) is not None for k in ("refElementId", "refRelationshipId", "refViewId"))  # noqa: E731
    assert not any(is_item(n) for n in _walk(folders))
    assert [n["id"] for n in _walk(folders)] == [n["id"] for n in _walk(full) if not is_item(n)]
    assert any(is_item(n) for n in _walk(full))


def test_folders_only_keeps_the_counts_of_the_items(synthetic):
    url = f"{synthetic.base}/organizations?counts=true"
    full = {n["id"]: n["counts"] for n in _walk(synthetic.client.get(url).json()) if "counts" in n}
    folders = {n["id"]: n["counts"] for n in _walk(synthetic.client.get(url + "&foldersOnly=true").json())}
    assert folders == full
    assert sum(c["elements"] for c in folders.values()) > 0


def test_default_is_the_full_tree(synthetic):
    url = f"{synthetic.base}/organizations"
    assert synthetic.client.get(url).json() == synthetic.client.get(url + "?foldersOnly=false").json()
