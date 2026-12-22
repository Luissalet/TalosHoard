"""Curated summaries, procedures and finished minutes for the family's central memory (knowledge.publish)."""
import importlib.util
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from talos_hoard import knowledge as kn
from talos_hoard.app import create_app

ROOT = Path(__file__).resolve().parent.parent
IMPORTER = ROOT.parent / "Mopple's Hoard" / "mopple_hoard" / "migrate" / "talos.py"
# The line format Mopple's Talos importer accepts (mopple_hoard/migrate/talos.py, _EXPORT_FIELDS and its checks).
CONTRACT_FIELDS = {"id", "kind", "title", "text", "scope", "started_at", "ended_at", "recorded_at"}
CONTRACT_SCOPE = {"sphere", "project", "world"}
WORK = {"sphere": "work", "project": "demo", "world": None}
# Native audio schema (funes_hoard/audio_memory/db.py), only the tables the minutes read.
AUDIO_DDL = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'other',
  status TEXT NOT NULL DEFAULT 'recording', started_at REAL NOT NULL, ended_at REAL, notes TEXT NOT NULL DEFAULT '');
CREATE TABLE segments (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, start_s REAL NOT NULL,
  end_s REAL NOT NULL, text TEXT NOT NULL);
CREATE TABLE minutes (session_id TEXT PRIMARY KEY, summary TEXT NOT NULL DEFAULT '', decisions TEXT NOT NULL DEFAULT '[]',
  action_items TEXT NOT NULL DEFAULT '[]', open_questions TEXT NOT NULL DEFAULT '[]', participants TEXT NOT NULL DEFAULT '[]',
  created_at REAL NOT NULL);
