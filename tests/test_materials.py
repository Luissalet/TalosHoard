"""What the family can find, preview and take from Talos, and the transcripts people correct or bring from elsewhere."""
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from funes_hoard.audio_memory.merge import Labelled
from funes_hoard.audio_memory.transcript_text import read_transcript
from funes_hoard.hoard_link import fam_materials as fm
from talos_hoard.app import create_app
from test_modules import quiet_engines  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))
LINES = [(0.5, 4.0, "yo", "Hay que cerrar el plano de la sala."), (4.2, 8.0, "otros", "Yo lo dibujo hoy y Marta lo revisa el lunes."), (8.4, 10.0, "yo", "Perfecto.")]


@pytest.fixture
def talos(tmp_path, quiet_engines):  # noqa: F811
    app = create_app(tmp_path, port=5220)
    with TestClient(app, base_url="http://127.0.0.1:5220") as c:
        for key in ("audio", "clipboard"):
            assert c.put(f"/api/modules/{key}", json={"enabled": True}).status_code == 200
        c.svc = app.state.modules["audio"].app.state.services
        c.svc.minutes.after_transcription = c.svc.chapters.after_transcription = lambda session_id: None
        c.tool = lambda _tool, **args: c.post("/api/agent/call", json={"name": _tool, "arguments": args}, headers={"Authorization": "Bearer " + app.state.token}).json()
        yield c


def meeting(c, title="Plano de la sala"):
    session = c.svc.sessions.create(title, "meeting", True, True, "es", status="done")
    sid = session["id"]
    from funes_hoard.audio_memory.audio.fake import synth_speechlike
    from funes_hoard.audio_memory.audio.wav import write_wav
    sound = c.svc.sessions.session_dir(sid) / "audio.wav"
    write_wav(sound, synth_speechlike(10))
    c.svc.sessions.update(sid, audio_path=str(sound), duration_s=10.0, ended_at=session["started_at"] + 10)
    c.svc.sessions.replace_segments(sid, [Labelled(a, b, s, t, 1.0) for a, b, s, t in LINES])
    c.svc.minutes.store.save({"session_id": sid, "summary": "Se cierra el plano.", "decisions": ["El plano se cierra hoy."], "open_questions": [], "participants": ["Marta"],
                              "model": "m", "created_at": time.time(), "action_items": [
                                  {"owner": "Marta", "action": "Revisar el plano", "counterpart": "", "due_date": "2027-01-11", "due_text": "",
                                   "evidence": {"start_s": 4.2, "end_s": 8.0, "speaker": "otros", "quote": "Marta lo revisa el lunes"}}]})
    return sid


def test_the_declaration_matches_the_live_catalogue(talos):
    declared = fm.read_declaration(MANIFEST)
    assert not declared["errors"] and not declared["warnings"]
    assert not fm.check_tools(declared, talos.get("/api/agent/tools").json()["tools"])


def test_a_meeting_is_found_seen_and_taken_even_with_audio_off(talos):
    sid = meeting(talos)
    talos.put("/api/modules/audio", json={"enabled": False})
    things = talos.get("/api/family/things", params={"q": "marta revisa"}).json()["things"]
    assert {t["kind"] for t in things} == {"recording", "minutes"}  # found by what was said, not by the title
    uri = f"hoard://talos/recording/{sid}"
    blocks = talos.get("/api/family/things/preview", params={"uri": uri}).json()["blocks"]
    sound = blocks[0]
    assert sound["as"] == "audio" and len(sound["peaks"]) > 50 and sound["lines"][1] == {"at": 4.2, "to": 8.0, "who": "Otros", "text": LINES[1][3]}
    assert "Revisar el plano (Marta, 11/01/2027)" in blocks[1]["text"]
    assert talos.get(sound["src"], headers={"Range": "bytes=0-99"}).status_code == 206
    formats = {f: talos.get("/api/family/material", params={"uri": uri, "type": f}).json() for f in ("audio/wav", "text/srt", "text/markdown", "table/csv")}
    assert Path(formats["audio/wav"]["path"]).is_file() and "00:00:04,200 --> 00:00:08,000" in formats["text/srt"]["text"]
    acta = {f: talos.get("/api/family/material", params={"uri": f"hoard://talos/minutes/{sid}", "type": f}).json() for f in ("deadline/ics", "task/json", "document/html")}
    assert "DTSTART;VALUE=DATE:20270111" in acta["deadline/ics"]["text"]
    assert acta["task/json"]["json"]["items"][0]["owner"] == "Marta" and "<h2>Acuerdos</h2>" in acta["document/html"]["text"]


