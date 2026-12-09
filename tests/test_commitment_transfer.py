from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from funes_hoard.audio_memory.commitment_transfer import family
from funes_hoard.audio_memory.merge import Labelled
from talos_hoard.app import create_app


def test_transfer_only_firm_commitments_and_repeat_source_refs(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIBE_AUDIO", "fake")
    monkeypatch.setenv("SCRIBE_TRANSCRIBER", "fake")
    monkeypatch.setenv("HOARD_HUB_AUTOSTART", "0")
    calls = []

    def receiver(app, tool, args, *, timeout):
        assert (app, tool) == ("people", "commitments_import_talos")
        calls.append(args)
        repeat = len(calls) > 1
        return {"ok": True, "result": {
            "status": "imported", "imported": 0 if repeat else 1, "duplicates": int(repeat),
            "queued": 0, "rejected": [], "commitments": [] if repeat else ["fixture-commitment"],
        }}

    monkeypatch.setattr(family, "call", receiver)
    port = 5220
    base = f"http://{IPv4Address(0x7F000001)}:{port}"
    app = create_app(tmp_path, port=port)
    headers = {"Authorization": f"Bearer {app.state.token}"}
    with TestClient(app, base_url=base) as client:
        client.put("/api/modules/audio", json={"enabled": True}).raise_for_status()
        store = app.state.modules["audio"].app.state.services.sessions
        session = store.create("Cardboard workbench", "meeting", True, False, "es")
        sid = session["id"]
        store.add_segments(sid, [Labelled(0, 7, "yo", "Me comprometo a preparar el prototipo."),
                                 Labelled(8, 14, "yo", "Podríamos preparar otro prototipo.")], live=False)

        sent = client.post(f"/audio/api/sessions/{sid}/requirements/transfer", json={})
        assert sent.is_success
        assert sent.json()["links"] == ["hoard://people/commitment/fixture-commitment"]
        assert len(calls[0]["commitments"]) == 1
        assert calls[0]["commitments"][0]["kind"] == "commitment"

        via_mcp = client.post("/api/agent/call", headers=headers, json={
            "name": "scribe_commitments_send", "arguments": {"session_id": sid},
        })
        assert via_mcp.is_success, via_mcp.text
        assert via_mcp.json()["duplicates"] == 1
        assert calls[0] == calls[1]
