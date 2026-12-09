from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from funes_hoard import api
from funes_hoard.collectors.fake import ClockFakeProbe
from talos_hoard.app import create_app


def test_recall_case_round_trip_through_ui_and_hosted_tool(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_pick_probe", lambda demo: ClockFakeProbe(1740000000, 1, lambda ts: ("Fixture", "fixture.exe", "Cardboard assembly", 1, 0, False)))
    monkeypatch.setattr(api, "windows_recent_dir", lambda: None)
    monkeypatch.setenv("HOARD_HUB_AUTOSTART", "0")
    port = 5220
    base_url = f"http://{IPv4Address(0x7F000001)}:{port}"
    created_app = create_app(tmp_path, port=port)
    case = {
        "name": "Cardboard workbench",
        "note": "Try the blue fixture",
        "query": "cardboard",
        "since": "2025-02-19T13:00:00+00:00",
        "until": "2025-02-19T14:00:00+00:00",
        "pins": [{"source": "funes", "citation": "[funes:span 1 13:15]", "ref": {"id": 1}}],
    }

    with TestClient(created_app, base_url=base_url) as client:
        assert client.put("/api/modules/activity", json={"enabled": True}).status_code == 200
        saved = client.post("/activity/api/recall/cases", json=case).json()
        assert saved["pins"][0]["ref"]["id"] == 1

    restarted_app = create_app(tmp_path, port=port)
    with TestClient(restarted_app, base_url=base_url) as client:
        headers = {"Authorization": f"Bearer {restarted_app.state.token}"}
        listed = client.post("/api/agent/call", headers=headers, json={"name": "recall_cases", "arguments": {}})
        assert listed.status_code == 200, listed.text
        assert listed.json()["items"] == [saved]
        updated = client.post("/api/agent/call", headers=headers, json={
            "name": "recall_case_save",
            "arguments": {**case, "id": saved["id"], "note": "Already checked"},
        })
        assert updated.status_code == 200
        assert client.get("/activity/api/recall/cases").json()["items"][0]["note"] == "Already checked"
        client.delete(f"/activity/api/recall/cases/{saved['id']}").raise_for_status()
        assert client.get("/activity/api/recall/cases").json() == {"items": []}
