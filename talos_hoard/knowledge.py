"""Curated knowledge that leaves Talos for the family's central memory (Mopple's Hoard).

Only two things ever leave: curated work-session summaries and reusable procedures that a person or an agent
explicitly publishes, and (in ``push`` mode) finished meeting minutes. Transcripts, window titles, screenshots,
clipboard clips and the rest of the raw activity stay in Talos.

The ``knowledge.publish`` setting decides how far a published entry travels:

* ``off`` (default): nothing is published; publish calls are refused.
* ``file``: the entry is written to ``mopple-summaries.jsonl`` next to the activity data, in the exact line format
  Mopple's periodic Talos importer reads (8 keys; see ``EXPORT_FIELDS``). Mopple picks it up on its next import.
* ``push``: the same file, and the entry is also sent at once with the family's knowledge client
  (``hoard_link.fam_know``). When Mopple is not running the write waits in the client's local outbox and is
  replayed later. Meeting minutes that become final while ``push`` is on are sent too.

The importer only adds entries: removing a line from the file does not retract what Mopple already holds. In
``push`` mode an unpublish also asks Mopple to silence the item.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import threading
import time
import unicodedata
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

EXPORT_NAME = "mopple-summaries.jsonl"
STATE_NAME = "knowledge-state.json"
AUDIO_DB_NAME = "scribe-hoard.db"
MODES = ("off", "file", "push")
SPHERES = ("personal", "work", "freelance")
#: session tags that mark a meeting private: «Related across the family» asks nothing about it (compared folded)
PRIVATE_TAGS = frozenset({"privado", "privada", "private"})
EXPORT_FIELDS = ("id", "kind", "title", "text", "scope", "started_at", "ended_at", "recorded_at")
SCOPE_FIELDS = ("sphere", "project", "world")
# summary_type -> (Mopple kind, uri prefix, source kind); the same table as Mopple's Talos importer
TYPES = {
    "meeting_minutes": ("digest", "meeting", "audio-session"),
    "project_session": ("digest", "session", "work-session"),
    "procedure": ("procedure", "procedure", "procedure-draft"),
}
EXPORT_KINDS = ("project_session", "procedure")
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}\Z")
MAX_ENTRIES = 2000
MAX_TEXT_CHARS = 20_000
MAX_TITLE_CHARS = 200
MAX_EXPORT_BYTES = 8 * 1024 * 1024
PUSH_TIMEOUT_S = 20.0
ELIGIBLE_MINUTES = """
    FROM minutes AS m JOIN sessions AS s ON s.id = m.session_id
    WHERE s.kind = 'meeting' AND s.status = 'done' AND s.ended_at IS NOT NULL
      AND length(trim(m.summary, char(9, 10, 13, 32))) > 0
"""


#: ``related_scope`` errors that refuse an item on purpose (private, not final, not published): «Related across the
#: family» answers them as declined, so the panel stays silent instead of offering a Retry
DECLINED_CODES = frozenset({"private", "not_final", "not_published"})


class KnowledgeError(ValueError):
    """A publish request that cannot be honoured; ``code`` and ``status`` map to the HTTP answer."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


# ------------------------------------------------------------------------------------------------ format
def utc_iso(value: Any, name: str = "time") -> str:
    """An ISO 8601 UTC timestamp. Numbers are epoch seconds; an ISO string without offset is local time."""
    if isinstance(value, bool) or value is None:
        raise KnowledgeError("bad_time", f"{name} is required (ISO 8601 or epoch seconds).")
    try:
        if isinstance(value, (int, float)):
            stamp = datetime.fromtimestamp(float(value), timezone.utc)
        else:
            text = str(value).strip()
            if text.endswith(("Z", "z")):
                text = text[:-1] + "+00:00"
            stamp = datetime.fromisoformat(text)
            if stamp.tzinfo is None:
                stamp = stamp.astimezone()
    except (TypeError, ValueError, OverflowError, OSError):
        raise KnowledgeError("bad_time", f"{name} must be ISO 8601 or epoch seconds.") from None
    return stamp.astimezone(timezone.utc).isoformat()


