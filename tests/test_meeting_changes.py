"""Changes an agent proposes on a meeting: some are kept, others discarded, and a kept one can be taken back."""
from test_materials import meeting, talos  # noqa: F401 - fixture
from test_modules import quiet_engines  # noqa: F401 - fixture


def propose(c, tool, **args):
    out = c.post("/api/agent/call", json={"name": tool, "arguments": args}, headers={"Authorization": "Bearer " + c.app.state.token, "X-Hoard-Mode": "propose",
                                                                                     "X-Agent-Session": "s1", "X-Agent": "faustus"}).json()
    assert "proposal" in out, out
    return out["proposal"]["id"]


def test_changes_to_the_minutes_are_decided_one_by_one(talos):  # noqa: F811
    sid = meeting(talos)
    before = talos.svc.minutes.store.get(sid)
    action = talos.tool("minutes_get", minutes_id=sid)["action_items"][0]["id"]
    pid = propose(talos, "minutes_edit", session_id=sid, decisions=["El plano se cierra mañana.", "La puerta no se toca."],
                  actions=[{"id": action, "due": "2027-01-12"}, {"action": "Avisar a recepción", "owner": "yo", "quote": "Hay que cerrar el plano de la sala"}])
    assert talos.svc.minutes.store.get(sid) == before  # nothing is written until somebody decides
    found = talos.get(f"/api/family/proposals/{pid}").json()
    changes = {(c["op"], c["path"].split("/")[0], c["path"].split("/")[-1] if c["op"] == "set" else ""): c for c in found["changes"]}
    assert set(changes) == {("set", "decisions", "text"), ("insert", "decisions", ""), ("set", "actions", "due"), ("insert", "actions", "")}, found["changes"]
    reworded = changes["set", "decisions", "text"]
    assert (reworded["before"], reworded["after"]) == ("El plano se cierra hoy.", "El plano se cierra mañana.") or reworded["anchor"]
    talos.post(f"/api/family/proposals/{pid}/ready", json={"summary": "Cambio el día y añado un aviso"})
    keep = [changes["set", "actions", "due"]["id"], changes["insert", "actions", ""]["id"], reworded["id"]]
    out = talos.post(f"/api/family/proposals/{pid}/decide", json={"keep": keep, "discard": [changes["insert", "decisions", ""]["id"]]}).json()
    assert len(out["kept"]) == 3 and not out["failed"] and out["proposal"]["status"] == "closed", out
    now = talos.svc.minutes.store.get(sid)
    assert now["decisions"] == ["El plano se cierra mañana."]
    assert [(i["action"], i["owner"], i["due_date"]) for i in now["action_items"]] == [("Revisar el plano", "Marta", "2027-01-12"), ("Avisar a recepción", "yo", None)]
    assert now["action_items"][1]["evidence"]["start_s"] == 0.5
    back = talos.post(f"/api/family/proposals/{pid}/undo", json={"changes": [reworded["id"]]}).json()
    assert back.get("ok"), back
    assert talos.svc.minutes.store.get(sid)["decisions"] == ["El plano se cierra hoy."]


def test_an_agreement_taken_back_returns_as_it_was(talos):  # noqa: F811
    sid = meeting(talos)
    stored = talos.svc.minutes.store.get(sid)
    stored["action_items"][0].update(due_text="el lunes", frames=[{"t": 5.0, "file": "a.jpg"}])
    talos.svc.minutes.store.save(stored, "imported")
    before = talos.svc.minutes.store.get(sid)["action_items"]
    ident = before[0]["id"]
    for change in ({"id": ident, "remove": True}, {"id": ident, "owner": "yo", "due": "2027-01-12"}):
        pid = propose(talos, "minutes_edit", session_id=sid, actions=[change])
        talos.post(f"/api/family/proposals/{pid}/ready", json={"summary": "Un cambio"})
        out = talos.post(f"/api/family/proposals/{pid}/decide", json={"keep": "all"}).json()
        assert out["kept"] and not out["failed"], out
        assert talos.svc.minutes.store.get(sid)["action_items"] != before
        back = talos.post(f"/api/family/proposals/{pid}/undo", json={"changes": out["kept"]}).json()
        assert back.get("ok") and not back["conflicts"], back
        assert talos.svc.minutes.store.get(sid)["action_items"] == before, change


def test_changes_to_the_transcript(talos):  # noqa: F811
    sid = meeting(talos)
    lines = talos.tool("scribe_transcript", session_id=sid)["segments"]
    pid = propose(talos, "scribe_correct", session_id=sid, changes=[{"id": lines[0]["id"], "text": "Hay que cerrar el plano de la sala pequeña."}, {"id": lines[2]["id"], "text": ""}])
    assert propose(talos, "scribe_speaker", session_id=sid, speaker="otros", name="Íñigo") == pid  # the same session, the same proposal
    assert [s["speaker"] for s in talos.svc.sessions.segments(sid)] == ["yo", "otros", "yo"]
    assert len(talos.get(f"/api/family/proposals/{pid}").json()["changes"]) == 3
    out = talos.post(f"/api/family/proposals/{pid}/decide", json={"keep": "all"}).json()
    assert len(out["kept"]) == 3, out
    assert [(s["speaker"], s["text"]) for s in talos.svc.sessions.segments(sid)] == [("yo", "Hay que cerrar el plano de la sala pequeña."), ("Íñigo", "Yo lo dibujo hoy y Marta lo revisa el lunes.")]
    back = talos.post(f"/api/family/proposals/{pid}/undo", json={"changes": out["kept"]}).json()
    assert back.get("ok") and not back["conflicts"], (back, talos.get(f"/api/family/proposals/{pid}").json()["changes"])
    assert [(s["speaker"], s["text"]) for s in talos.svc.sessions.segments(sid)] == [("yo", "Hay que cerrar el plano de la sala."), ("otros", "Yo lo dibujo hoy y Marta lo revisa el lunes."), ("yo", "Perfecto.")]


def test_minutes_written_again_arrive_as_changes(talos, monkeypatch):  # noqa: F811
    from funes_hoard.audio_memory.meeting_changes import propose_minutes

    sid = meeting(talos)
    stored = talos.svc.minutes.store.get(sid)
    again = {**stored, "summary": "Se cierra el plano.\nRecepción queda avisada.", "action_items": [
        {"owner": "Íñigo", "action": "Dibujar el plano", "counterpart": "", "due_date": None, "due_text": "hoy", "evidence": {"start_s": 4.2, "end_s": 8.0, "speaker": "otros", "quote": "Yo lo dibujo hoy"}},
        {**stored["action_items"][0], "id": None}]}
    monkeypatch.setattr(talos.svc.minutes, "draft", lambda session_id: {"status": "ready", "minutes": again})
    proposals = talos.app.state.modules["audio"].app.state.proposals
    out = propose_minutes(talos.svc, proposals, sid)
    assert out["status"] == "ready" and out["changes"] == 2, proposals.get(out["proposal"])["changes"]
    assert talos.svc.minutes.store.get(sid)["summary"] == "Se cierra el plano."
    monkeypatch.setattr(talos.svc.minutes, "draft", lambda session_id: {"status": "ready", "minutes": stored})
    assert propose_minutes(talos.svc, proposals, sid)["status"] == "same"