"""


def row(source_id="demo-1", kind="project_session", text="Tested two shapes."):
    return {"id": source_id, "kind": kind, "title": "Prototype workshop", "text": text, "scope": dict(WORK),
            "started_at": "2023-11-14T22:13:20+00:00", "ended_at": "2023-11-14T22:23:20+00:00",
            "recorded_at": "2023-11-14T22:25:00+00:00"}


class FakeClient:
    def __init__(self, answer=None):
        self.answer = answer or {"ok": True}
        self.calls = []

    def remember(self, item, key):
        self.calls.append(("remember", item, key))
        return dict(self.answer)

    def silence(self, uri, key):
        self.calls.append(("silence", uri, key))
        return dict(self.answer)

    def restore(self, uri, key):
        self.calls.append(("restore", uri, key))
        return dict(self.answer)

    def replay(self):
        self.calls.append(("replay",))
        return {"ok": True, "sent": 0, "pending": 0}

    def outbox(self):
        return {"pending": 1 if self.answer.get("queued") else 0, "refused": 0}


def publisher(tmp_path, mode="file", client=None, **kwargs):
    return kn.KnowledgePublisher(tmp_path / "talos", tmp_path / "native", mode=mode, client=client or FakeClient(), **kwargs)


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_importer():
    if not IMPORTER.is_file():
        pytest.skip("Mopple's Hoard is not next to this repository")
    spec = importlib.util.spec_from_file_location("mopple_talos_importer_under_test", IMPORTER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MemoryStore:
    def __init__(self):
        self.items = {}

    def get_item(self, uri, *, scope, include_silenced, as_of=None):
        item = self.items.get(uri)
        return item if item and item["scope"] == scope else None

    def put_item(self, *, idempotency_key, **item):
        self.items.setdefault(item["uri"], item)
        return item


# ------------------------------------------------------------------------------------------------ format
def test_export_lines_follow_the_importer_contract(tmp_path):
    pub = publisher(tmp_path)
    pub.publish(row())
    pub.publish(row("proc-1", "procedure") | {"scope": {"sphere": "personal", "project": None, "world": None}})
    written = lines(pub.export_path)
    assert len(written) == 2
    for line in written:
        assert set(line) == CONTRACT_FIELDS
        assert set(line["scope"]) == CONTRACT_SCOPE
        assert line["kind"] in ("project_session", "procedure")
        assert kn.ID_RE.fullmatch(line["id"])
        for field in ("started_at", "ended_at", "recorded_at"):
            assert kn.datetime.fromisoformat(line[field]).tzinfo is not None
    with pytest.raises(kn.KnowledgeError):
        pub.publish(row() | {"scope": {"sphere": "work", "project": None, "world": None}})  # a session needs a project
    with pytest.raises(kn.KnowledgeError):
        pub.publish(row() | {"ended_at": row()["started_at"]})
    with pytest.raises(kn.KnowledgeError):
        pub.publish(row("bad id!"))
    with pytest.raises(kn.KnowledgeError):
        pub.publish(row(text="x" * (kn.MAX_TEXT_CHARS + 1)))
    assert len(lines(pub.export_path)) == 2


def test_real_importer_accepts_the_export_and_builds_the_pushed_item(tmp_path):
    importer = load_importer()
    pub = publisher(tmp_path)
    pub.publish(row())
    pub.publish(row("proc-1", "procedure"))
    report = importer.plan(pub.export_path.parent)
    assert report["by_kind"] == {"meeting_minutes": 0, "project_session": 1, "procedure": 1}
    store = MemoryStore()
    assert importer.run(pub.export_path, store, dry_run=False)["inserted"] == 2
    for line in lines(pub.export_path):
        assert store.items[kn.uri_of(line["kind"], line["id"])] == kn.item_of_row(line)


def test_publish_is_idempotent_by_id_and_replaces_an_edit(tmp_path):
    pub = publisher(tmp_path)
    first = pub.publish(row())
    again = pub.publish(row())
    assert first["changed"] is True and again["changed"] is False
    assert first["uri"] == "hoard://talos/digest/session-demo-1"
    edited = pub.publish(row(text="Tested three shapes."))
    assert edited["changed"] is True
    assert [line["text"] for line in lines(pub.export_path)] == ["Tested three shapes."]
    pub.publish(row(kind="procedure"))  # the same id under another kind is another entry
    assert len(lines(pub.export_path)) == 2
    assert not list(pub.export_path.parent.glob(".*.tmp"))


def test_unpublish_removes_only_that_entry(tmp_path):
    pub = publisher(tmp_path)
    pub.publish(row())
    pub.publish(row("demo-2"))
    result = pub.unpublish("project_session", "demo-1")
    assert result["removed"] is True and "only adds entries" in result["note"]
    assert [line["id"] for line in lines(pub.export_path)] == ["demo-2"]
    assert pub.unpublish("project_session", "demo-1")["removed"] is False
    with pytest.raises(kn.KnowledgeError):
        pub.unpublish("meeting_minutes", "demo-2")


def test_off_writes_nothing(tmp_path):
    pub = publisher(tmp_path, mode="off")
    with pytest.raises(kn.KnowledgeError) as error:
        pub.publish(row())
    assert error.value.status == 409
    assert not pub.export_path.exists() and not (tmp_path / "talos").exists()
    assert pub.status() == {"publish": "off", "published": 0, "pending": 0, "refused": 0, "last_error": ""}


def test_export_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(kn, "MAX_ENTRIES", 2)
    pub = publisher(tmp_path)
    pub.publish(row("a1"))
    pub.publish(row("a2"))
    with pytest.raises(kn.KnowledgeError, match="unpublish some"):
        pub.publish(row("a3"))
    pub.publish(row("a2", text="Replacing is still allowed."))
    assert len(lines(pub.export_path)) == 2


def test_export_folder_is_the_one_the_importer_reads(tmp_path, monkeypatch):
    monkeypatch.delenv("TALOS_KNOWLEDGE_DIR", raising=False)
    native = tmp_path / "native"
    assert kn.export_dir_for(tmp_path, native / "activity" / "data" / "audio") == native
    assert kn.export_dir_for(tmp_path, tmp_path / "audio") == tmp_path
    monkeypatch.setenv("TALOS_KNOWLEDGE_DIR", str(tmp_path / "elsewhere"))
    assert kn.export_dir_for(tmp_path, native / "activity" / "data" / "audio") == tmp_path / "elsewhere"


# ------------------------------------------------------------------------------------------------ push
def test_push_sends_once_and_reports_each_outcome(tmp_path):
    client = FakeClient()
    pub = publisher(tmp_path, mode="push", client=client)
    sent = pub.publish(row())
    assert sent["push"] == {"status": "sent"}
    (_, item, key), = client.calls
    assert item == kn.item_of_row(lines(pub.export_path)[0]) and key.startswith("talos/knowledge/v1/hoard://talos/digest/session-demo-1/")
    assert pub.publish(row())["push"] == {"status": "unchanged"}
    assert len(client.calls) == 1

    client.answer = {"ok": False, "kind": "app_down", "error": "mopple unreachable", "queued": True}
    queued = pub.publish(row("demo-2"))
    assert queued["push"] == {"status": "queued", "reason": "app_down"}
    assert pub.status()["pending"] == 1 and pub.status()["refused"] == 0

    client.answer = {"ok": False, "kind": "tool_error", "error": "scope not allowed", "queued": False}
    refused = pub.publish(row("demo-3"))
    assert refused["push"] == {"status": "refused", "reason": "scope not allowed"}
    status = pub.status()
    assert status["refused"] == 1 and status["last_error"] == "scope not allowed"
    assert status["published"] == 3  # the file still carries it for the importer

    client.answer = {"ok": True}
    assert pub.publish(row("demo-3"))["push"] == {"status": "sent"}  # a refused entry is retried on the next publish
    assert pub.status()["refused"] == 0
    removed = pub.unpublish("project_session", "demo-1")
    assert removed["push"] == {"status": "sent"} and client.calls[-1][0] == "silence"
    assert pub.publish(row())["push"] == {"status": "sent"}
    assert [c[0] for c in client.calls[-2:]] == ["remember", "restore"]


def test_file_mode_never_pushes(tmp_path):
    client = FakeClient()
    pub = publisher(tmp_path, mode="file", client=client)
    pub.publish(row())
    pub.unpublish("project_session", "demo-1")
    assert pub.tick() == {"publish": "file"}
    assert client.calls == []


def audio_db(directory, sessions):
    directory.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / kn.AUDIO_DB_NAME)) as db, db:
        db.executescript(AUDIO_DDL)
        for sid, kind, status, ended, summary, created in sessions:
            db.execute("INSERT INTO sessions(id,title,kind,status,started_at,ended_at,notes) VALUES (?,?,?,?,1700000000,?,'RAW_NOTES')",
                       (sid, "Example planning", kind, status, ended))
            db.execute("INSERT INTO minutes(session_id,summary,decisions,open_questions,action_items,participants,created_at)"
                       " VALUES (?,?,'[\"Review the mock-up\"]','[\"Which material?\"]','[{\"q\":\"RAW_QUOTE\"}]','[\"RAW_PERSON\"]',?)",
                       (sid, summary, created))
        db.execute("INSERT INTO segments(session_id,start_s,end_s,text) VALUES ('m-new',0,1,'RAW_TRANSCRIPT')")
    return directory / kn.AUDIO_DB_NAME


def test_push_sends_minutes_finished_after_push_was_enabled(tmp_path):
    audio = tmp_path / "native" / "activity" / "data" / "audio"
    database = audio_db(audio, [
        ("m-old", "meeting", "done", 1700000600, "Older minutes.", 1700000100),
        ("m-new", "meeting", "done", 1700000600, "Test a cardboard prototype.", 1700000700),
        ("m-open", "meeting", "processing", None, "Not final.", 1700000700),
        ("m-talk", "interview", "done", 1700000600, "Not a meeting.", 1700000700),
    ])
    before = database.read_bytes()
    client = FakeClient()
    clock = [1700000500.0]
    pub = kn.KnowledgePublisher(tmp_path / "talos", tmp_path / "native", audio_dir=audio, client=client, clock=lambda: clock[0])
    assert pub.sync_minutes()["seen"] == 0  # off: nothing read
    pub.set_mode("push")
    result = pub.tick()
    assert result["minutes"] == {"seen": 1, "sent": 1, "queued": 0, "refused": 0, "unchanged": 0}
    (_, item, _), = [c for c in client.calls if c[0] == "remember"]
    assert item["uri"] == "hoard://talos/digest/meeting-m-new"
    assert item["scope"] == {"sphere": "personal", "project": None, "world": None}
    assert "Review the mock-up" in item["text"] and "Which material?" in item["text"]
    assert "RAW_" not in json.dumps(item)
    assert pub.tick()["minutes"]["unchanged"] == 1
    assert pub.status()["published"] == 1
    assert database.read_bytes() == before
    importer = load_importer() if IMPORTER.is_file() else None
    if importer is not None:  # the pushed minutes are the item the importer would build
        store = MemoryStore()
        importer.run(tmp_path / "native", store, dry_run=False)
        assert store.items["hoard://talos/digest/meeting-m-new"] == item


def test_real_family_client_queues_when_the_hub_is_down(tmp_path, monkeypatch):
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    talos_dir = tmp_path / "talos"
    talos_dir.mkdir()
    (talos_dir / "mcp-token").write_text("synthetic-token", encoding="utf-8")
    pub = kn.KnowledgePublisher(talos_dir, tmp_path / "native", mode="push", client=kn.FamKnowClient(talos_dir))
    result = pub.publish(row())
    assert result["push"]["status"] == "queued"
    outbox = [json.loads(line) for line in (talos_dir / "mopple-outbox.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["app"], r["operation"], r["arguments"]["item"]["uri"]) for r in outbox] == [
        ("talos", "remember", "hoard://talos/digest/session-demo-1")]
    assert pub.status()["pending"] == 1
    assert pub.tick()["replay"]["pending"] == 1


# ------------------------------------------------------------------------------------------------ runtime
def client_for(app):
    return TestClient(app, base_url="http://127.0.0.1:5220")


def call(c, app, name, arguments):
    return c.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token}, json={"name": name, "arguments": arguments})


def test_runtime_off_by_default_setting_persists_and_health_block(tmp_path, monkeypatch):
    monkeypatch.delenv("TALOS_KNOWLEDGE_DIR", raising=False)
    app = create_app(tmp_path, port=5220)
    with client_for(app) as c:
        health = c.get("/api/health").json()
        assert health["knowledge"] == {"publish": "off", "published": 0, "pending": 0, "refused": 0, "last_error": ""}
        args = {"project": "demo", "title": "Prototype workshop", "text": "Tested two shapes.",
                "start": "2023-11-14T22:13:20+00:00", "end": "2023-11-14T22:23:20+00:00"}
        refused = call(c, app, "summary_publish", args)
        assert refused.status_code == 409 and refused.json()["error"] == "knowledge_publish_off"
        assert not (tmp_path / kn.EXPORT_NAME).exists()
        assert c.put("/api/knowledge/settings", json={"publish": "everywhere"}).status_code == 400
        assert c.put("/api/knowledge/settings", json={"publish": "file"}, headers={"Origin": "https://example.com"}).status_code == 403
        assert c.put("/api/knowledge/settings", json={"publish": "file"}).json()["publish"] == "file"
        published = call(c, app, "summary_publish", args).json()
        assert published["uri"] == "hoard://talos/digest/session-demo-20231114T221320Z"
        assert c.post("/api/knowledge/procedures/publish", json={**args, "title": "Cut the template", "text": "1. Cut."}).status_code == 200
        status = call(c, app, "knowledge_status", {}).json()
        assert status["published"] == 2 and {e["kind"] for e in status["entries"]} == {"project_session", "procedure"}
        assert "text" not in status["entries"][0]
        assert c.get("/api/health").json()["knowledge"]["published"] == 2
        assert c.post("/api/knowledge/summaries/unpublish", json={"id": published["id"]}).json()["removed"] is True
        names = {t["name"] for t in c.get("/api/agent/tools").json()["tools"]}
        assert kn.TOOL_NAMES <= names
    assert json.loads((tmp_path / "modules.json").read_text(encoding="utf-8"))["knowledge"] == {"publish": "file"}
    assert create_app(tmp_path, port=5220).state.knowledge.mode == "file"


@pytest.fixture
def quiet_activity(monkeypatch, tmp_path):
    for key, value in {"HOARD_HUB_URL": "http://127.0.0.1:1", "HOARD_FAUSTUS_URL": "http://127.0.0.1:1"}.items():
        monkeypatch.setenv(key, value)
    from funes_hoard import api
    from funes_hoard.collectors.fake import FakeProbe
    from funes_hoard.core.spans import Sample
    monkeypatch.setattr(api, "_pick_probe", lambda demo: FakeProbe([Sample(1700000000, "Fixture", "fixture.exe", "Synthetic", 1, 0, False)]))
    monkeypatch.setattr(api, "windows_recent_dir", lambda: None)


def test_runtime_builds_from_activity_or_refuses(tmp_path, quiet_activity):
    app = create_app(tmp_path, port=5220)
    with client_for(app) as c:
        c.put("/api/knowledge/settings", json={"publish": "file"})
        window = {"title": "Cut the template", "start": "2023-01-02T10:00:00+00:00", "end": "2023-01-02T10:30:00+00:00"}
        assert call(c, app, "procedure_publish", window).json()["error"] == "module_disabled"
        assert c.put("/api/modules/activity", json={"enabled": True}).status_code == 200
        empty = call(c, app, "procedure_publish", window)
        assert empty.status_code == 409 and empty.json()["error"] == "empty_procedure"
        missing = call(c, app, "summary_publish", {"project": "demo", "title": "Day", "day": "2023-11-14"})
        assert missing.status_code == 404 and missing.json()["error"] == "no_narrative"
        db = app.state.modules["activity"].app.state.db
        db.execute("INSERT INTO day_narratives(day, day_start_ts, text, model, generated_at) VALUES (?, ?, ?, ?, ?)",
                   ("2023-11-14", 1699916400.0, "A calm day on the prototype.", "test", 1700000000.0))
        made = call(c, app, "summary_publish", {"project": "demo", "title": "Day", "day": "2023-11-14"}).json()
        line, = lines(app.state.knowledge.export_path)
        assert line["text"] == "A calm day on the prototype." and line["id"] == made["id"]
        start, end = (kn.datetime.fromisoformat(line[k]) for k in ("started_at", "ended_at"))
        assert 23 * 3600 <= (end - start).total_seconds() <= 25 * 3600


# ------------------------------------------------------------------------------------------------ interface support
def test_entries_carry_their_delivery_status(tmp_path):
    client = FakeClient()
    pub = publisher(tmp_path, mode="file", client=client)
    pub.publish(row("file-only"))
    assert [e["status"] for e in pub.entries()] == ["file"]
    pub.set_mode("push")
    pub.publish(row("sent-1"))
    client.answer = {"ok": False, "kind": "app_down", "queued": True}
    client.pending_uris = lambda: {kn.uri_of("project_session", "queued-1")}
    (pub.data_dir / "mopple-outbox.jsonl").write_text("{}\n", encoding="utf-8")  # the outbox exists, the fake lists it
    pub.publish(row("queued-1"))
    client.answer = {"ok": False, "kind": "tool_error", "error": "scope not allowed", "queued": False}
    pub.publish(row("refused-1"))
    status = {e["id"]: e["status"] for e in pub.entries()}
    assert status == {"file-only": "file", "sent-1": "sent", "queued-1": "queued", "refused-1": "refused"}
    assert all("text" not in e for e in pub.entries())


def test_minutes_state_follows_the_mode_and_the_push_moment(tmp_path):
    audio = tmp_path / "native" / "activity" / "data" / "audio"
    audio_db(audio, [
        ("m-old", "meeting", "done", 1700000600, "Older minutes.", 1700000100),
        ("m-new", "meeting", "done", 1700000600, "Test a cardboard prototype.", 1700000700),
        ("m-open", "meeting", "processing", None, "Not final.", 1700000700),
        ("m-talk", "interview", "done", 1700000600, "Not a meeting.", 1700000700),
    ])
    client = FakeClient()
    pub = kn.KnowledgePublisher(tmp_path / "talos", tmp_path / "native", audio_dir=audio, client=client, clock=lambda: 1700000500.0)
    state = lambda sid: pub.minutes_state(sid)["state"]  # noqa: E731
    assert state("m-new") == "off" and state("m-open") == "not_final" and state("m-talk") == "not_final"
    assert state("missing") == "not_final"
    with pytest.raises(kn.KnowledgeError):
        pub.minutes_state("../bad")
    pub.set_mode("file")
    assert state("m-new") == "importer"
    pub.set_mode("push")
    assert state("m-old") == "importer"  # finished before push was turned on
    assert state("m-new") == "waiting"
    pub.tick()
    assert state("m-new") == "sent"
    minutes, = pub.minutes_entries()
    assert minutes == {"id": "m-new", "kind": "meeting_minutes", "uri": "hoard://talos/digest/meeting-m-new",
                       "title": "Example planning", "started_at": kn.utc_iso(1700000000), "status": "sent"}
    assert "RAW_" not in json.dumps(pub.minutes_state("m-new"))


def test_minutes_state_reports_queued_and_refused(tmp_path):
    audio = tmp_path / "audio"
    audio_db(audio, [("m-new", "meeting", "done", 1700000600, "Summary.", 1700000700)])
    client = FakeClient({"ok": False, "kind": "app_down", "queued": True})
    client.pending_uris = lambda: {"hoard://talos/digest/meeting-m-new"}
    pub = kn.KnowledgePublisher(tmp_path / "talos", tmp_path / "native", audio_dir=audio, client=client, clock=lambda: 1700000500.0)
    pub.set_mode("push")
    pub.tick()
    (pub.data_dir / "mopple-outbox.jsonl").write_text("{}\n", encoding="utf-8")
    assert pub.minutes_state("m-new")["state"] == "queued"
    client.answer = {"ok": False, "kind": "tool_error", "error": "not allowed", "queued": False}
    state = pub._state()
    state["pushed"].clear()
    pub._save_state(state)
    pub.tick()
    refused = pub.minutes_state("m-new")
    assert refused["state"] == "refused" and refused["reason"] == "not allowed"


def test_real_client_lists_the_uris_waiting_in_the_outbox(tmp_path, monkeypatch):
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    talos_dir = tmp_path / "talos"
    talos_dir.mkdir()
    (talos_dir / "mcp-token").write_text("synthetic-token", encoding="utf-8")
    client = kn.FamKnowClient(talos_dir)
    assert client.pending_uris() == set()
    pub = kn.KnowledgePublisher(talos_dir, tmp_path / "native", mode="push", client=client)
    pub.publish(row())
    assert client.pending_uris() == {"hoard://talos/digest/session-demo-1"}
    assert pub.entries()[0]["status"] == "queued"


def test_runtime_minutes_route_and_status_list(tmp_path, monkeypatch):
    monkeypatch.delenv("TALOS_KNOWLEDGE_DIR", raising=False)
    app = create_app(tmp_path, port=5220)
    audio_db(app.state.modules["audio"].data_dir, [("m-new", "meeting", "done", 1700000600, "Summary.", 1700000700)])
    with client_for(app) as c:
        assert c.get("/api/knowledge/minutes/m-new").json()["state"] == "off"
        assert c.get("/api/knowledge/minutes/nothing").json() == {
            "session_id": "nothing", "uri": "hoard://talos/digest/meeting-nothing", "publish": "off", "final": False,
            "state": "not_final", "reason": "", "scope": None}
        assert c.get("/api/knowledge/minutes/bad%20id").status_code == 400
        c.put("/api/knowledge/settings", json={"publish": "file"})
        assert c.get("/api/knowledge/minutes/m-new").json()["state"] == "importer"
        status = c.get("/api/knowledge").json()
        assert status["minutes"] == [] and status["entries"] == []


def test_central_memory_page_and_gestures_are_served(tmp_path):
    app = create_app(tmp_path, port=5220)
    with client_for(app) as c:
        page = c.get("/static/knowledge.html")
        assert page.status_code == 200 and 'name="publish" value="push"' in page.text and "knowledge.js" in page.text
        script = c.get("/static/knowledge.js").text
        assert "/api/knowledge/settings" in script and "innerHTML" not in script
        shared = c.get("/static/knowledge-ui.js").text
        assert "showModal" in shared and "innerHTML" not in shared
        assert c.get("/static/knowledge.css").status_code == 200
        assert 'href="/static/knowledge.html"' in c.get("/").text
        assert 'href="/static/knowledge.html"' in c.get("/static/analysis.html").text
        analysis = c.get("/static/analysis.js").text
        assert "/api/knowledge/procedures/publish" in analysis and "/api/knowledge/minutes/" in analysis
    activity = next((ROOT / "funes_hoard" / "static" / "assets").glob("index-*.js")).read_text(encoding="utf-8")
    assert "/api/knowledge/summaries/publish" in activity
    audio = next((ROOT / "funes_hoard" / "audio_memory" / "static" / "assets").glob("index-*.js")).read_text(encoding="utf-8")
    assert "/api/knowledge/minutes/" in audio


def test_republishing_the_same_content_later_rewrites_and_sends_nothing(tmp_path):
    # The publish routes stamp recorded_at with the current time; the same content published again must not count as an edit.
    client = FakeClient()
    pub = publisher(tmp_path, mode="push", client=client)
    first = pub.publish(row())
    before = pub.export_path.read_bytes()
    again = pub.publish(row() | {"recorded_at": "2023-11-15T08:00:00+00:00"})
    assert first["changed"] is True and again["changed"] is False and again["push"] == {"status": "unchanged"}
    assert pub.export_path.read_bytes() == before and len(client.calls) == 1
    edited = pub.publish(row(text="Tested three shapes.") | {"recorded_at": "2023-11-15T08:00:00+00:00"})
    assert edited["changed"] is True and edited["push"] == {"status": "sent"}
    assert lines(pub.export_path)[0]["recorded_at"] == "2023-11-15T08:00:00+00:00"


def test_tick_resends_refused_entries_and_clears_the_last_error(tmp_path):
    client = FakeClient({"ok": False, "kind": "auth", "error": "the hub refused this app's token", "queued": False})
    pub = publisher(tmp_path, mode="push", client=client)
    assert pub.publish(row())["push"]["status"] == "refused"
    assert pub.publish(row("demo-2", "procedure"))["push"]["status"] == "refused"
    assert pub.unpublish("procedure", "demo-2")["push"] is None  # never delivered: nothing to silence, the refusal goes
    assert not [c for c in client.calls if c[0] == "silence"]
    assert pub.status()["last_error"] and pub.status()["refused"] == 1
    client.answer = {"ok": True}
    result = pub.tick()
    assert result["refused"] == {"seen": 1, "sent": 1, "queued": 0, "refused": 0, "unchanged": 0}
    status = pub.status()
    assert status["refused"] == 0 and status["last_error"] == ""
    assert [e["status"] for e in pub.entries()] == ["sent"]
    assert sum(1 for c in client.calls if c[0] == "remember") == 3
    assert pub.tick()["refused"]["seen"] == 0  # nothing refused any more: nothing resent


def test_a_refused_withdrawal_is_shown_by_both_withdraw_gestures(tmp_path):
    app = create_app(tmp_path, port=5220)
    with client_for(app) as c:
        shared = c.get("/static/knowledge-ui.js").text
        assert "export const withdrawProblem" in shared and "withdraw_refused" in shared
        for page in ("/static/knowledge.js", "/static/analysis.js"):
            script = c.get(page).text
            assert "showError(withdrawProblem(answer, lang))" in script



def test_a_refused_silence_is_retried_when_withdrawing_again(tmp_path):
    client = FakeClient()
    pub = publisher(tmp_path, mode="push", client=client)
    pub.publish(row())
    client.answer = {"ok": False, "kind": "tool_error", "error": "No item matches that URI in the requested scope.", "queued": False}
    first = pub.unpublish("project_session", "demo-1")
    assert first["push"]["status"] == "refused" and pub.status()["refused"] == 1
    client.answer = {"ok": True}
    second = pub.unpublish("project_session", "demo-1")
    assert second["removed"] is False and second["push"] == {"status": "sent"}
    assert [c[0] for c in client.calls].count("silence") == 2
    status = pub.status()
    assert status["refused"] == 0 and status["last_error"] == ""


def test_withdrawing_an_entry_that_never_arrived_clears_its_refusal(tmp_path):
    client = FakeClient({"ok": False, "kind": "auth", "error": "the hub refused this app's token", "queued": False})
    pub = publisher(tmp_path, mode="push", client=client)
    pub.publish(row())
    assert pub.status()["refused"] == 1 and pub.status()["last_error"]
    assert pub.unpublish("project_session", "demo-1")["push"] is None
    assert [c[0] for c in client.calls] == ["remember"]
    status = pub.status()
    assert status["refused"] == 0 and status["last_error"] == "" and status["published"] == 0
