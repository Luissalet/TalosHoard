"""A meeting written elsewhere becomes a session with dated agreements, and its versions keep one deadline per agreement."""
import json
from ipaddress import IPv4Address

import pytest
from fastapi.testclient import TestClient

from funes_hoard.audio_memory import meeting_commitments
from talos_hoard.app import create_app
from tests.test_meeting_commitments import Receivers

START = 1_923_472_800.0  # 2030-12-14
ACTA = """# Acta de la reunión del {stamp}

## Resumen
Calendario del taller de cartón.

## Acuerdos
- [00:05] [imagen f1] Se usará cartón reciclado.

## Tareas
- **Ana López**: enviar la muestra de cartón — fecha: {due} [00:10] [imagen f1]
- Revisar el presupuesto. Responsable: {owner}. Fecha: 17-01-2031. [00:20]
- Pedir pegamento; responsable sin asignar [00:30]

## Propuestas y rectificaciones
- [00:20] Se propuso el día 15 y quedó el 17.

## Dudas abiertas
- ¿Quién paga el envío?
"""


def _events():
    def event(seq, kind, at, source="meeting", until=None, **data):
        return {"session": "demo1", "seq": seq, "t0": START + at, "t1": START + (until or at), "type": kind, "source": source, "ref": None, "replaces": None, "data": data}

    return [
        event(1, "session", 0, state="live"),
        event(2, "transcript", 5, "remote", 8, utterance=1, label="Ana López", text="Usaremos cartón reciclado", final=True, frame="f1"),
        event(3, "transcript", 10, "remote", 14, utterance=2, label="Ana López", text="Yo envío la", final=False, frame="f1"),
        event(4, "transcript", 10, "remote", 14, utterance=2, label="Ana López", text="Yo envío la muestra de cartón", final=True, frame="f1"),
        event(5, "transcript", 11, "mic", 14, utterance=3, label="Yo", text="envío la muestra de cartón", final=True, frame="f1", echo_of=2),
        event(6, "transcript", 20, "mic", 24, utterance=4, label="Yo", text="El presupuesto lo reviso yo", final=True, frame=None),
        event(7, "mark", 10, "person", 15, note="fecha de la muestra", text="Ana López: Yo envío la muestra de cartón", frame_then="f1"),
        event(8, "session", 0, until=40, state="ended", missing=[{"from": "00:25", "to": "00:28", "why": "pausa"}]),
    ]


