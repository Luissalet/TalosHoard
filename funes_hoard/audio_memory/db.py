"""SQLite connection (WAL, FTS5) and ordered schema migrations."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

MIN_SQLITE = (3, 35, 0)

MIGRATIONS: list[str] = [
    # 1: sessions, segments, FTS over segments (+ title), settings
    """
    CREATE TABLE sessions (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL DEFAULT '',
      kind TEXT NOT NULL DEFAULT 'other' CHECK (kind IN ('meeting', 'interview', 'note', 'other')),
      status TEXT NOT NULL DEFAULT 'recording' CHECK (status IN ('recording', 'processing', 'done', 'failed')),
      started_at REAL NOT NULL,
      ended_at REAL,
      source_system INTEGER NOT NULL DEFAULT 0,
      source_mic INTEGER NOT NULL DEFAULT 1,
      language TEXT NOT NULL DEFAULT 'auto',
      audio_path TEXT NOT NULL DEFAULT '',
      duration_s REAL NOT NULL DEFAULT 0,
      notes TEXT NOT NULL DEFAULT '',
      tags TEXT NOT NULL DEFAULT '[]',
      error TEXT NOT NULL DEFAULT '',
      origin TEXT NOT NULL DEFAULT 'recording'
    );
    CREATE INDEX sessions_started ON sessions(started_at);
    CREATE INDEX sessions_kind ON sessions(kind, started_at);
    CREATE TABLE segments (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
      start_s REAL NOT NULL,
      end_s REAL NOT NULL,
      speaker TEXT NOT NULL DEFAULT 'S1',
      text TEXT NOT NULL,
      confidence REAL NOT NULL DEFAULT 0,
      live INTEGER NOT NULL DEFAULT 0,
      words TEXT
    );
    CREATE INDEX segments_session ON segments(session_id, start_s);
    CREATE VIRTUAL TABLE segments_fts USING fts5(
      text, title, session_id UNINDEXED, segment_id UNINDEXED,
      tokenize = 'unicode61 remove_diacritics 2'
    );
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
    # 2: per-session transcription statistics (silence gate, dropped hallucinations)
    """
    ALTER TABLE sessions ADD COLUMN stats TEXT NOT NULL DEFAULT '{}';
    """,
    # 3: meeting minutes (summary, decisions, action items with evidence, open questions), one per session
    """
    CREATE TABLE minutes (
      session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
      summary TEXT NOT NULL DEFAULT '',
      decisions TEXT NOT NULL DEFAULT '[]',
      action_items TEXT NOT NULL DEFAULT '[]',
      open_questions TEXT NOT NULL DEFAULT '[]',
      participants TEXT NOT NULL DEFAULT '[]',
      model TEXT NOT NULL DEFAULT '',
      created_at REAL NOT NULL,
      stats TEXT NOT NULL DEFAULT '{}'
    );
    """,
    # 4: chapters of a meeting (start/title list proposed by the model and cleaned by plain code), one set per session
    """
    CREATE TABLE chapters (
      session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
      items TEXT NOT NULL DEFAULT '[]',
      model TEXT NOT NULL DEFAULT '',
      created_at REAL NOT NULL,
      stats TEXT NOT NULL DEFAULT '{}'
    );
    """,
    # 5: free external references (a deliverable or decision id of some engagement) tied to a requirement or decision found in a meeting
    """
    CREATE TABLE requirement_links (
      session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
      item_id TEXT NOT NULL,
      ref TEXT NOT NULL,
      ref_kind TEXT NOT NULL DEFAULT 'deliverable' CHECK (ref_kind IN ('deliverable', 'decision')),
      engagement TEXT NOT NULL DEFAULT '',
      created_at REAL NOT NULL,
      PRIMARY KEY (session_id, item_id, ref)
    );
    CREATE INDEX requirement_links_ref ON requirement_links(ref);
    """,
    # 6: where a session's minutes belong in the family's memory (sphere and optional project). Existing sessions keep
    # the personal sphere without a project, which is where every set of minutes went before this column existed.
    """
    ALTER TABLE sessions ADD COLUMN sphere TEXT NOT NULL DEFAULT 'personal' CHECK (sphere IN ('personal', 'work', 'freelance'));
    ALTER TABLE sessions ADD COLUMN project TEXT NOT NULL DEFAULT '';
    """,
    # 7: follow-up state for the items of completed meeting minutes.
    """
    CREATE TABLE minutes_follow_up (
      session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
      item_id TEXT NOT NULL,
      resolved_at REAL NOT NULL,
      PRIMARY KEY (session_id, item_id)
    );
    """,
    # 8: where each firm commitment of the minutes was delivered (deadline app, agenda) and the receipts of the
    # corrections other apps send back, so a repeated request is answered without applying it twice.
    """
    CREATE TABLE minutes_commitment_links (
      session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
      item_id TEXT NOT NULL,
      app TEXT NOT NULL,
      uri TEXT NOT NULL DEFAULT '',
      due TEXT NOT NULL DEFAULT '',
      state TEXT NOT NULL,
      request_id TEXT NOT NULL,
      detail TEXT NOT NULL DEFAULT '',
      updated_at REAL NOT NULL,
      PRIMARY KEY (session_id, item_id, app)
    );
    CREATE TABLE family_receipts (
      request_id TEXT PRIMARY KEY,
      session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
      fingerprint TEXT NOT NULL,
      response TEXT NOT NULL,
      created_at REAL NOT NULL
    );
    """,
    # 9: every version of the minutes (what each correction changed), where each version was filed, whether an item was
    # done or cancelled, and what was last sent to each app, so a date that returns to an earlier value is a new request.
    """
    CREATE TABLE minutes_revisions (
      session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
      revision INTEGER NOT NULL,
      reason TEXT NOT NULL,
      content TEXT NOT NULL,
      created_at REAL NOT NULL,
      PRIMARY KEY (session_id, revision)
    );
    CREATE TABLE minutes_archive (
      session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
      revision INTEGER NOT NULL,
      dossier_uri TEXT NOT NULL,
      document_uri TEXT NOT NULL,
      document_revision TEXT NOT NULL DEFAULT '',
      created_at REAL NOT NULL,
      PRIMARY KEY (session_id, revision)
    );
    ALTER TABLE minutes_follow_up ADD COLUMN outcome TEXT NOT NULL DEFAULT 'done';
    ALTER TABLE minutes_commitment_links ADD COLUMN sent TEXT NOT NULL DEFAULT '';
    ALTER TABLE sessions ADD COLUMN source_ref TEXT NOT NULL DEFAULT '';
    """,
    # 10: when somebody last corrected the transcript by hand (its words or who says them); 0 while it is as it was heard
    """
    ALTER TABLE sessions ADD COLUMN edited_at REAL NOT NULL DEFAULT 0;
    """,
]


