"""Each firm commitment of the minutes reaches Kafka and People once, with one identity, and a date corrected anywhere follows."""
import json
from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from funes_hoard.audio_memory import meeting_commitments
from talos_hoard.app import create_app


class Receivers:
    """Kafka and People as the family sees them: one record per (origin address, key); a known request id is replayed."""

    def __init__(self):
        self.records = {"kafka": {}, "people": {}}
        self.receipts = {}
        self.calls = []

    def __call__(self, app, tool, args, *, timeout):
        assert tool == "agenda_put_milestone"
        self.calls.append((app, args))
        if (app, args["request_id"]) in self.receipts:
            return {"ok": True, "result": self.receipts[(app, args["request_id"])]}
        key = (args["origin"]["uri"], args["payload"]["key"])
        store = self.records[app]
        record = store.setdefault(key, {"id": f"{app}-{len(store) + 1}"})
        record.update(day=args["payload"]["start"][:10], person=args["payload"]["person"], locator=args["origin"]["locator"])
        receipt = {"status": "done", "request_id": args["request_id"], "result": {"uri": f"hoard://{app}/item/{record['id']}", "revision": "1"}}
        self.receipts[(app, args["request_id"])] = receipt
        return {"ok": True, "result": receipt}


def test_commitments_keep_one_identity_across_sends_and_corrections(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIBE_AUDIO", "fake")
    monkeypatch.setenv("SCRIBE_TRANSCRIBER", "fake")
    monkeypatch.setenv("HOARD_HUB_AUTOSTART", "0")
    receivers = Receivers()
    monkeypatch.setattr(meeting_commitments.family, "call", receivers)
    port = 5220
    app = create_app(tmp_path, port=port)
    headers = {"Authorization": f"Bearer {app.state.token}"}
    with TestClient(app, base_url=f"http://{IPv4Address(0x7F000001)}:{port}") as client:
        client.put("/api/modules/audio", json={"enabled": True}).raise_for_status()
        audio = app.state.modules["audio"].app.state.services
        session = audio.sessions.create("Workbench test", "meeting", True, False, "es")
        sid = session["id"]
        audio.sessions.update(sid, status="done")
        actions = [
            {"owner": "yo", "action": "Send the cardboard sample", "counterpart": "Ana", "due_date": "2031-01-15", "due_text": "",
             "evidence": {"start_s": 3, "quote": "I send the sample"}},
            {"owner": "Ana", "action": "Review the foam quote", "counterpart": "", "due_date": "2031-01-20", "due_text": "",
             "evidence": {"start_s": 9, "quote": "Ana reviews the quote"}},
            {"owner": "yo", "action": "Think about glue", "counterpart": "", "due_date": None, "due_text": "",
             "evidence": {"start_s": 12, "quote": "glue"}},
        ]
        audio.db.conn.execute("INSERT INTO minutes(session_id, action_items, created_at) VALUES (?,?,?)",
                              (sid, json.dumps(actions), session["started_at"]))

        sent = client.post(f"/audio/api/sessions/{sid}/minutes/commitments").json()
        assert sent["state"] == "sent" and len(sent["commitments"]) == 2 and sent["skipped"][0]["reason"] == "no date"
        first = sent["commitments"][0]
        assert first["address"] == f"hoard://talos/minutes/{sid}#action:{first['id']}"
        for app_id in ("kafka", "people"):
            assert sorted(r["day"] for r in receivers.records[app_id].values()) == ["2031-01-15", "2031-01-20"]
            assert {r["person"] for r in receivers.records[app_id].values()} == {"Ana"}
        # Both apps hold the same commitment under the same key.
        assert set(receivers.records["kafka"]) == set(receivers.records["people"])

        # A lost answer: the same send again reuses the same requests and creates nothing.
        again = client.post("/api/agent/call", headers=headers, json={"name": "minutes_commitments_send", "arguments": {"session_id": sid}})
        assert again.is_success, again.text
        assert [args["request_id"] for _, args in receivers.calls[4:]] == [args["request_id"] for _, args in receivers.calls[:4]]
        assert all(len(records) == 2 for records in receivers.records.values())

        # Correcting the date in the minutes moves the same deadline and appointment.
        moved = client.put(f"/audio/api/sessions/{sid}/minutes/actions/{first['id']}", json={"due": "2031-01-17"}).json()
        assert moved["changed"] and moved["sent"]["state"] == "sent"
        key = (f"hoard://talos/minutes/{sid}", first["id"])
        assert receivers.records["kafka"][key]["day"] == receivers.records["people"][key]["day"] == "2031-01-17"
        assert all(len(records) == 2 for records in receivers.records.values())

        # Corrected in People: the minutes take the date and Kafka gets it; People is not called back.
        before = len(receivers.calls)
        change = {"v": 1, "request_id": "people-change-1", "flow_id": "x", "origin": {"uri": "hoard://people/reminder/r1", "revision": "2"},
                  "scope": {"sphere": "personal"}, "project": {"uri": key[0], "revision": "1"},
                  "payload": {"key": first["id"], "start": "2031-01-19T09:00:00", "state": "planned",
                              "original": {"uri": key[0], "locator": f"action:{first['id']}", "revision": "x"}}}
        applied = client.post("/api/agent/call", headers=headers, json={"name": "agenda_apply_change", "arguments": change}).json()
        assert applied["status"] == "done" and applied["details"]["due"] == "2031-01-19", applied
        assert [a for a, _ in receivers.calls[before:]] == ["kafka"]
        assert receivers.records["kafka"][key]["day"] == "2031-01-19"
        view = client.get(f"/audio/api/sessions/{sid}/minutes").json()["minutes"]["action_items"]
        assert view[0]["id"] == first["id"] and view[0]["due_date"] == "2031-01-19" and set(view[0]["delivered"]) == {"kafka", "people"}
        # The same correction again is answered from its receipt.
        replay = client.post("/api/agent/call", headers=headers, json={"name": "agenda_apply_change", "arguments": change}).json()
        assert replay == applied and len(receivers.calls) == before + 1
