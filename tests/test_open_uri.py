"""x-family.open: the Hub's own resolver turns each URI Talos publishes to the central memory into a page that shows it."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from talos_hoard.app import create_app

ROOT = Path(__file__).resolve().parent.parent
HUB = Path(os.environ.get("HOARD_HUB_DIR") or ROOT.parent / "Hoard Hub")

# (uri, path expected under the app's address)
CASES = [
    ("hoard://talos/digest/meeting-m-final", "/audio/#/sesiones/m-final"),
    ("hoard://talos/digest/session-demo-1", "/static/knowledge.html?entry=project_session:demo-1"),
    ("hoard://talos/procedure/procedure-label-batch", "/static/knowledge.html?entry=procedure:label-batch"),
    ("hoard://talos/minutes/m-final", "/audio/#/sesiones/m-final"),
    ("hoard://funes/minutes/m-final", "/audio/#/sesiones/m-final"),
]
NOT_LINKED = ["hoard://talos/audio-session/m-final", "hoard://talos/work-session/demo-1"]

RESOLVER = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
from hoard_link.hub.open_uri import declared_patterns, resolve
data = json.loads(sys.stdin.read())
family = data["manifest"].get("x-family") or {}
patterns, errors = declared_patterns(family)
apps = [{"id": data["manifest"]["id"], "name": data["manifest"]["name"], "url": "http://app.test", "state": "running",
         "launchable": True, "family": family}]
print(json.dumps({"patterns": len(patterns), "errors": errors,
                  "results": [resolve(c[0], c[1], apps) for c in data["cases"]]}))
'''


def _manifest() -> dict:
    return json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))


def _hub_resolve(tmp_path: Path, cases: list) -> dict:
    python = next((HUB / rel for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe",
                                         "venv/bin/python") if (HUB / rel).is_file()), None)
    if python is None or not (HUB / "hoard_link" / "hub" / "open_uri.py").is_file():
        pytest.skip("the Hub repository (with its venv) is not next to this one; set HOARD_HUB_DIR")
    script = tmp_path / "resolve_with_hub.py"
    script.write_text(RESOLVER, encoding="utf-8")
    out = subprocess.run([str(python), str(script), str(HUB)], input=json.dumps({"manifest": _manifest(), "cases": cases}),
                         capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_open_patterns_are_valid_for_the_hub(tmp_path):
    answer = _hub_resolve(tmp_path, [])
    assert answer["errors"] == [] and answer["patterns"] == len(_manifest()["x-family"]["open"]) == 6


def test_each_uri_opens_the_page_that_shows_it(tmp_path):
    answer = _hub_resolve(tmp_path, [[u, None] for u, _ in CASES] + [[u, None] for u in NOT_LINKED])
    results = answer["results"]
    for (uri, path), res in zip(CASES, results):
        assert res["ok"] and res["exact"], (uri, res)
        assert res["url"] == "http://app.test" + path, (uri, res["url"])
    for uri, res in zip(NOT_LINKED, results[len(CASES):]):
        assert res["exact"] is False and res["url"] == "http://app.test/", uri


def test_the_pages_exist_and_read_the_parameters(tmp_path):
    with TestClient(create_app(tmp_path, port=5220), base_url="http://127.0.0.1:5220") as c:
        audio = c.get("/audio/")
        assert audio.status_code == 200 and "<html" in audio.text.lower()
        assert c.get("/static/knowledge.html").status_code == 200
        script = c.get("/static/knowledge.js").text
        assert "new URLSearchParams(location.search).get('entry')" in script and "li.dataset.entry = `${entry.kind}:${entry.id}`" in script
    app = (ROOT / "ui" / "funes_hoard" / "audio_ui" / "client" / "src" / "App.jsx").read_text(encoding="utf-8")
    assert 'path: "sesiones"' in app and 'page.path === "sesiones" && route.id ? Sesion' in app

def test_a_commitment_address_opens_its_item_in_the_minutes(tmp_path):
    cases = [["hoard://talos/minutes/m-final#action:abc123", None], ["hoard://talos/minutes/m-final", "action:abc123"]]
    for res in _hub_resolve(tmp_path, cases)["results"]:
        assert res["ok"] and res["exact"] and res["locator_used"], res
        assert res["url"] == "http://app.test/audio/#/sesiones/m-final?accion=abc123", res["url"]