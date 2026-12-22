"""«otros» are several people: each line gets its voice, a guess is only asked and a name said once is remembered."""
import json
import math
import struct
import wave

import httpx
import pytest

from funes_hoard.audio_memory.merge import Labelled
from funes_hoard.audio_memory.meeting_import import parse_events, parse_minutes
from funes_hoard.audio_memory.voices import VoicesService
from test_materials import talos  # noqa: F401 - fixture
from test_modules import quiet_engines  # noqa: F401 - fixture

SAID = [("yo", 0.0, 4.0, "Hay que cerrar el plano de la sala."), ("otros", 4.2, 12.0, "Yo lo dibujo hoy. Y yo aviso a recepción el lunes."),
        ("otros", 13.0, 15.0, "Muy bien."), ("yo", 15.5, 16.5, "Perfecto.")]


class Boltagon:
    """v1 speaks until 8 s and from 13 on, v2 between them; it thinks that v2 may be Marta."""

    def __init__(self):
        self.asked, self.names, self.down, self.denied = [], {}, False, False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("nobody there", request=request)
        path = request.url.path.removeprefix("/api/speech/speakers")
        body = json.loads(request.content) if request.headers.get("content-type", "").startswith("application/json") else {}
        self.asked.append((request.method, path, body))
        if path == "/status":
            return httpx.Response(200, json={"state": "ready"})
        if path == "/file":
            assert request.content[:4] == b"RIFF" and request.url.params["source"].startswith("talos/")
            return httpx.Response(200, json={"id": "spk-1", "state": "reviewing", "progress": 0.1})
        if path.endswith("/lines"):
            return httpx.Response(200, json={"lines": [{"id": line["id"], "parts": self.cut(line)} for line in body["lines"]]})
        if "/voices/" in path:
            self.names[path.rsplit("/", 1)[1]] = body.get("name")
        guess = {"name": "Marta Ruiz", "uri": "hoard://people/person/7", "confidence": 0.72, "state": "maybe"}
        rows = [{"id": "v1", "seconds": 6.0, "first_s": 4.2, "own": False, "name": None, "uri": None, "confidence": None, "state": "unknown"},
                {"id": "v2", "seconds": 4.0, "first_s": 8.0, "own": False, **guess}]
        return httpx.Response(200, json={"id": "spk-1", "state": "done", "progress": 1.0, "voices": rows})

    @staticmethod
    def cut(line):
        if line["start_s"] < 8 < line["end_s"]:
            first, second = line["text"].split(". ", 1)
            return [{"voice": "v1", "start_s": line["start_s"], "end_s": 8.0, "text": first + "."}, {"voice": "v2", "start_s": 8.0, "end_s": line["end_s"], "text": second}]
        return [{"voice": "v1", "start_s": line["start_s"], "end_s": line["end_s"], "text": line["text"]}]


@pytest.fixture()
def recording(talos):  # noqa: F811
    svc = talos.svc
    session = svc.sessions.create("Obra", "meeting", True, True, "es")
    sid = session["id"]
    folder = svc.sessions.session_dir(sid)
    folder.mkdir(parents=True, exist_ok=True)
    with wave.open(str(folder / "system.wav"), "wb") as sound:
        sound.setparams((1, 2, 16000, 0, "NONE", ""))
        sound.writeframes(b"".join(struct.pack("<h", int(4000 * math.sin(i / 9))) for i in range(16000 * 17)))
    svc.sessions.replace_segments(sid, [Labelled(a, b, who, text) for who, a, b, text in SAID])
    svc.sessions.update(sid, status="done", duration_s=17)
    engine = Boltagon()
    svc.voices.close()
    svc.voices = VoicesService(svc.sessions, svc.settings, url=lambda: "http://127.0.0.1:5253", client=httpx.Client(transport=httpx.MockTransport(engine)))
    talos.sid, talos.engine = sid, engine
    return talos


def lines(client):
    return [(s["speaker"], s["text"]) for s in client.svc.sessions.segments(client.sid)]