@pytest.fixture()
def talos(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIBE_AUDIO", "fake")
    monkeypatch.setenv("SCRIBE_TRANSCRIBER", "fake")
    monkeypatch.setenv("HOARD_HUB_AUTOSTART", "0")
    receivers = Receivers()
    monkeypatch.setattr(meeting_commitments.family, "call", receivers)
    app = create_app(tmp_path / "data", port=5220)
    with TestClient(app, base_url=f"http://{IPv4Address(0x7F000001)}:5220") as client:
        client.put("/api/modules/audio", json={"enabled": True}).raise_for_status()
        client.receivers, client.services = receivers, app.state.modules["audio"].app.state.services
        yield client


def _folder(tmp_path, due="15-01-2031", owner="Yo", name="Acta 2030-12-14.md"):
    from datetime import datetime

    folder = tmp_path / "Reunión 2030-12-14 10.30"
    (folder / "frames").mkdir(parents=True, exist_ok=True)
    (folder / "frames" / "f1.jpg").write_bytes(b"\xff\xd8\xff\xe0picture")
    (folder / "events.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in _events()) + "\n{cut", encoding="utf-8")
    stamp = datetime.fromtimestamp(START).strftime("%d-%m-%Y %H:%M")
    (folder / name).write_text(ACTA.format(stamp=stamp, due=due, owner=owner), encoding="utf-8")
    return folder


def _minutes(client, sid):
    return client.get(f"/audio/api/sessions/{sid}/minutes").json()["minutes"]


def test_a_corrected_second_version_moves_the_same_deadline(talos, tmp_path):
    folder = _folder(tmp_path)
    done = talos.post("/audio/api/import/meeting", json={"path": str(folder)})
    assert done.status_code == 201, done.text
    sid = done.json()["session_id"]
    session = talos.get(f"/audio/api/sessions/{sid}").json()
    assert [(s["speaker"], s["start_s"]) for s in session["segments"]] == [("Ana López", 5.0), ("Ana López", 10.0), ("yo", 20.0)]
    minutes = _minutes(talos, sid)
    sample, budget, glue = minutes["action_items"]
    assert (sample["owner"], sample["due_date"], sample["evidence"]["quote"], sample["evidence"]["start_s"]) == \
        ("Ana López", "2031-01-15", "Yo envío la muestra de cartón", 10.0)
    assert (budget["owner"], budget["due_date"], glue["owner"], glue["firm"]) == ("yo", "2031-01-17", "", False)
    assert minutes["stats"]["acta"]["rectifications"][0]["start_s"] == 20 and minutes["stats"]["acta"]["missing"] == ["00:25–00:28: pausa"]
    assert talos.get(f"/audio/api/sessions/{sid}/frames/f1").content.endswith(b"picture")

    assert talos.post(f"/audio/api/sessions/{sid}/minutes/commitments").json()["state"] == "sent"
    key = (f"hoard://talos/minutes/{sid}", sample["id"])
    assert talos.receivers.records["kafka"][key]["day"] == "2031-01-15"

    # The reviewed copy with another day and another owner: same session, same agreements, same records.
    _folder(tmp_path, due="22-01-2031", owner="Bruno Sanz")
    again = talos.post("/audio/api/import/meeting", json={"path": str(folder)}).json()
    assert again["session_id"] == sid and not again["created"] and again["revision"] == 2
    after = {item["id"]: item for item in _minutes(talos, sid)["action_items"]}
    assert after[sample["id"]]["due_date"] == "2031-01-22" and after[budget["id"]]["owner"] == "Bruno Sanz"
    for app in ("kafka", "people"):
        assert len(talos.receivers.records[app]) == 2
        assert talos.receivers.records[app][key]["day"] == "2031-01-22"
        assert talos.receivers.records[app][(key[0], budget["id"])]["person"] == "Bruno Sanz"
    changed = _minutes(talos, sid)["revisions"][0]["changes"]
    assert {(c["field"], c["from"], c["to"]) for c in changed if c["kind"] == "changed"} == {("due_date", "2031-01-15", "2031-01-22"), ("owner", "yo", "Bruno Sanz")}


def test_owner_day_back_and_forth_and_withdrawal_keep_one_record(talos, tmp_path):
    sid = talos.post("/audio/api/import/meeting", json={"path": str(_folder(tmp_path))}).json()["session_id"]
    sample = _minutes(talos, sid)["action_items"][0]
    talos.post(f"/audio/api/sessions/{sid}/minutes/commitments")
    key = (f"hoard://talos/minutes/{sid}", sample["id"])
    url = f"/audio/api/sessions/{sid}/minutes/actions/{sample['id']}"
    for day in ("2031-01-20", "2031-01-15"):  # back to the first day: a new request, not the old receipt
        assert talos.put(url, json={"due": day}).json()["sent"]["state"] == "sent"
        assert talos.receivers.records["kafka"][key]["day"] == talos.receivers.records["people"][key]["day"] == day
    talos.put(url, json={"owner": "Carla", "action": "Enviar dos muestras de cartón"})
    assert talos.receivers.records["people"][key]["person"] == "Carla" and len(talos.receivers.records["people"]) == 2

    # The model (or an old copy) writes the minutes again: what the person corrected stays.
    talos.post("/audio/api/import/meeting", json={"path": str(tmp_path / "Reunión 2030-12-14 10.30")})
    item = next(i for i in _minutes(talos, sid)["action_items"] if i["id"] == sample["id"])
    assert (item["owner"], item["action"], item["due_date"]) == ("Carla", "Enviar dos muestras de cartón", "2031-01-15")

    # Without an owner there is nothing to keep: both apps cancel it, once.
    talos.put(url, json={"owner": ""})
    assert [args["payload"]["state"] for _, args in talos.receivers.calls[-2:]] == ["cancelled", "cancelled"]
    assert talos.post(f"/audio/api/sessions/{sid}/minutes/commitments").json()["withdrawn"] == []


def test_segments_from_another_app_are_one_session_per_origin(talos):
    headers = {"Authorization": f"Bearer {talos.app.state.token}"}
    request = {"request_id": "seg-1", "origin": {"uri": "hoard://boltagon/recording/r1", "revision": "1"}, "scope": {"sphere": "work", "project": "Taller"},
               "payload": {"title": "Taller", "language": "es", "started_at": "2030-12-14T10:00:00+00:00",
                           "segments": [{"key": "a", "start_ms": 1000, "end_ms": 4000, "text": "Bruno mide las cajas", "speaker": "Bruno"}],
                           "markdown": "## Tareas\n- Medir las cajas (Bruno, 25-01-2031) [00:01]"}}
    first = talos.post("/api/agent/call", headers=headers, json={"name": "minutes_from_segments", "arguments": request}).json()
    assert first["status"] == "done", first
    assert talos.post("/api/agent/call", headers=headers, json={"name": "minutes_from_segments", "arguments": request}).json() == first
    second = talos.post("/api/agent/call", headers=headers, json={"name": "minutes_from_segments", "arguments": {**request, "request_id": "seg-2"}}).json()
    assert second["details"]["session_id"] == first["details"]["session_id"] and not second["details"]["created"]
    item = _minutes(talos, first["details"]["session_id"])["action_items"][0]
    assert (item["owner"], item["due_date"], item["evidence"]["quote"]) == ("Bruno", "2031-01-25", "Bruno mide las cajas")


def test_the_app_that_receives_can_ask_back_before_the_call_ends(talos, tmp_path, monkeypatch):
    """Filing the minutes makes Kafka ask Talos for that version while Talos still waits for Kafka."""
    sid = talos.post("/audio/api/import/meeting", json={"path": str(_folder(tmp_path))}).json()["session_id"]
    headers = {"Authorization": f"Bearer {talos.app.state.token}"}
    filed = []

    def kafka(app, tool, args, *, timeout):
        if tool == "kafka_dossier_prepare":
            return {"ok": True, "result": {"id": "d1", "reference": {"uri": "hoard://kafka/dossier/d1", "revision": "1"}}}
        rendered = args["payload"]["rendered"]
        back = talos.post("/api/agent/call", headers=headers, json={"name": "minutes_revision_get", "arguments": {
            "minutes_id": sid, "revision": int(rendered["file"]["revision"])}}).json()
        assert back["sha256"] == rendered["sha256"] and "Versión: " in back["text"]
        filed.append(args)
        return {"ok": True, "result": {"status": "done", "request_id": args["request_id"], "result": {"uri": f"hoard://kafka/document/v{len(filed)}", "revision": "x"}}}

    monkeypatch.setattr(meeting_commitments.family, "call", kafka)

    def archive():
        return talos.post("/api/agent/call", headers=headers, json={"name": "minutes_archive", "arguments": {"session_id": sid}}).json()

    assert archive()["document"].endswith("/v1") and archive()["existing"]
    sample = _minutes(talos, sid)["action_items"][0]
    monkeypatch.setattr(meeting_commitments, "send", lambda *a, **k: {"state": "empty"})
    talos.put(f"/audio/api/sessions/{sid}/minutes/actions/{sample['id']}", json={"due": "2031-02-01"})
    assert archive()["document"].endswith("/v2")
    assert filed[1]["payload"]["previous"]["uri"].endswith("/v1") and filed[1]["payload"]["citations"][0]["source"]["locator"] == f"action:{sample['id']}"
