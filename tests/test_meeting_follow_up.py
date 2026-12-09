import json
from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from talos_hoard.app import create_app


def test_follow_up_filters_and_resolves_final_minutes(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIBE_AUDIO", "fake")
    monkeypatch.setenv("SCRIBE_TRANSCRIBER", "fake")
    monkeypatch.setenv("HOARD_HUB_AUTOSTART", "0")
    port = 5220
    base = f"http://{IPv4Address(0x7F000001)}:{port}"
    app = create_app(tmp_path, port=port)
    headers = {"Authorization": f"Bearer {app.state.token}"}
    path = "/audio/api/sessions/follow-ups"

    with TestClient(app, base_url=base) as client:
        client.put("/api/modules/audio", json={"enabled": True}).raise_for_status()
        audio = app.state.modules["audio"].app.state.services
        for project in ("Cardboard", "Foam"):
            session = audio.sessions.create("Workbench test", "meeting", True, False, "en")
            audio.sessions.update(session["id"], status="done", project=project)
            action = {"action": "Build prototype", "due_date": "2026-09-10", "evidence": {"start_s": 9}}
            audio.db.conn.execute(
                "INSERT INTO minutes(session_id, action_items, open_questions, created_at) VALUES (?,?,?,?)",
                (session["id"], json.dumps([action]), '["Which glue?"]', session["started_at"]),
            )

        page = client.get(path + "/items", params={"project": "Cardboard"}).json()
        assert page["projects"] == ["Cardboard", "Foam"]
        assert [item["kind"] for item in page["items"]] == ["action", "question"]
        item = page["items"][0]
        assert item["start_s"] == 9
        args = {"session_id": item["session_id"], "item_id": item["id"], "resolved": True}
        marked = client.post("/api/agent/call", headers=headers, json={"name": "scribe_follow_up_set", "arguments": args})
        assert marked.is_success, marked.text
        resolved = client.get(path + "/items", params={"state": "resolved"}).json()["items"]
        assert [entry["id"] for entry in resolved] == [item["id"]]
        reopened = client.put(path + f"/{item['session_id']}/{item['id']}", json={"resolved": False})
        assert reopened.json()["resolved"] is False
        assert client.get(path + "/items", params={"state": "resolved"}).json()["items"] == []
