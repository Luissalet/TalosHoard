"""Work minutes: a session may name the sphere and project its minutes belong to in the family memory. Unset, nothing
changes (personal sphere, no project, as before the field existed). Covers the migration of an existing database, the
store and the PATCH route, and what reads the field: push publication, «Related across the family» and the minutes'
state. All data is invented; the hub and the memory are never reached."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from funes_hoard.audio_memory.db import MIGRATIONS, Database
from funes_hoard.audio_memory.store import SessionStore
from talos_hoard import knowledge as kn

PERSONAL = {"sphere": "personal", "project": None, "world": None}


def make_store(tmp_path):
    audio = tmp_path / "native" / "activity" / "data" / "audio"
    db = Database(audio / kn.AUDIO_DB_NAME)
    return audio, db, SessionStore(db, audio / "sessions")


def finish_with_minutes(db, store, session_id, summary="Plan the cardboard prototype.", created=None):
    store.update(session_id, status="done", ended_at=time.time())
    with db.lock:
        db.conn.execute("INSERT INTO minutes(session_id, summary, decisions, open_questions, created_at) VALUES (?,?,?,?,?)",
                        (session_id, summary, '["Use recycled board"]', '["Which glue?"]', created or time.time()))


def test_an_existing_database_is_migrated_and_keeps_the_personal_sphere(tmp_path):
    path = tmp_path / "old" / kn.AUDIO_DB_NAME
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as conn:  # a database at schema 5, with a session in it
        conn.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
        for index, sql in enumerate(MIGRATIONS[:5], start=1):
            conn.executescript(f"BEGIN;\n{sql}\nINSERT INTO schema_version(version) VALUES ({index});\nCOMMIT;")
        conn.execute("INSERT INTO sessions(id, title, kind, status, started_at) VALUES ('s-old', 'Old meeting', 'meeting', 'done', 1700000000)")
        conn.commit()
    db = Database(path)
    store = SessionStore(db, tmp_path / "old" / "sessions")
    session = store.get("s-old")
    assert (session["sphere"], session["project"], session["title"]) == ("personal", None, "Old meeting")
    assert db.conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == len(MIGRATIONS)
    db.close()


def test_the_store_validates_and_clears_the_fields(tmp_path):
    _, db, store = make_store(tmp_path)
    s = store.create("Weekly sync", "meeting", True, False, "auto")
    assert (s["sphere"], s["project"]) == ("personal", None)
    s = store.update(s["id"], sphere="work", project="  Atalaya   norte ")
    assert (s["sphere"], s["project"]) == ("work", "Atalaya norte")
    assert store.update(s["id"], title="Renamed")["sphere"] == "work"  # other fields leave it alone
    with pytest.raises(ValueError):
        store.update(s["id"], sphere="moon")
    with pytest.raises(ValueError):
        store.update(s["id"], project="x" * 121)
    s = store.update(s["id"], project="")
    assert (s["sphere"], s["project"]) == ("work", None)
    with pytest.raises(sqlite3.IntegrityError):  # the column refuses anything else too
        db.conn.execute("UPDATE sessions SET sphere = 'moon' WHERE id = ?", (s["id"],))
    db.close()


def test_the_patch_route_sets_the_scope_and_refuses_an_unknown_sphere(tmp_path):
    from fastapi import FastAPI

    from funes_hoard.audio_memory.api import sessions as api

    _, db, store = make_store(tmp_path)

    class Svc:
        sessions = store

    app = FastAPI()
    app.state.services = Svc()
    app.include_router(api.router)
    s = store.create("Weekly sync", "meeting", True, False, "auto")
    prefix = api.router.prefix
    with TestClient(app) as client:
        got = client.patch(f"{prefix}/{s['id']}", json={"sphere": "freelance", "project": "Cliente ficticio"})
        assert got.status_code == 200, got.text
        assert (got.json()["sphere"], got.json()["project"]) == ("freelance", "Cliente ficticio")
        assert client.patch(f"{prefix}/{s['id']}", json={"sphere": "moon"}).status_code == 422
        assert client.patch(f"{prefix}/{s['id']}", json={"notes": "only notes"}).json()["sphere"] == "freelance"
    db.close()


class FakeClient:
    def __init__(self):
        self.calls = []

    def remember(self, item, key):
        self.calls.append(item)
        return {"ok": True}

    def replay(self):
        return {"ok": True, "sent": 0, "pending": 0}

    def outbox(self):
        return {"pending": 0, "refused": 0}


def test_publication_related_and_state_follow_the_session_scope(tmp_path):
    audio, db, store = make_store(tmp_path)
    plain = store.create("Family dinner", "meeting", True, False, "auto")
    work = store.create("Atalaya kickoff", "meeting", True, False, "auto")
    store.update(work["id"], sphere="work", project="Atalaya")
    client = FakeClient()
    clock = [time.time() - 60]
    pub = kn.KnowledgePublisher(tmp_path / "talos", tmp_path / "native", audio_dir=audio, client=client, clock=lambda: clock[0])
    pub.set_mode("push")
    finish_with_minutes(db, store, plain["id"])
    finish_with_minutes(db, store, work["id"])
    assert pub.tick()["minutes"]["sent"] == 2
    scopes = {item["uri"]: item["scope"] for item in client.calls}
    assert scopes[kn.uri_of("meeting_minutes", plain["id"])] == PERSONAL
    assert scopes[kn.uri_of("meeting_minutes", work["id"])] == {"sphere": "work", "project": "Atalaya", "world": None}
    assert pub.related_scope(kn.uri_of("meeting_minutes", plain["id"])) == PERSONAL
    assert pub.related_scope(kn.uri_of("meeting_minutes", work["id"]))["project"] == "Atalaya"
    state = pub.minutes_state(work["id"])
    assert (state["state"], state["scope"]["sphere"], state["reason"]) == ("sent", "work", "")
    pub.set_mode("file")
    # the importer files minutes under the session's own scope too: no warning, the scope is the same either way
    in_file = pub.minutes_state(work["id"])
    assert (in_file["state"], in_file["reason"], in_file["scope"]["project"]) == ("importer", "", "Atalaya")
    assert pub.minutes_state(plain["id"])["reason"] == ""
    store.update(work["id"], tags=["privado"])
    with pytest.raises(kn.KnowledgeError) as refused:
        pub.related_scope(kn.uri_of("meeting_minutes", work["id"]))
    assert refused.value.code in kn.DECLINED_CODES
    assert "Plan the cardboard" in json.dumps(client.calls[0]["text"])
    db.close()


def test_a_database_without_the_columns_reads_the_personal_sphere(tmp_path):
    database = tmp_path / kn.AUDIO_DB_NAME
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY)")
        assert kn._scope_columns(conn) == "'personal', ''"
    assert kn.session_scope(None, None) == PERSONAL
    assert kn.session_scope("moon", "x") == PERSONAL
    assert kn.session_scope("work", "  ") == {"sphere": "work", "project": None, "world": None}