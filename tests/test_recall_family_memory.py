from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from funes_hoard import api, family_memory
from funes_hoard.collectors.fake import FakeProbe
from funes_hoard.core.spans import Sample
from talos_hoard.app import create_app


def test_recall_family_search_sends_the_selected_scope_and_query(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_pick_probe", lambda demo: FakeProbe([Sample(1700000000, "Fixture", "fixture.exe", "Synthetic", 1, 0, False)]))
    monkeypatch.setattr(api, "windows_recent_dir", lambda: None)
    monkeypatch.setenv("HOARD_HUB_AUTOSTART", "0")

    answers = iter([{"ok": True, "result": {"hits": [{
        "uri": "hoard://fixture/document/cardboard", "title": "Cardboard guide", "kind": "document",
    }]}}, {"ok": False}])
    calls = []

    def memory(query, **options):
        calls.append((query, options["scope"]))
        return next(answers)

    monkeypatch.setattr(family_memory.fam_know, "recall", memory)
    port = 5220
    base = f"http://{IPv4Address(0x7F000001)}:{port}"
    app = create_app(tmp_path, port=port)
    headers = {"Authorization": f"Bearer {app.state.token}"}
    args = {"query": "cardboard", "sphere": "work", "project": "Fixture project"}

    with TestClient(app, base_url=base) as client:
        client.put("/api/modules/activity", json={"enabled": True}).raise_for_status()
        ui = client.post("/activity/api/recall/family", json=args).json()
        assert ui["state"] == "ready" and ui["items"][0]["uri"] == "hoard://fixture/document/cardboard"
        mcp = client.post("/api/agent/call", headers=headers, json={"name": "recall_family_search", "arguments": args}).json()
        assert mcp == {"state": "unavailable", "items": []}
        assert calls == [("cardboard", {"sphere": "work", "project": "Fixture project"})] * 2