def test_a_correction_changes_the_revision_and_the_search(talos):
    sid = meeting(talos)
    uri = {"uri": f"hoard://talos/recording/{sid}"}
    before = talos.get("/api/family/things", params=uri).json()["things"][0]["revision"]
    assert talos.get("/api/family/things", params=uri).json()["things"][0]["revision"] == before
    lines = talos.tool("scribe_transcript", session_id=sid)["segments"]
    done = talos.tool("scribe_correct", session_id=sid, changes=[{"id": lines[2]["id"], "text": "Perfecto, avisad a recepción."}, {"id": lines[0]["id"], "text": ""}])
    assert done["changed"] == 2 and done["before"][0]["text"] == "Perfecto."
    assert talos.tool("scribe_search", q="recepción")["total"] == 1 and talos.tool("scribe_search", q="cerrar")["total"] == 0
    assert talos.get("/api/family/things", params=uri).json()["things"][0]["revision"] != before
    assert talos.tool("scribe_speaker", session_id=sid, speaker="otros", name="Íñigo")["changed"] == 1
    assert talos.svc.minutes.store.get(sid)["action_items"][0]["evidence"]["speaker"] == "Íñigo"
    put = talos.post(f"/audio/api/sessions/{sid}/segments/restore", json=done["before"][1]).json()
    assert [s["text"] for s in put["segments"]][0] == LINES[0][3] and put["line"]["id"] == lines[0]["id"]


def test_private_sessions_stay_out_of_the_list(talos):
    sid = meeting(talos)
    talos.svc.sessions.change_tags(sid, ["privado"])
    assert talos.get("/api/family/things").json()["things"] == []


def test_kept_copies_and_gathered_ones(talos):
    ids = [talos.tool("clip_set", text=t) for t in ("Calle del Molino 14", "La puerta mide 90 cm")]
    ids = [c.get("id") or c["clip"]["id"] for c in ids]
    talos.tool("clip_pin", id=ids[0], pinned=True, label="Dirección")
    saved = talos.tool("clip_selection_save", name="Obra", ids=ids, separator="\n", include_origins=False)["selection"]["id"]
    assert {(t["kind"], t["title"]) for t in talos.get("/api/family/things").json()["things"]} == {("clip", "Dirección"), ("selection", "Obra")}
    assert talos.get("/api/family/material", params={"uri": f"hoard://talos/selection/{saved}"}).json()["text"] == "Calle del Molino 14\nLa puerta mide 90 cm"


@pytest.mark.parametrize("text, expected", [
    ("1\n00:00:01,000 --> 00:00:04,000\nElena: Buenas.\n\n2\n00:00:04,500 --> 00:00:09,000\nTomás: Hola, ¿qué tal?\n", [(1.0, "Elena", "Buenas."), (4.5, "Tomás", "Hola, ¿qué tal?")]),
    ("[00:05] Elena: Empezamos.\n[01:10] Tomás: Voy yo.", [(5.0, "Elena", "Empezamos."), (70.0, "Tomás", "Voy yo.")]),
    ("**Elena** (00:03): Empezamos.\nsin prisa\n\nTomás (1:02:00): Fin.", [(3.0, "Elena", "Empezamos."), (4.0, "Elena", "sin prisa"), (3720.0, "Tomás", "Fin.")]),
    ("Solo una nota suelta.", [(0.0, "S1", "Solo una nota suelta.")]),
])
def test_transcripts_written_elsewhere(text, expected):
    assert [(line.start_s, line.speaker, line.text) for line in read_transcript(text)] == expected


def test_an_imported_transcript_is_a_session_without_sound(talos):
    out = talos.tool("scribe_import_transcript", text="Elena: Yo pido los presupuestos el lunes.\nTomás: Vale.", title="Vecinos", started_at="2026-12-10T18:00")
    row = talos.get("/api/family/things", params={"uri": f"hoard://talos/recording/{out['session']['id']}"}).json()["things"][0]
    assert row["type"] == "text" and "audio/wav" not in row["formats"] and row["summary"].endswith("Elena, Tomás")
