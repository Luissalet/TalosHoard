"""«Related across the family» in Talos: the scope the server imposes for each of its items, the routes, and the views.

The family memory is never reached: the private family package's ``fam_know.recall`` and the hub's app list are replaced
by invented answers. All data is invented."""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from talos_hoard import knowledge as kn
from talos_hoard.app import create_app

ROOT = Path(__file__).resolve().parent.parent
PERSONAL = {"sphere": "personal", "project": None, "world": None}
WORK = {"sphere": "work", "project": "Atalaya", "world": None}
AUDIO_DDL = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'other',
  status TEXT NOT NULL DEFAULT 'recording', started_at REAL NOT NULL, ended_at REAL, tags TEXT NOT NULL DEFAULT '[]');
CREATE TABLE minutes (session_id TEXT PRIMARY KEY, summary TEXT NOT NULL DEFAULT '', decisions TEXT NOT NULL DEFAULT '[]',
  action_items TEXT NOT NULL DEFAULT '[]', open_questions TEXT NOT NULL DEFAULT '[]', participants TEXT NOT NULL DEFAULT '[]',
  created_at REAL NOT NULL);
"""
SESSIONS = [  # id, status, ended_at, summary, tags
    ("m-final", "done", 1700000600, "Plan the cardboard prototype.", []),
    ("m-private", "done", 1700000600, "Salary review.", ["cliente", "Privada"]),
    ("m-open", "processing", None, "Not final yet.", []),
    ("m-empty", "done", 1700000600, "   ", []),
]


def audio_db(directory, sessions=SESSIONS):
    directory.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / kn.AUDIO_DB_NAME)) as db, db:
        db.executescript(AUDIO_DDL)
        for sid, status, ended, summary, tags in sessions:
            db.execute("INSERT INTO sessions(id,title,kind,status,started_at,ended_at,tags) VALUES (?,?,'meeting',?,1700000000,?,?)",
                       (sid, "Example planning", status, ended, json.dumps(tags)))
            db.execute("INSERT INTO minutes(session_id,summary,created_at) VALUES (?,?,1700000700)", (sid, summary))
    return directory / kn.AUDIO_DB_NAME


def procedure_row(source_id="label-batch"):
    return {"id": source_id, "kind": "procedure", "title": "Print the label batch", "text": "1. Open the label tool.",
            "scope": dict(WORK), "started_at": "2023-11-14T22:13:20+00:00", "ended_at": "2023-11-14T22:23:20+00:00",
            "recorded_at": "2023-11-14T22:25:00+00:00"}


def test_private_tags_are_compared_without_case_or_accents():
    assert kn.is_private_tags('["cliente", "PRIVADO"]') and kn.is_private_tags(["Private"]) and kn.is_private_tags([" privada "])
    assert not kn.is_private_tags('["privacidad", "cliente"]') and not kn.is_private_tags("not json") and not kn.is_private_tags(None)


def test_each_item_is_asked_about_in_the_scope_talos_files_it_under(tmp_path):
    audio = tmp_path / "native" / "activity" / "data" / "audio"
    database = audio_db(audio)
    before = database.read_bytes()
    pub = kn.KnowledgePublisher(tmp_path / "talos", tmp_path / "native", mode="file", audio_dir=audio, client=object())
    assert pub.related_scope("hoard://talos/digest/meeting-m-final") == PERSONAL
    for uri, code, status in (("hoard://talos/digest/meeting-m-private", "private", 403),
                              ("hoard://talos/digest/meeting-m-open", "not_final", 409),
                              ("hoard://talos/digest/meeting-m-empty", "not_final", 409),
                              ("hoard://talos/digest/meeting-nobody", "not_final", 409),
                              ("hoard://talos/digest/meeting-bad%20id", "bad_uri", 400),
                              ("hoard://talos/procedure/procedure-label-batch", "not_published", 404),
                              ("hoard://links/link/7", "bad_uri", 400), ("", "bad_uri", 400)):
        with pytest.raises(kn.KnowledgeError) as error:
            pub.related_scope(uri)
        assert (error.value.code, error.value.status) == (code, status), uri
    pub.publish(procedure_row())
    assert pub.related_scope("hoard://talos/procedure/procedure-label-batch") == WORK
    assert database.read_bytes() == before                       # read-only


# ------------------------------------------------------------------------------------------------ runtime
@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.delenv("TALOS_KNOWLEDGE_DIR", raising=False)
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")     # never the real hub
    app = create_app(tmp_path, port=5220)
    audio_db(app.state.modules["audio"].data_dir)
    related = sys.modules["talos_hoard._knowledge_link.fam_related"]
    asked = []
    hits = [{"uri": "hoard://links/link/7", "kind": "link", "title": "Cardboard guide", "scope": PERSONAL, "by_app": "links",
             "snippet": "How to plan a cardboard prototype", "score": 0.9, "locator": None, "source": {}},
            {"uri": "hoard://talos/digest/meeting-m-other", "kind": "digest", "title": "Another meeting", "scope": PERSONAL,
             "by_app": "talos", "snippet": "Talos itself", "score": 0.8, "locator": None, "source": {}},
            {"uri": "hoard://kafka/document/3", "kind": "document", "title": "Atalaya contract", "scope": WORK,
             "by_app": "kafka", "snippet": "Work sphere", "score": 0.7, "locator": None, "source": {}}]

    def recall(query, *, scope=None, **kwargs):
        asked.append({"query": query, "scope": scope})
        return {"ok": True, "result": {"hits": hits}}

    monkeypatch.setattr(related._know, "recall", recall)
    monkeypatch.setattr(related, "_apps", lambda timeout: {})
    related.forget()
    with TestClient(app, base_url="http://127.0.0.1:5220") as client:
        client.asked = asked
        yield client
    related.forget()


def test_routes_come_before_the_module_routes_and_speak_as_talos(runtime):
    paths = [getattr(route, "path", "") for route in runtime.app.router.routes]
    modules = paths.index("/{key}/{path:path}")
    assert paths.index("/api/family/related") < modules and paths.index("/api/family/related/open") < modules
    script = runtime.get("/api/family/related.js")
    assert script.status_code == 200 and "customElements.define" in script.text
    assert sys.modules["talos_hoard._knowledge_link.family"].status()["app"] == "talos"


def test_final_minutes_are_asked_about_in_the_personal_scope_whatever_the_page_says(runtime):
    answer = runtime.get("/api/family/related", params={"uri": "hoard://talos/digest/meeting-m-final", "title": "Example planning",
                                                         "text": "Plan the cardboard prototype.", "scope": "work"})
    body = answer.json()
    assert answer.status_code == 200 and body["ok"] is True
    assert runtime.asked[-1]["scope"] == {"sphere": "personal"}
    assert [item["uri"] for item in body["items"]] == ["hoard://links/link/7"]     # not Talos, not the work sphere


def test_private_or_unfinished_minutes_are_declined_and_ask_nothing(runtime):
    # refused on purpose: HTTP 200 {reason: "declined"} so the panel stays silent (no «no responde», no Retry)
    for uri, detail in (("hoard://talos/digest/meeting-m-private", "private"), ("hoard://talos/digest/meeting-m-open", "not_final"),
                        ("hoard://talos/digest/meeting-nobody", "not_final"), ("hoard://talos/procedure/procedure-nope", "not_published")):
        body = runtime.get("/api/family/related", params={"uri": uri, "title": "Example planning"})
        assert body.status_code == 200, uri
        assert (body.json()["ok"], body.json()["reason"], body.json()["detail"]) == (False, "declined", detail), uri
    # a malformed request is still an error
    for uri in (None, "hoard://links/link/7"):
        params = {"title": "Example planning", **({"uri": uri} if uri else {})}
        assert runtime.get("/api/family/related", params=params).status_code == 400, uri
    assert runtime.asked == []


def test_a_published_procedure_is_asked_about_in_its_own_scope(runtime):
    runtime.put("/api/knowledge/settings", json={"publish": "file"})
    assert runtime.post("/api/knowledge/procedures/publish", json={
        "title": "Print the label batch", "text": "1. Open the label tool.", "start": "2023-11-14T22:13:20+00:00",
        "end": "2023-11-14T22:23:20+00:00", "sphere": "work", "project": "Atalaya", "id": "label-batch"}).status_code == 200
    body = runtime.get("/api/family/related", params={"uri": "hoard://talos/procedure/procedure-label-batch",
                                                      "title": "Print the label batch", "scope": "personal"}).json()
    assert body["ok"] is True
    assert runtime.asked[-1]["scope"] == {"sphere": "work", "project": "Atalaya"}
    assert [item["uri"] for item in body["items"]] == ["hoard://kafka/document/3"]


# ------------------------------------------------------------------------------------------------ views
def test_the_minutes_view_mounts_the_element_with_the_minutes_uri_and_privacy():
    source = (ROOT / "ui" / "funes_hoard" / "audio_ui" / "client" / "src" / "components" / "FamilyRelated.jsx").read_text(encoding="utf-8")
    assert "hoard://talos/digest/meeting-${session.id}" in source and 'data-private={isPrivate ? "" : undefined}' in source
    assert "item-title={session.title" in source and "private-label={PRIVATE_LABEL}" in source and "key=" not in source
    assert '"privado", "privada", "private"' in source and "|| !!generating" in source
    assert "minutes.summary" in source and "open_questions" in source and "action_items" not in source and "participants" not in source
    assert "scope=" not in source                                    # the server decides the scope
    page = (ROOT / "ui" / "funes_hoard" / "audio_ui" / "client" / "src" / "pages" / "Sesion.jsx").read_text(encoding="utf-8")
    assert "<MinutesRelated" in page and "onState={setMinutesState}" in page
    bundle = next((ROOT / "funes_hoard" / "audio_memory" / "static" / "assets").glob("index-*.js")).read_text(encoding="utf-8")
    assert "hoard-related" in bundle and "/api/family/related.js" in bundle and "hoard://talos/digest/meeting-" in bundle


def test_the_procedure_view_asks_only_about_a_published_procedure_by_its_title(runtime):
    script = runtime.get("/static/analysis.js").text
    start = script.index("function relatedFor(entry)")
    helper = script[start:script.index("return related;", start)]
    assert "setAttribute('uri', entry.uri)" in helper and "setAttribute('item-title', entry.title)" in helper
    assert "setAttribute('title'" not in helper
    assert "text-from" not in helper and "scope" not in helper and "innerHTML" not in script
    publish = script[script.index("async function renderProcedurePublish()"):]
    assert publish.index("box.append(relatedFor(entry))") < publish.index("const off = status.publish === 'off'")