def _clean_text(value: Any, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise KnowledgeError("bad_arguments", f"{name} must be a non-empty string.")
    if len(value) > limit:
        raise KnowledgeError("too_long", f"{name} is longer than {limit} characters.")
    return value.strip()


def is_private_tags(tags: Any) -> bool:
    """Whether a session's tags (a JSON list, or a list) carry one of :data:`PRIVATE_TAGS` (no case, no accents)."""
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except ValueError:
            return False
    if not isinstance(tags, list):
        return False
    folded = {"".join(ch for ch in unicodedata.normalize("NFKD", str(tag).strip().lower()) if not unicodedata.combining(ch))
              for tag in tags}
    return bool(folded & PRIVATE_TAGS)


def make_scope(sphere: Any = "work", project: Any = None, world: Any = None) -> dict:
    if sphere not in SPHERES:
        raise KnowledgeError("bad_scope", f"sphere must be one of {', '.join(SPHERES)}.")
    scope = {"sphere": sphere, "project": None, "world": None}
    for field, value in (("project", project), ("world", world)):
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120:
            raise KnowledgeError("bad_scope", f"{field} must be a name of 1-120 characters.")
        scope[field] = value.strip()
    return scope


def session_scope(sphere: Any = None, project: Any = None) -> dict:
    """The scope a meeting's minutes are filed under: the session's own sphere and project when it names them, the personal
    sphere without a project otherwise (every session before the field existed, and an unreadable value)."""
    project = " ".join(str(project or "").split()) or None
    try:
        return make_scope(sphere or "personal", project)
    except KnowledgeError:
        return make_scope("personal")


def _scope_columns(db: sqlite3.Connection) -> str:
    """``s.sphere, s.project`` when the audio database has them (migration 6), constant defaults otherwise."""
    columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
    return "s.sphere, s.project" if {"sphere", "project"} <= columns else "'personal', ''"


def export_row(*, id: str, kind: str, title: str, text: str, scope: dict, started_at: Any, ended_at: Any,  # noqa: A002
               recorded_at: Any) -> dict:
    """One validated line of ``mopple-summaries.jsonl``, with the rules Mopple's importer enforces."""
    if kind not in EXPORT_KINDS:
        raise KnowledgeError("bad_kind", f"kind must be one of {', '.join(EXPORT_KINDS)}.")
    if not isinstance(id, str) or not ID_RE.fullmatch(id):
        raise KnowledgeError("bad_id", "id must be 1-128 letters, digits, '-' or '_' and start with a letter or digit.")
    scope = make_scope(scope.get("sphere"), scope.get("project"), scope.get("world")) if isinstance(scope, dict) else None
    if scope is None:
        raise KnowledgeError("bad_scope", "scope must be an object.")
    if kind == "project_session" and scope["project"] is None:
        raise KnowledgeError("bad_scope", "A work-session summary needs a project.")
    start, end = utc_iso(started_at, "start"), utc_iso(ended_at, "end")
    if datetime.fromisoformat(end) <= datetime.fromisoformat(start):
        raise KnowledgeError("bad_window", "end must be after start.")
    return {
        "id": id, "kind": kind, "title": _clean_text(title, "title", MAX_TITLE_CHARS),
        "text": _clean_text(text, "text", MAX_TEXT_CHARS), "scope": scope,
        "started_at": start, "ended_at": end, "recorded_at": utc_iso(recorded_at, "recorded_at"),
    }


def uri_of(kind: str, source_id: str) -> str:
    mopple_kind, prefix, _ = TYPES[kind]
    return f"hoard://talos/{mopple_kind}/{prefix}-{source_id}"


def mopple_item(source_id: str, summary_type: str, title: str, text: str, scope: dict, start: str, end: str,
                recorded: str) -> dict:
    """The item Mopple's importer builds from the same data, so a pushed item and an imported one are identical."""
    mopple_kind, _, origin_kind = TYPES[summary_type]
    return {
        "uri": uri_of(summary_type, source_id),
        "kind": mopple_kind,
        "title": title,
        "text": text,
        "scope": scope,
        "source": {"uri": f"hoard://talos/{origin_kind}/{source_id}"},
        "valid_from": start,
        "meta": {"summary_type": summary_type, "window_end": end, "source_recorded_at": recorded},
        "by_app": "talos",
    }


def item_of_row(row: dict) -> dict:
    return mopple_item(row["id"], row["kind"], row["title"], row["text"], row["scope"],
                       row["started_at"], row["ended_at"], row["recorded_at"])


def slug(value: str, limit: int = 48) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "-", value or "").strip("-").lower()[:limit].strip("-")
    return text or "entry"


def default_id(label: str, started_at: str) -> str:
    stamp = datetime.fromisoformat(started_at).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{slug(label)}-{stamp}"


