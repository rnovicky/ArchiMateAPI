"""
Writes tests/fixtures/parity/synthetic_parity.json: what the ArchiMate Browser
computes for the synthetic model.

    python tests/fixtures/parity/build_parity.py --browser ../ArchiMateBrowser

The graph helpers of API v2 (HLP-1 to HLP-7) must return what the browser
computes today, so that nothing changes for a user when the browser switches
to them (decision D1 in PLAN.md). The rules exist as code in the browser
only. This program runs that code, unchanged, and writes its results down:

1. it imports tests/fixtures/Synthetic_Model.xml into a throwaway database
   and reads the model back through the API, as the browser would;
2. it copies the browser's `js` folder to a temporary folder (the browser's
   own folder is only read) and runs export_parity.mjs there with Node.js;
3. it writes the result, with the browser files' checksums, next to this
   file.

Three sections are no longer computed by the browser: `folders`,
`folderOfElement` (HLP-7) and `propertyIndex` (HLP-9). Since it became a v2
client, the browser asks the API for them, so there is no browser rule left
to compare the API with. They are kept from the committed file: what the
browser computed with its own code before. `keptInputsSha256` is the
checksum of the parts of the model they depend on (the folders, the property
definitions and the elements' properties); when those change, this program
stops, since the kept sections would no longer fit the model. They must then
be updated by hand, and the tests that use them looked at again
(tests/test_query_helpers.py).

The JSON file is committed, so the test suite needs neither the browser nor
Node.js. Run this again when the synthetic model changes or when the
browser's rules do; a test fails when the model has changed since.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
MODEL = HERE.parent / "Synthetic_Model.xml"
OUTPUT = HERE / "synthetic_parity.json"

# The browser files whose rules the results come from.
RULE_FILES = ("store.js", "impact.js", "explorer.js", "nesting.js", "archimate.js")

# Sections kept from the committed file (see above), and what they depend on.
KEPT_SECTIONS = ("folders", "folderOfElement", "propertyIndex")


def kept_inputs_sha256(model: bytes) -> str:
    """Checksum of what the kept sections depend on: folders, property definitions, the elements' properties."""
    from lxml import etree

    am = "{http://www.opengroup.org/xsd/archimate/3.0/}"
    root = etree.fromstring(model)
    parts = [root.find(f"{am}organizations"), root.find(f"{am}propertyDefinitions")]
    for element in root.iter(f"{am}element"):
        parts.append(element.get("identifier").encode("utf-8"))
        parts.append(element.find(f"{am}properties"))
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part if isinstance(part, bytes) else b"-" if part is None else etree.tostring(part, method="c14n"))
    return digest.hexdigest()


def sha256(path: Path) -> str:
    # Line endings differ between checkouts; the rules do not.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read_model(tmp: Path) -> dict:
    """Import the synthetic model into a throwaway database and read it back through the API."""
    os.environ["DB_URL"] = f"sqlite:///{(tmp / 'parity.db').as_posix()}"
    os.environ["API_KEY"] = "parity"
    os.environ["API_KEYS_FILE"] = ""
    sys.path.insert(0, str(ROOT))

    from fastapi.testclient import TestClient

    from app.database import engine
    from app.main import app
    from app.models.base import Base

    Base.metadata.create_all(bind=engine)
    try:
        with TestClient(app) as client:
            client.headers.update({"X-API-Key": "parity"})
            imported = client.post(
                "/api/v2/models/import", files={"file": (MODEL.name, MODEL.read_bytes(), "application/xml")}
            )
            assert imported.status_code == 201, imported.text
            model_id = imported.json()["model"]["id"]
            base = f"/api/v2/models/{model_id}"

            def everything(path: str) -> list[dict]:
                page = client.get(f"{base}/{path}", params={"limit": 1000}).json()
                assert page["total"] == len(page["items"])
                return page["items"]

            return {
                "id": model_id,
                "elements": everything("elements"),
                "relationships": everything("relationships"),
                "views": everything("views"),
                "organizations": client.get(f"{base}/organizations").json(),
            }
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--browser", required=True, type=Path, help="Folder of the ArchiMate Browser (read only)")
    args = parser.parse_args()

    source = args.browser.resolve() / "js"
    missing = [name for name in RULE_FILES if not (source / name).is_file()]
    if missing:
        raise SystemExit(f"{source} does not look like the browser's js folder; missing: {', '.join(missing)}")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_name:
        tmp = Path(tmp_name)
        # A copy, so that nothing is written to the browser's folder, and so
        # that Node.js reads the files as modules whatever version it is.
        js = tmp / "js"
        shutil.copytree(source, js)
        (tmp / "package.json").write_text('{ "type": "module" }', encoding="utf-8")

        (tmp / "model.json").write_text(json.dumps(read_model(tmp)), encoding="utf-8")
        result = subprocess.run(
            ["node", str(HERE / "export_parity.mjs"), str(js), str(tmp / "model.json"), str(tmp / "out.json")],
            capture_output=True, text=True, encoding="utf-8",
        )
        if result.returncode != 0:
            raise SystemExit(f"node failed:\n{result.stderr[-3000:]}")
        print(result.stdout.strip())
        cases = json.loads((tmp / "out.json").read_text(encoding="utf-8"))

    committed = json.loads(OUTPUT.read_text(encoding="utf-8"))
    inputs = kept_inputs_sha256(MODEL.read_bytes())
    if committed.get("keptInputsSha256", inputs) != inputs:
        raise SystemExit(
            "The folders or the properties of Synthetic_Model.xml changed. The sections "
            f"{', '.join(KEPT_SECTIONS)} are no longer computed by the browser (it asks the API for them), "
            "so they cannot be regenerated: update them by hand to fit the model, and look again at the "
            "tests that use them (tests/test_query_helpers.py). See the docstring of build_parity.py."
        )
    document = {
        "about": "Results of the ArchiMate Browser's graph functions on Synthetic_Model.xml. "
                 "Generated by build_parity.py; do not edit. folders, folderOfElement and propertyIndex "
                 "are kept from before the browser asked the API for them (see build_parity.py).",
        "syntheticModelSha256": sha256(MODEL),
        "browserFilesSha256": {name: sha256(source / name) for name in RULE_FILES},
        "keptInputsSha256": inputs,
        **cases,
        **{name: committed[name] for name in KEPT_SECTIONS},
    }
    OUTPUT.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