def test_the_others_become_voices_and_a_guess_is_only_asked(recording):
    view = recording.tool("scribe_voices", session_id=recording.sid)
    assert view["state"] == "done" and lines(recording) == [
        ("yo", SAID[0][3]), ("Voz 1", "Yo lo dibujo hoy."), ("Voz 2", "Y yo aviso a recepción el lunes."), ("Voz 1", "Muy bien."), ("yo", "Perfecto.")]
    assert view["voices"][1] == {"label": "Voz 2", "voice": "v2", "seconds": 4.0, "maybe": {"name": "Marta Ruiz", "uri": "hoard://people/person/7", "confidence": 0.72}}
    assert recording.tool("scribe_search", q="recepción")["sessions"][0]["hits"][0]["speaker"] == "Voz 2"
    named = recording.post(f"/audio/api/sessions/{recording.sid}/speakers", json={"speaker": "Voz 2", "name": "Marta Ruiz"}).json()
    assert named["changed"] == 1 and "maybe" not in named["voices"]["voices"][1]
    recording.svc.voices._pool.submit(lambda: None).result(5)
    assert recording.engine.asked[-1] == ("POST", "/spk-1/voices/v2", {"name": "Marta Ruiz", "remember": True, "uri": "hoard://people/person/7"})
    back = recording.post(f"/audio/api/sessions/{recording.sid}/voices/undo").json()
    assert [(s["speaker"], s["text"]) for s in back["segments"]] == [(who, text) for who, _, _, text in SAID] and back["voices"]["state"] == "none"


def test_undoing_the_voices_keeps_what_was_corrected_by_hand_since(recording):
    sid, sessions = recording.sid, recording.svc.sessions
    recording.tool("scribe_voices", session_id=sid)
    ids = [s["id"] for s in sessions.segments(sid)]
    recording.svc.voices.name(sid, "Voz 2", "Marta Ruiz", remember=False)
    recording.tool("scribe_correct", session_id=sid, changes=[{"id": ids[0], "text": "Hay que cerrar el plano del salón."}, {"id": ids[2], "text": "Y yo aviso a conserjería el martes."},
                                                              {"id": ids[3], "speaker": "Íñigo"}, {"id": ids[4], "text": ""}])
    recording.svc.voices.undo(sid)
    assert lines(recording) == [("yo", "Hay que cerrar el plano del salón."), ("otros", "Yo lo dibujo hoy. Y yo aviso a conserjería el martes."), ("Íñigo", "Muy bien.")]
    assert recording.tool("scribe_search", q="conserjería")["sessions"] and not recording.tool("scribe_search", q="recepción")["sessions"]


def test_a_line_corrected_while_the_voices_are_told_apart_stays_as_the_person_left_it(recording):
    sid, sessions = recording.sid, recording.svc.sessions
    ids = [s["id"] for s in sessions.segments(sid)]
    ask = recording.svc.voices._ask

    def meanwhile(method, path, **options):
        answer = ask(method, path, **options)
        if path.endswith("/lines"):
            sessions.correct_segments(sid, [{"id": ids[1], "text": "Yo lo dibujo mañana."}, {"id": ids[2], "text": ""}])
        return answer

    recording.svc.voices._ask = meanwhile
    recording.svc.voices.separate(sid)
    assert lines(recording) == [("yo", SAID[0][3]), ("Voz 2", "Yo lo dibujo mañana."), ("yo", "Perfecto.")]


def test_a_wrong_guess_goes_away_and_a_line_with_a_name_names_its_voice(recording):
    sid = recording.sid
    first = recording.svc.sessions.segments(sid)[2]["id"]
    recording.tool("scribe_correct", session_id=sid, changes=[{"id": first, "speaker": "Íñigo"}])
    recording.tool("scribe_voices", session_id=sid)
    assert [who for who, _ in lines(recording)] == ["yo", "Íñigo", "Voz 1", "Íñigo", "yo"] and recording.engine.names == {"v1": "Íñigo"}
    view = recording.tool("scribe_voices", session_id=sid, not_person="Voz 1")
    assert all("maybe" not in voice for voice in view["voices"])


def test_without_boltagon_the_transcript_stays_and_it_says_why(recording):
    recording.engine.down = True
    view = recording.tool("scribe_voices", session_id=recording.sid)
    assert view["state"] == "failed" and "Boltagon" in view["error"] and lines(recording)[1][0] == "otros"
    recording.svc.voices.after_transcription(recording.sid)          # a recording that ends does not wait for it either
    assert lines(recording)[1][0] == "otros"


def test_a_finished_recording_has_its_voices_apart_before_the_minutes(recording):
    recording.svc.voices.after_transcription(recording.sid)
    assert lines(recording)[2][0] == "Voz 2"
    recording.svc.sessions.replace_segments(recording.sid, [Labelled(a, b, who, text) for who, a, b, text in SAID])
    recording.svc.update_settings({"separate_voices": False})
    recording.svc.voices.after_transcription(recording.sid)
    assert lines(recording)[1][0] == "otros"


