"""«Enlaces de la familia» in Talos: the shared open/describe routes and script come from the same private package that
speaks as ``talos``, sit before the module routes, refuse a malformed URI before anyone is asked, and the minutes and
procedure views link the URIs they show (never for a private session). The hub is never reached."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from talos_hoard.app import create_app

ROOT = Path(__file__).resolve().parent.parent
URI = "hoard://kafka/document/41"
CLIENT = ROOT / "ui" / "funes_hoard" / "audio_ui" / "client" / "src"


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.delenv("TALOS_KNOWLEDGE_DIR", raising=False)
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")     # never the real hub
    app = create_app(tmp_path, port=5220)
    with TestClient(app, base_url="http://127.0.0.1:5220") as client:
        yield client


def test_the_routes_come_before_the_module_routes_and_speak_as_talos(runtime):
    paths = [getattr(route, "path", "") for route in runtime.app.router.routes]
    modules = paths.index("/{key}/{path:path}")
    for path in ("/api/family/open", "/api/family/open/describe", "/api/family/uri-links.js"):
        assert paths.index(path) < modules, path
    fam_open = sys.modules["talos_hoard._knowledge_link.fam_open"]
    script = runtime.get("/api/family/uri-links.js")
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert script.text == sys.modules["talos_hoard._knowledge_link.uri_links_element"].URI_LINKS_JS
    assert sys.modules["talos_hoard._knowledge_link.family"].status()["app"] == "talos"
    assert fam_open.OPEN_PATH == "/api/family/open"


def test_resolve_describe_and_open_relay_the_shared_answers(runtime, monkeypatch):
    fam_open = sys.modules["talos_hoard._knowledge_link.fam_open"]
    calls = []
    monkeypatch.setattr(fam_open, "open_target", lambda uri, locator=None, **kw: calls.append(("resolve", uri, locator))
                        or {"ok": True, "url": "http://127.0.0.1:5200/#/documentos/41", "exact": True})
    monkeypatch.setattr(fam_open, "describe", lambda uri, **kw: calls.append(("describe", uri))
                        or {"ok": True, "uri": uri, "title": "Contrato inventado", "known": True})
    monkeypatch.setattr(fam_open, "open_in_app", lambda uri, locator=None, **kw: calls.append(("open", uri, kw.get("start")))
                        or {"ok": False, "status": 409, "code": "not_running"})
    assert runtime.get("/api/family/open", params={"uri": URI, "locator": "page:2"}).json()["exact"] is True
    assert runtime.get("/api/family/open/describe", params={"uri": URI}).json()["title"] == "Contrato inventado"
    assert runtime.post("/api/family/open", json={"uri": URI}, headers={"X-Hoard-Request": "1"}).status_code == 409
    assert calls == [("resolve", URI, "page:2"), ("describe", URI), ("open", URI, False)]
    bad = runtime.get("/api/family/open", params={"uri": "not a uri"})
    assert bad.status_code == 400 and bad.json() == {"ok": False, "reason": "bad_uri"}


def test_the_views_link_the_minutes_and_the_procedures():
    minutes = (CLIENT / "components" / "Minutes.jsx").read_text(encoding="utf-8")
    assert "<FamilyLinks version=" in minutes and "off={linksOff}" in minutes
    page = (CLIENT / "pages" / "Sesion.jsx").read_text(encoding="utf-8")
    assert "linksOff={isPrivateSession(session)}" in page and 'off={isPrivateSession(session)}' in page
    links = (CLIENT / "components" / "FamilyLinks.jsx").read_text(encoding="utf-8")
    assert '"/api/family/uri-links.js"' in links and "links.enhance(ref.current" in links and "if (off) return undefined;" in links
    analysis = (ROOT / "talos_hoard" / "web" / "analysis.js").read_text(encoding="utf-8")
    assert "import('/api/family/uri-links.js')" in analysis and "links.enhance($('#procedure'))" in analysis
    bundle = next((ROOT / "funes_hoard" / "audio_memory" / "static" / "assets").glob("index-*.js")).read_text(encoding="utf-8")
    assert "/api/family/uri-links.js" in bundle and "data-family-links" in bundle and "private-label" in bundle