def check_sqlite() -> None:
    version = tuple(int(p) for p in sqlite3.sqlite_version.split("."))
    if version < MIN_SQLITE:
        raise RuntimeError(f"SQLite {sqlite3.sqlite_version} is too old; need {'.'.join(map(str, MIN_SQLITE))}+.")
    probe = sqlite3.connect(":memory:")
    try:
        probe.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
    except sqlite3.OperationalError as error:  # pragma: no cover - depends on the build
        raise RuntimeError("This Python's SQLite has no FTS5 support; Scribe needs it.") from error
    finally:
        probe.close()


class Database:
    """One connection shared by every thread, guarded by a re-entrant lock.

    The app is the only writer; the MCP bridge never opens this file.
    """

    def __init__(self, path: Path):
        check_sqlite()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.migrate()

    def migrate(self) -> None:
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
            row = self.conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
            current = row["v"] or 0
            for index, sql in enumerate(MIGRATIONS, start=1):
                if index <= current:
                    continue
                script = f"BEGIN;\n{sql}\nINSERT INTO schema_version(version) VALUES ({index});\nCOMMIT;"
                try:
                    self.conn.executescript(script)
                except Exception:
                    if self.conn.in_transaction:
                        self.conn.execute("ROLLBACK")
                    raise

    def close(self) -> None:
        with self.lock:
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            self.conn.close()