def test_a_voice_without_a_name_can_own_a_task_and_naming_it_puts_the_minutes_right(recording):
    from datetime import date

    from funes_hoard.audio_memory.meeting_commitments import with_ids
    from funes_hoard.audio_memory.minutes import Transcript, validate_action_items

    svc, sid = recording.svc, recording.sid
    recording.tool("scribe_voices", session_id=sid)
    items, _ = validate_action_items([{"owner": None, "action": "Avisar a recepción", "due_text": "el lunes", "quote": "yo aviso a recepción el lunes"}],
                                     Transcript(svc.sessions.segments(sid)), date(2027, 1, 8))
    assert (items[0]["owner"], items[0]["due_date"]) == ("Voz 2", "2027-01-11") and not with_ids(items)[0]["firm"]
    svc.minutes.store.save({"session_id": sid, "summary": "Voz 2 avisa y Voz 1 dibuja.", "decisions": ["Lo lleva Voz 2."], "action_items": items, "open_questions": [],
                            "participants": [], "model": "", "created_at": 1.0, "stats": {}}, "written")
    svc.voices.name(sid, "Voz 2", 'Marta "Tita" Ruiz')
    now = svc.minutes.store.get(sid)
    assert now["summary"] == 'Marta "Tita" Ruiz avisa y Voz 1 dibuja.' and now["decisions"] == ['Lo lleva Marta "Tita" Ruiz.']
    assert (now["action_items"][0]["owner"], now["action_items"][0]["evidence"]["speaker"]) == ('Marta "Tita" Ruiz',) * 2 and with_ids(now["action_items"])[0]["firm"]


def test_minutes_written_by_baird_with_the_voices_of_the_call():
    from datetime import date

    read = parse_minutes("""# Acta de la reunión del 22-12-2026 02:09

Participantes: Ana (por la voz, 94 %), Voz 3, Luz y yo.

_El modelo no ha contestado. Aquí está lo que se reconoce por las palabras, y la transcripción entera al final._

## Resumen

Se cierra la fecha.

## Acuerdos

- [00:26] Vale, pues lo dejamos para el jueves a las nueve. Lo dijeron Ana y Luz. [imagen f13]

## Tareas

- [ ] [00:33] Renovar el certificado. (responsable: Luz, mañana) Lo dijo Luz. [imagen f16]
- [ ] [00:38] Preparar el informe de costes. (responsable: Voz 3, el viernes) Lo dijo Voz 3. [imagen f18]
- [ ] [01:00] Revisar la documentación. (responsable: yo, mañana) Lo dije yo.
- [ ] [01:05] Pedir el acceso. (responsable: yo, esta tarde) Lo dije yo.
""", date(2026, 12, 22))
    assert read["summary"] == ["Se cierra la fecha."] and read["participants"] == ["Ana", "Luz", "yo"]
    assert read["decisions"][0]["text"] == "Vale, pues lo dejamos para el jueves a las nueve."
    assert [(t["text"], t["owner"], t["due_date"], t["frames"]) for t in read["tasks"]] == [
        ("Renovar el certificado.", "Luz", "2026-12-23", ["f16"]), ("Preparar el informe de costes.", "Voz 3", "2026-12-25", ["f18"]), ("Revisar la documentación.", "yo", "2026-12-23", []), ("Pedir el acceso.", "yo", None, [])]
    assert read["tasks"][3]["due_text"] == "esta tarde"
    event = {"session": "m", "t0": 110.0, "t1": 118.0, "type": "transcript", "source": "remote", "data": {
        "utterance": 1, "final": True, "label": "Ana y Voz 3", "text": "Vale. Lo miro yo.", "frame": "f1",
        "parts": [{"voice": "v1", "label": "Ana", "text": "Vale.", "t0": 110.0}, {"voice": "v3", "label": "Voz 3", "text": "Lo miro yo.", "t0": 112.5}]}}
    heard = parse_events([{"session": "m", "t0": 100.0, "type": "session", "data": {"state": "live"}}, event])
    assert [(s["speaker"], s["start_s"], s["end_s"], s["text"]) for s in heard["segments"]] == [("Ana", 10.0, 12.5, "Vale."), ("Voz 3", 12.5, 18.0, "Lo miro yo.")]