def _digest(item: dict) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=True).encode("utf-8")).hexdigest()[:16]


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(temp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def read_export(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    rows = []
    for line in text.splitlines():
        if line.strip():
            row = json.loads(line)
            if isinstance(row, dict) and tuple(sorted(row)) == tuple(sorted(EXPORT_FIELDS)):
                rows.append(row)
    return rows


def encode_export(rows: list[dict]) -> bytes:
    return "".join(json.dumps({k: row[k] for k in EXPORT_FIELDS}, ensure_ascii=False) + "\n" for row in rows).encode("utf-8")


def minutes_text(summary: str, decisions: str, questions: str) -> str:
    """Summary prose plus decisions and open questions, as the importer projects them (never actions or names)."""
    sections = [summary.strip()]
    for heading, raw in (("Decisions", decisions), ("Open questions", questions)):
        values = json.loads(raw)
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            raise ValueError("Expected a list of summary statements.")
        statements = [v.strip() for v in values if v.strip()]
        if statements:
            sections.append(f"## {heading}\n" + "\n".join(f"- {v}" for v in statements))
    return "\n\n".join(sections)


# ------------------------------------------------------------------------------------------------ client
class FamKnowClient:
    """The family's knowledge client (``hoard_link.fam_know``) speaking as ``talos``.

    Every engine inside Talos configures its own vendored ``hoard_link`` copy with its own identity, so the
    publisher loads a private instance of the same vendored package and configures it as ``talos`` with the
    runtime's token. Its outbox (``mopple-outbox.jsonl``) lives in the runtime data folder.
    """

    PACKAGE = "talos_hoard._knowledge_link"

    def __init__(self, data_dir: Path, *, app_id: str = "talos", source: Optional[Path] = None):
        self.data_dir = Path(data_dir)
        self.app_id = app_id
        self.source = Path(source) if source else Path(__file__).resolve().parent.parent / "echo" / "hoard_link"
        self._modules = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._modules is None:
                package = sys.modules.get(self.PACKAGE)
                if package is None:
                    spec = importlib.util.spec_from_file_location(
                        self.PACKAGE, self.source / "__init__.py", submodule_search_locations=[str(self.source)])
                    package = importlib.util.module_from_spec(spec)
                    sys.modules[self.PACKAGE] = package
                    try:
                        spec.loader.exec_module(package)
                    except BaseException:
                        sys.modules.pop(self.PACKAGE, None)
                        raise
                family = importlib.import_module(self.PACKAGE + ".family")
                fam_know = importlib.import_module(self.PACKAGE + ".fam_know")
                family.configure(self.app_id, str(self.data_dir), token_file=str(self.data_dir / "mcp-token"))
                self._modules = (family, fam_know)
            return self._modules

    def related(self):
        """The same private package's ``fam_related`` («Related across the family»), so Talos asks as ``talos``."""
        self._load()
        return importlib.import_module(self.PACKAGE + ".fam_related")

    def open_links(self):
        """The same private package's ``fam_open`` («Enlaces de la familia»), so Talos resolves and opens as ``talos``."""
        self._load()
        return importlib.import_module(self.PACKAGE + ".fam_open")

    def gestures(self):
        """The same private package's ``fam_gestures`` (Space, Ctrl K, the tray), so the pages speak as ``talos``."""
        self._load()
        return importlib.import_module(self.PACKAGE + ".fam_gestures")

    def compress(self, app) -> bool:
        """Send the text of ``app`` compressed to another machine (``fast`` of the same package, where it has it)."""
        self._load()
        if importlib.util.find_spec(self.PACKAGE + ".fast") is None:
            return False
        return importlib.import_module(self.PACKAGE + ".fast").install(app)

    def remember(self, item: dict, key: str) -> dict:
        return self._load()[1].remember(item, idempotency_key=key, timeout_s=PUSH_TIMEOUT_S)

    def silence(self, uri: str, key: str) -> dict:
        return self._load()[1].silence(uri, idempotency_key=key, timeout_s=PUSH_TIMEOUT_S)

    def restore(self, uri: str, key: str) -> dict:
        return self._load()[1].restore(uri, idempotency_key=key, timeout_s=PUSH_TIMEOUT_S)

    def replay(self) -> dict:
        return self._load()[1].replay(timeout_s=PUSH_TIMEOUT_S)

    def outbox(self) -> dict:
        path = self.data_dir / "mopple-outbox.jsonl"
        if not path.exists():
            return {"pending": 0, "refused": 0}
        fam_know = self._load()[1]
        rows = fam_know._pending(fam_know._client())
        refused = sum(1 for row in rows if row.get("refused"))
        return {"pending": len(rows) - refused, "refused": refused}

    def pending_uris(self) -> set:
        """The item uris whose ``remember`` still waits in the outbox (not refused)."""
        if not (self.data_dir / "mopple-outbox.jsonl").exists():
            return set()
        fam_know = self._load()[1]
        uris = set()
        for row in fam_know._pending(fam_know._client()):
            item = (row.get("arguments") or {}).get("item")
            if row.get("operation") == "remember" and not row.get("refused") and isinstance(item, dict):
                uris.add(item.get("uri"))
        return uris


# ------------------------------------------------------------------------------------------------ publisher
class KnowledgePublisher:
    def __init__(self, data_dir: Path, export_dir: Path, *, mode: str = "off", audio_dir: Optional[Path] = None,
                 client: Any = None, on_change: Optional[Callable[[], None]] = None, clock: Callable[[], float] = time.time):
        self.data_dir = Path(data_dir)
        self.export_path = Path(export_dir) / EXPORT_NAME
        self.state_path = self.data_dir / STATE_NAME
        self.audio_dir = Path(audio_dir) if audio_dir else None
        self.mode = mode if mode in MODES else "off"
        self.client = client if client is not None else FamKnowClient(self.data_dir)
        self.on_change = on_change
        self.clock = clock
        self._lock = threading.RLock()

    # -- state
    def _state(self) -> dict:
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            state = {}
        state.setdefault("push_since", None)
        state.setdefault("pushed", {})
        state.setdefault("silenced", [])
        state.setdefault("refused", {})
        state.setdefault("last_error", "")
        return state

    def _save_state(self, state: dict) -> None:
        _write_atomic(self.state_path, json.dumps(state, indent=1, ensure_ascii=True).encode("utf-8"))

    def set_mode(self, mode: str) -> dict:
        if mode not in MODES:
            raise KnowledgeError("bad_mode", f"publish must be one of {', '.join(MODES)}.")
        with self._lock:
            previous, self.mode = self.mode, mode
            if mode == "push" and previous != "push":
                state = self._state()
                state["push_since"] = self.clock()  # minutes finished before this moment stay with the importer
                self._save_state(state)
            if self.on_change is not None:
                self.on_change()
        return self.status()

    # -- status
    def status(self) -> dict:
        block = {"publish": self.mode, "published": 0, "pending": 0, "refused": 0, "last_error": ""}
        try:
            with self._lock:
                state = self._state()
                block["published"] = len(read_export(self.export_path)) + sum(
                    1 for uri in state["pushed"] if uri.startswith("hoard://talos/digest/meeting-"))
                block["refused"] = len(state["refused"])
                block["last_error"] = state["last_error"]
            if self.mode == "push" or (self.data_dir / "mopple-outbox.jsonl").exists():
                outbox = self.client.outbox()
                block["pending"] = outbox["pending"]
                block["refused"] += outbox["refused"]
        except Exception as exc:  # noqa: BLE001 - a health block never fails the health check
            block["last_error"] = f"{type(exc).__name__}: {exc}"[:300]
        return block

    def _pending_uris(self) -> set:
        """Uris still waiting in the family outbox; empty when nothing was ever queued or the client cannot say."""
        if not (self.data_dir / "mopple-outbox.jsonl").exists():
            return set()
        lister = getattr(self.client, "pending_uris", None)
        try:
            return set(lister()) if callable(lister) else set()
        except Exception:  # noqa: BLE001 - a status read never fails because of the outbox
            return set()

    def _delivery(self, uri: str, state: dict, pending: set) -> str:
        """How far a published uri travelled: ``refused``, ``queued`` (in the outbox), ``sent`` or ``file`` (export only)."""
        if uri in state["refused"]:
            return "refused"
        if uri in state["pushed"]:
            return "queued" if uri in pending else "sent"
        return "file"

    def entries(self) -> list[dict]:
        """What is published, without the text, each with its delivery ``status``."""
        with self._lock:
            state, pending = self._state(), self._pending_uris()
            out = []
            for r in read_export(self.export_path):
                uri = uri_of(r["kind"], r["id"])
                out.append({"id": r["id"], "kind": r["kind"], "title": r["title"], "uri": uri, "scope": r["scope"],
                            "started_at": r["started_at"], "ended_at": r["ended_at"], "recorded_at": r["recorded_at"],
                            "status": self._delivery(uri, state, pending)})
            return out

    def _meeting(self, session_id: str) -> Optional[tuple]:
        """``(title, started_at, created_at)`` of a session whose minutes are final, read-only; ``None`` otherwise."""
        database = self.audio_dir / AUDIO_DB_NAME if self.audio_dir else None
        if database is None or not database.is_file():
            return None
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            return db.execute("SELECT s.title, s.started_at, m.created_at " + ELIGIBLE_MINUTES + " AND s.id = ?",
                              (session_id,)).fetchone()

    def minutes_entries(self) -> list[dict]:
        """Meeting minutes that push mode sent (or queued, or got refused), with the meeting title; no minutes text."""
        with self._lock:
            state, pending = self._state(), self._pending_uris()
            prefix = "hoard://talos/digest/meeting-"
            uris = [u for u in [*state["pushed"], *state["refused"]] if u.startswith(prefix)]
            out = []
            for uri in dict.fromkeys(uris):
                session_id = uri[len(prefix):]
                try:
                    meeting = self._meeting(session_id)
                except sqlite3.Error:
                    meeting = None
                started = None
                if meeting is not None:
                    try:
                        started = utc_iso(meeting[1])
                    except KnowledgeError:
                        started = None
                out.append({"id": session_id, "kind": "meeting_minutes", "uri": uri,
                            "title": (meeting[0] or "").strip() if meeting else "", "started_at": started,
                            "status": self._delivery(uri, state, pending)})
            return out

    def minutes_state(self, session_id: str) -> dict:
        """Whether the minutes of one meeting leave Talos and how.

        ``state`` is ``not_final`` (no final minutes), ``off`` (publishing off), ``importer`` (Mopple's importer reads
        them from the audio database: file mode, or minutes finished before push was turned on), ``waiting`` (push:
        sent on the next tick), ``sent``, ``queued`` (in the outbox) or ``refused``. ``scope`` is where they are filed
        (the session's sphere and project); Mopple's importer files the minutes it reads under that same scope, so both
        routes end in the same place.
        """
        if not isinstance(session_id, str) or not ID_RE.fullmatch(session_id):
            raise KnowledgeError("bad_id", "id is not a valid session id.")
        uri = uri_of("meeting_minutes", session_id)
        out = {"session_id": session_id, "uri": uri, "publish": self.mode, "final": False, "state": "not_final", "reason": "",
               "scope": None}
        try:
            meeting = self._meeting(session_id)
        except sqlite3.Error as exc:
            raise KnowledgeError("audio_unreadable", f"The audio database cannot be read: {type(exc).__name__}.", 503) from None
        if meeting is None:
            return out
        out["final"] = True
        out["scope"] = self._scope_of(session_id)
        if self.mode == "off":
            out["state"] = "off"
            return out
        if self.mode == "file":
            out["state"] = "importer"
            return out
        with self._lock:
            state = self._state()
            since = state["push_since"]
            if since is not None and float(meeting[2]) < float(since):
                out["state"] = "importer"
            elif uri in state["refused"]:
                out["state"], out["reason"] = "refused", state["refused"][uri]
            elif uri in state["pushed"]:
                out["state"] = "queued" if uri in self._pending_uris() else "sent"
            else:
                out["state"] = "waiting"
        return out

    # -- «Related across the family»
    def related_scope(self, uri: Any) -> dict:
        """The memory scope in which to ask what other apps know about one of Talos's own items, as Talos files it.

        * meeting minutes (``hoard://talos/digest/meeting-<session>``): the session's sphere and project (personal and
          none unless the session names them), as ``sync_minutes`` files them, and only for final minutes (a finished session with a written summary) that are not
          private (a session tagged ``privado``, ``privada`` or ``private``);
        * a published work-session summary or procedure: the scope it was published with (sphere and project).

        Raises :class:`KnowledgeError`: ``bad_uri`` (400), ``private`` (403), ``not_published`` (404), ``not_final``
        (409), ``audio_unreadable`` (503). Reads the audio database read-only; nothing is sent anywhere."""
        uri = str(uri or "").strip()
        prefix = "hoard://talos/"
        if uri.startswith(prefix + "digest/meeting-"):
            session_id = uri[len(prefix + "digest/meeting-"):]
            if not ID_RE.fullmatch(session_id):
                raise KnowledgeError("bad_uri", "The minutes uri does not name a valid session.")
            found = self._minutes_row(session_id)
            if found is None:
                raise KnowledgeError("not_final", "These minutes are not final: nothing is asked about them.", 409)
            if found["private"]:
                raise KnowledgeError("private", "This meeting is marked private: nothing is asked about it.", 403)
            return found["scope"]
        if uri.startswith(prefix + "digest/session-") or uri.startswith(prefix + "procedure/procedure-"):
            with self._lock:
                rows = read_export(self.export_path)
            for row in rows:
                if row["kind"] in EXPORT_KINDS and uri_of(row["kind"], row["id"]) == uri:
                    scope = row["scope"]
                    return make_scope(scope.get("sphere"), scope.get("project"), scope.get("world"))
            raise KnowledgeError("not_published", "Only a published summary or procedure has a scope to ask in.", 404)
        raise KnowledgeError("bad_uri", "uri must name Talos's own minutes, summary or procedure.")

    def _scope_of(self, session_id: str) -> dict:
        """The scope a session's minutes are filed under (read-only); the personal sphere when it cannot be read."""
        database = self.audio_dir / AUDIO_DB_NAME if self.audio_dir else None
        row = None
        if database is not None and database.is_file():
            try:
                with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
                    db.execute("PRAGMA query_only=ON")
                    row = db.execute(f"SELECT {_scope_columns(db)} FROM sessions AS s WHERE s.id = ?", (session_id,)).fetchone()
            except sqlite3.Error:
                row = None
        return session_scope(*row) if row else make_scope("personal")

    def _minutes_row(self, session_id: str) -> Optional[dict]:
        """``{"private": bool, "scope": dict}`` for a session whose minutes are final, read-only; ``None`` otherwise."""
        database = self.audio_dir / AUDIO_DB_NAME if self.audio_dir else None
        if database is None or not database.is_file():
            return None
        try:
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("PRAGMA query_only=ON")
                row = db.execute(
                    f"SELECT s.tags, {_scope_columns(db)} FROM minutes AS m JOIN sessions AS s ON s.id = m.session_id WHERE s.id = ?"
                    " AND s.status = 'done' AND s.ended_at IS NOT NULL"
                    " AND length(trim(m.summary, char(9, 10, 13, 32))) > 0", (session_id,)).fetchone()
        except sqlite3.Error as exc:
            raise KnowledgeError("audio_unreadable", f"The audio database cannot be read: {type(exc).__name__}.", 503) from None
        if row is None:
            return None
        return {"private": is_private_tags(row[0]), "scope": session_scope(row[1], row[2])}

    # -- publish / unpublish
    def publish(self, row: dict) -> dict:
        if self.mode == "off":
            raise KnowledgeError("knowledge_publish_off",
                                 'Publishing to the central memory is off. Set knowledge.publish to "file" or "push" in Talos.', 409)
        row = export_row(**row)
        uri = uri_of(row["kind"], row["id"])
        with self._lock:
            rows = read_export(self.export_path)
            index = next((i for i, r in enumerate(rows) if r["kind"] == row["kind"] and r["id"] == row["id"]), None)
            if index is None:
                if len(rows) >= MAX_ENTRIES:
                    raise KnowledgeError("export_full", f"{EXPORT_NAME} already holds {MAX_ENTRIES} entries; unpublish some first.", 409)
                updated = [*rows, row]
            else:
                previous = rows[index]
                if all(previous[k] == row[k] for k in EXPORT_FIELDS if k != "recorded_at"):
                    row = previous  # same content: keep the first recording time, so nothing is rewritten or resent
                updated = [*rows[:index], row, *rows[index + 1:]]
            data = encode_export(updated)
            if len(data) > MAX_EXPORT_BYTES:
                raise KnowledgeError("export_full", f"{EXPORT_NAME} would exceed {MAX_EXPORT_BYTES // (1024 * 1024)} MiB; unpublish some first.", 409)
            changed = updated != rows
            if changed:
                _write_atomic(self.export_path, data)
            push = self._push(item_of_row(row)) if self.mode == "push" else None
        return {"ok": True, "id": row["id"], "kind": row["kind"], "uri": uri, "publish": self.mode,
                "changed": changed, "file": str(self.export_path), "push": push}

    def unpublish(self, kind: str, source_id: str) -> dict:
        if kind not in EXPORT_KINDS:
            raise KnowledgeError("bad_kind", f"kind must be one of {', '.join(EXPORT_KINDS)}.")
        if not isinstance(source_id, str) or not ID_RE.fullmatch(source_id):
            raise KnowledgeError("bad_id", "id is not a valid published id.")
        uri = uri_of(kind, source_id)
        with self._lock:
            rows = read_export(self.export_path)
            kept = [r for r in rows if not (r["kind"] == kind and r["id"] == source_id)]
            removed = len(kept) != len(rows)
            if removed:
                _write_atomic(self.export_path, encode_export(kept))
            state = self._state()
            push = None
            if self.mode == "push" and uri in state["pushed"]:
                push = self._retract(uri, state)
            elif uri in state["refused"]:  # it never reached the central memory: there is nothing to silence there
                state["refused"].pop(uri)
                if not state["refused"]:
                    state["last_error"] = ""
                self._save_state(state)
        return {"ok": True, "id": source_id, "kind": kind, "uri": uri, "removed": removed, "push": push,
                "note": None if push else "Removed from the export. Mopple's importer only adds entries: an item it already "
                                          "imported stays there until it is silenced in Mopple."}

    def _record(self, state: dict, uri: str, response: dict, digest: Optional[str]) -> dict:
        if response.get("ok"):
            state["refused"].pop(uri, None)
            if digest is not None:
                state["pushed"][uri] = digest
            if not state["refused"]:
                state["last_error"] = ""  # nothing is refused any more: the last error is history
            outcome = {"status": "sent"}
        elif response.get("queued"):
            state["refused"].pop(uri, None)
            if digest is not None:
                state["pushed"][uri] = digest
            outcome = {"status": "queued", "reason": response.get("kind") or "unavailable"}
        else:
            reason = str(response.get("error") or response.get("kind") or "refused")[:300]
            state["refused"][uri] = reason
            state["last_error"] = reason
            outcome = {"status": "refused", "reason": reason}
        self._save_state(state)
        return outcome

    def _push(self, item: dict) -> dict:
        state = self._state()
        uri, digest = item["uri"], _digest(item)
        if state["pushed"].get(uri) == digest and uri not in state["refused"] and uri not in state["silenced"]:
            return {"status": "unchanged"}
        try:
            response = self.client.remember(item, f"talos/knowledge/v1/{uri}/{digest}")
        except Exception as exc:  # noqa: BLE001 - the client never raises; a broken client is reported, not fatal
            response = {"ok": False, "kind": "client_error", "error": f"{type(exc).__name__}: {exc}"}
        outcome = self._record(state, uri, response, digest)
        if outcome["status"] != "refused" and uri in state["silenced"]:
            restored = self.client.restore(uri, f"talos/knowledge/v1/{uri}/restore/{int(self.clock())}")
            if restored.get("ok") or restored.get("queued"):
                state["silenced"].remove(uri)
                self._save_state(state)
        return outcome

    def _retract(self, uri: str, state: dict) -> dict:
        try:
            response = self.client.silence(uri, f"talos/knowledge/v1/{uri}/silence/{int(self.clock())}")
        except Exception as exc:  # noqa: BLE001
            response = {"ok": False, "kind": "client_error", "error": f"{type(exc).__name__}: {exc}"}
        outcome = self._record(state, uri, response, None)
        if outcome["status"] != "refused":
            state["pushed"].pop(uri, None)  # a refused silence keeps the uri, so withdrawing again retries it
            if uri not in state["silenced"]:
                state["silenced"].append(uri)
            self._save_state(state)
        return outcome

    # -- push mode: finished minutes and the outbox
    def sync_minutes(self) -> dict:
        """Send the meeting minutes that became final since push was turned on. Only ids and counts are reported."""
        counts = {"seen": 0, "sent": 0, "queued": 0, "refused": 0, "unchanged": 0}
        database = self.audio_dir / AUDIO_DB_NAME if self.audio_dir else None
        if self.mode != "push" or database is None or not database.is_file():
            return counts
        with self._lock:
            since = self._state()["push_since"] or self.clock()
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("PRAGMA query_only=ON")
                rows = db.execute(
                    "SELECT m.session_id, s.title, s.started_at, s.ended_at, m.created_at, m.summary, m.decisions,"
                    f" m.open_questions, {_scope_columns(db)} " + ELIGIBLE_MINUTES + " AND m.created_at >= ? ORDER BY m.created_at",
                    (since,)).fetchall()
            for session_id, title, start, end, recorded, summary, decisions, questions, sphere, project in rows:
                counts["seen"] += 1
                try:
                    if not ID_RE.fullmatch(str(session_id)):
                        raise ValueError
                    start_iso, end_iso = utc_iso(start), utc_iso(end)
                    if datetime.fromisoformat(end_iso) <= datetime.fromisoformat(start_iso):
                        raise ValueError
                    item = mopple_item(session_id, "meeting_minutes", (title or "").strip() or "Meeting minutes",
                                       minutes_text(summary, decisions, questions), session_scope(sphere, project),
                                       start_iso, end_iso, utc_iso(recorded))
                except (KnowledgeError, ValueError, TypeError):
                    counts["refused"] += 1
                    continue
                outcome = self._push(item)
                counts[{"sent": "sent", "queued": "queued", "refused": "refused"}.get(outcome["status"], "unchanged")] += 1
        return counts

    def sync_refused(self) -> dict:
        """Send again the published summaries and procedures the central memory refused (a wrong token, a hub that did
        not know Talos yet...). Finished minutes are retried by ``sync_minutes``; withdrawn entries are not here."""
        counts = {"seen": 0, "sent": 0, "queued": 0, "refused": 0, "unchanged": 0}
        if self.mode != "push":
            return counts
        with self._lock:
            refused = self._state()["refused"]
            if not refused:
                return counts
            for row in read_export(self.export_path):
                if uri_of(row["kind"], row["id"]) not in refused:
                    continue
                counts["seen"] += 1
                outcome = self._push(item_of_row(row))
                counts[outcome["status"]] += 1
        return counts

    def tick(self) -> dict:
        if self.mode != "push":
            return {"publish": self.mode}
        replay = self.client.replay()
        if not replay.get("ok") and replay.get("kind") not in (None, "hub_down", "app_down", "app_missing", "tool_missing", "timeout"):
            with self._lock:
                state = self._state()
                state["last_error"] = str(replay.get("error") or replay.get("kind"))[:300]
                self._save_state(state)
        return {"publish": self.mode, "replay": {k: replay.get(k) for k in ("ok", "sent", "pending", "kind")},
                "minutes": self.sync_minutes(), "refused": self.sync_refused()}


def export_dir_for(runtime_dir: Path, audio_dir: Optional[Path]) -> Path:
    """The folder Mopple's importer reads: the one holding ``activity/data/audio/scribe-hoard.db``."""
    override = os.environ.get("TALOS_KNOWLEDGE_DIR")
    if override:
        return Path(override)
    if audio_dir is not None:
        audio_dir = Path(audio_dir)
        if tuple(p.lower() for p in audio_dir.parts[-3:]) == ("activity", "data", "audio"):
            return audio_dir.parents[2]
    return Path(runtime_dir)


# ------------------------------------------------------------------------------------------------ tool catalogue
_SCOPE_PROPS = {
    "sphere": {"type": "string", "enum": list(SPHERES), "default": "work", "description": "Memory sphere the entry belongs to."},
    "world": {"type": "string", "description": "Optional world (e.g. a fiction setting)."},
    "id": {"type": "string", "description": "Stable id. Default: derived from the title or project and the start time. Publishing the same id again replaces the entry."},
}
_WRITE = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}

TOOLS = [
    {"name": "knowledge_status",
     "description": "What Talos publishes to the family's central memory: the knowledge.publish setting (off, file, push), the published "
                    "entries (no text), and pending or refused sends. Read-only.",
     "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "summary_publish",
     "description": "Publish a curated work-session summary to the central memory (only when the user asked to). Give `text` (the curated "
                    "summary) with `start` and `end`, or `day` to publish that day's stored 'Write my day' narrative. Needs knowledge.publish "
                    "set to file or push; refused while it is off. Never send transcripts or raw activity.",
     "annotations": _WRITE,
     "inputSchema": {"type": "object", "required": ["project", "title"], "properties": {
         "project": {"type": "string", "description": "Project the session belongs to (required)."},
         "title": {"type": "string"}, "text": {"type": "string", "description": "Curated summary (max 20000 characters)."},
         "start": {"type": "string", "description": "Window start, ISO 8601 (local time when no offset) or epoch seconds."},
         "end": {"type": "string", "description": "Window end."},
         "day": {"type": "string", "description": "Publish the stored 'Write my day' narrative of this day (YYYY-MM-DD) instead of `text`."},
         **_SCOPE_PROPS}}},
    {"name": "summary_unpublish",
     "description": "Withdraw a published work-session summary from the export (and, in push mode, silence it in the central memory).",
     "annotations": {**_WRITE, "destructiveHint": True},
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}},
    {"name": "procedure_publish",
     "description": "Publish a reusable procedure to the central memory (only when the user asked to). Without `text`, Talos builds the "
                    "procedure draft for the `start`-`end` window from its activity (Activity module on) and publishes its Markdown. Needs "
                    "knowledge.publish set to file or push.",
     "annotations": _WRITE,
     "inputSchema": {"type": "object", "required": ["title", "start", "end"], "properties": {
         "title": {"type": "string"}, "text": {"type": "string", "description": "Verified procedure text. Omit to use the draft."},
         "start": {"type": "string"}, "end": {"type": "string"},
         "locale": {"type": "string", "enum": ["es", "en"], "default": "es"},
         "project": {"type": "string", "description": "Optional project."}, **_SCOPE_PROPS}}},
    {"name": "procedure_unpublish",
     "description": "Withdraw a published procedure from the export (and, in push mode, silence it in the central memory).",
     "annotations": {**_WRITE, "destructiveHint": True},
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}},
]
TOOL_NAMES = frozenset(t["name"] for t in TOOLS)
