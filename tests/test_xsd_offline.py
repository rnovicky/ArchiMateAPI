"""
The XSD schema is built without network access.

archimate3_Model.xsd and dc.xsd import the xml: namespace from
http://www.w3.org/2001/xml.xsd; the local copy in xsd/ is used instead, so an
offline server still validates imports instead of silently skipping it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest

from app.services import xmi_import

from .conftest import _API_ROOT, FIXTURES_DIR

XSD_DIR = _API_ROOT / "xsd"
# libxml2 fetches over its own sockets, so a dead proxy is what makes the
# network unreachable for it (monkeypatching Python's socket would not).
DEAD_PROXY = "http://127.0.0.1:9"

BUILD_OFFLINE = """
import sys
from lxml import etree
from app.services import xmi_import
schema = xmi_import._get_xsd_schema(sys.argv[1])
assert schema is not None, "schema not loaded"
valid = etree.parse(sys.argv[2]).getroot()
assert schema.validate(valid), schema.error_log
print("validated")
"""


@pytest.fixture()
def fresh_schema(monkeypatch):
    """Build the schema anew in this test; the process-wide one is restored afterwards."""
    monkeypatch.setattr(xmi_import, "_xsd_schema", None)
    monkeypatch.setattr(xmi_import, "_xsd_load_attempted", False)


def test_the_schema_is_built_with_the_network_unreachable():
    env = dict(os.environ)
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "ftp_proxy"):
        env[name] = DEAD_PROXY
    env.pop("no_proxy", None)
    env.pop("NO_PROXY", None)
    result = subprocess.run(
        [sys.executable, "-c", BUILD_OFFLINE, str(XSD_DIR), str(FIXTURES_DIR / "Basic_Model.xml")],
        cwd=_API_ROOT, env=env, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "validated" in result.stdout


def test_xml_xsd_comes_from_the_xsd_folder(fresh_schema, monkeypatch):
    served = []
    resolve = xmi_import._LocalXsdResolver.resolve

    def recording(self, system_url, public_id, context):
        served.append(system_url)
        return resolve(self, system_url, public_id, context)

    monkeypatch.setattr(xmi_import._LocalXsdResolver, "resolve", recording)
    assert xmi_import._get_xsd_schema(str(XSD_DIR)) is not None
    assert "http://www.w3.org/2001/xml.xsd" in served


def test_validation_is_active_after_an_offline_build(client, fresh_schema):
    """A file that breaks the XSD is refused, so validation was not silently switched off."""
    xml = (FIXTURES_DIR / "Basic_Model.xml").read_bytes()
    broken = xml.replace(b'xsi:type="BusinessRole"', b'xsi:type="NoSuchType"')
    assert broken != xml
    resp = client.post("/api/v2/models/import", files={"file": ("broken.xml", broken, "application/xml")})
    assert resp.status_code == 422, resp.text
    assert "XSD validation failed" in resp.json()["message"]
    assert xmi_import._xsd_schema is not None


def test_a_missing_xml_xsd_is_not_fetched_from_the_network(fresh_schema, tmp_path):
    xsd = tmp_path / "xsd"
    shutil.copytree(XSD_DIR, xsd)
    (xsd / "xml.xsd").unlink()
    assert xmi_import._get_xsd_schema(str(xsd)) is None
