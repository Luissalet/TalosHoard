"""Sessions and segments in SQLite, with the FTS5 index kept in sync by hand."""

from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from datetime import datetime
from pathlib import Path

from funes_hoard.hoard_link.docs import textsearch

from .db import Database
from .merge import Labelled

KINDS = ("meeting", "interview", "note", "other")
#: the family memory's spheres a session's minutes can belong to; "personal" (no project) is the default and what every
#: session had before the field existed
SPHERES = ("personal", "work", "freelance")
DEFAULT_SPHERE = "personal"
MAX_PROJECT = 120
NO_SPEECH_NOTE = "(sin voz detectada)"
STATUSES = ("recording", "processing", "done", "failed")
#: a voice told apart from the others whose name nobody has said yet
VOICE_LABEL = re.compile(r"Voz \d+$")


def new_session_id(now: float | None = None) -> str:
    stamp = datetime.fromtimestamp(now or time.time()).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{secrets.token_hex(2)}"


def fts_query(raw: str) -> str:
    """Safe FTS5 MATCH expression (the family's `textsearch`): every content word quoted, stopwords dropped, words of 3+ letters match
    as prefixes of their stem, so «reuniones» also finds «reunión»."""
    return textsearch.fts_query(raw, mode="prefix")


def normalize_tags(tags) -> list[str]:
    seen: list[str] = []
    for tag in tags or []:
        clean = str(tag).strip().lower()[:40]
        if clean and clean not in seen:
            seen.append(clean)
    return seen[:30]


def clean_speaker(name) -> str:
    """The name of a voice as it is stored: one line, no «+» (it joins two voices in a quote)."""
    clean = " ".join(str(name or "").replace("+", " ").split())[:60]
    if not clean:
        raise ValueError("The voice needs a name.")
    return "yo" if clean.lower() == "yo" else clean


def session_row(row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "kind": row["kind"],
        "status": row["status"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "sources": {"system": bool(row["source_system"]), "mic": bool(row["source_mic"])},
        "language": row["language"],
        "audio_path": row["audio_path"],
        "duration_s": round(row["duration_s"], 2),
        "notes": row["notes"],
        "tags": json.loads(row["tags"] or "[]"),
        "error": row["error"],
        "origin": row["origin"],
        "stats": json.loads(row["stats"] or "{}"),
        "sphere": (row["sphere"] if "sphere" in row.keys() else "") or DEFAULT_SPHERE,
        "project": (row["project"] if "project" in row.keys() else "") or None,
        "edited_at": (row["edited_at"] if "edited_at" in row.keys() else 0) or None,
    }


def segment_row(row) -> dict:
    return {
        "id": row["id"],
        "session_id": row["session_id"],
        "start_s": row["start_s"],
        "end_s": row["end_s"],
        "speaker": row["speaker"],
        "text": row["text"],
        "confidence": row["confidence"],
        "live": bool(row["live"]),
    }


class SessionStore:
    def __init__(self, db: Database, sessions_dir: Path):
        self.db = db
        self.sessions_dir = sessions_dir

    # ---------- sessions ----------
    def create(self, title: str, kind: str, mic: bool, system: bool, language: str, origin: str = "recording", status: str = "recording", started_at: float | None = None) -> dict:
        started = started_at or time.time()
        session_id = new_session_id(started)
        title = title.strip() or self.default_title(kind, started)
        with self.db.lock:
            self.db.conn.execute(
                "INSERT INTO sessions(id, title, kind, status, started_at, source_system, source_mic, language, origin) VALUES (?,?,?,?,?,?,?,?,?)",
                (session_id, title, kind if kind in KINDS else "other", status, started, int(system), int(mic), language, origin),
            )
        (self.sessions_dir / session_id).mkdir(parents=True, exist_ok=True)
        return self.get(session_id)

    @staticmethod
    def default_title(kind: str, started: float) -> str:
        names = {"meeting": "Reunión", "interview": "Entrevista", "note": "Nota de voz", "other": "Sesión"}
        return f"{names.get(kind, 'Sesión')} {datetime.fromtimestamp(started).strftime('%d/%m %H:%M')}"

    def session_dir(self, session_id: str) -> Path:
        return self.sessions_dir / session_id

    def get(self, session_id: str) -> dict | None:
        with self.db.lock:
            row = self.db.conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return session_row(row) if row else None

    def update(self, session_id: str, **fields) -> dict | None:
        allowed = {"title", "kind", "status", "ended_at", "audio_path", "duration_s", "notes", "tags", "error", "language", "stats",
                   "sphere", "project"}
        data = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if "sphere" in data and data["sphere"] not in SPHERES:
            raise ValueError(f"sphere must be one of {', '.join(SPHERES)}.")
        if "project" in data:
            project = " ".join(str(data["project"]).split())
            if len(project) > MAX_PROJECT:
                raise ValueError(f"project must be at most {MAX_PROJECT} characters.")
            data["project"] = project  # "" clears it
        if "stats" in data and not isinstance(data["stats"], str):
            data["stats"] = json.dumps(data["stats"])
        if "tags" in data:
            data["tags"] = json.dumps(normalize_tags(data["tags"]))
        if "title" in data:
            data["title"] = data["title"].strip()[:200]
        if not data:
            return self.get(session_id)
        assignments = ", ".join(f"{key} = ?" for key in data)
        with self.db.lock:
            self.db.conn.execute(f"UPDATE sessions SET {assignments} WHERE id = ?", (*data.values(), session_id))
            if "title" in data:
                self.db.conn.execute("UPDATE segments_fts SET title = ? WHERE session_id = ?", (data["title"], session_id))
        return self.get(session_id)

    def change_tags(self, session_id: str, add=(), remove=()) -> dict | None:
        """Add and/or remove tags without replacing the list.

        The read and the write share one lock, so a tag someone else added in the meantime (the assistant, another
        window) survives instead of being overwritten by a stale copy of the list.
        """
        drop = set(normalize_tags(remove))
        with self.db.lock:
            row = self.db.conn.execute("SELECT tags FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row is None:
                return None
            kept = [t for t in json.loads(row["tags"] or "[]") if t not in drop]
            tags = normalize_tags(kept + list(add or []))
            self.db.conn.execute("UPDATE sessions SET tags = ? WHERE id = ?", (json.dumps(tags), session_id))
            return self.get(session_id)

    def append_notes(self, session_id: str, text: str) -> dict | None:
        current = self.get(session_id)
        if current is None:
            return None
        notes = (current["notes"] + "\n" if current["notes"] else "") + text.strip()
        return self.update(session_id, notes=notes[:20000])

    def append_notes_once(self, session_id: str, text: str) -> tuple[dict | None, bool]:
        """Append one agent note, or return the identical trailing note.

        The read and write share a lock so simultaneous MCP retries cannot both
        observe the old value and append the same block twice.
        """
        addition = text.strip()
        if not addition:
            raise ValueError("The note cannot be empty.")
        with self.db.lock:
            row = self.db.conn.execute("SELECT notes FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if row is None:
                return None, False
            current = row["notes"] or ""
            if current == addition or current.endswith("\n" + addition):
                return self.get(session_id), True
            notes = (current + "\n" if current else "") + addition
            if len(notes) > 20000:
                raise ValueError("The session notes would exceed 20000 characters.")
            self.db.conn.execute("UPDATE sessions SET notes = ? WHERE id = ?", (notes, session_id))
            return self.get(session_id), False

    def delete(self, session_id: str) -> bool:
        with self.db.lock:
            self.db.conn.execute("DELETE FROM segments_fts WHERE session_id = ?", (session_id,))
            cursor = self.db.conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        shutil.rmtree(self.session_dir(session_id), ignore_errors=True)
        return cursor.rowcount > 0

    def list(self, q: str = "", kind: str | None = None, tag: str | None = None, start: float | None = None, end: float | None = None, status: str | None = None, limit: int = 100, offset: int = 0) -> list[dict]:
        where, params = [], []
        if kind:
            where.append("kind = ?")
            params.append(kind)
        if status:
            where.append("status = ?")
            params.append(status)
        if start is not None:
            where.append("started_at >= ?")
            params.append(start)
        if end is not None:
            where.append("started_at <= ?")
            params.append(end)
        if tag:
            where.append("EXISTS (SELECT 1 FROM json_each(sessions.tags) WHERE value = ?)")
            params.append(tag.strip().lower())
        match = fts_query(q) if q else ""
        if match:
            where.append("(title LIKE ? OR id IN (SELECT DISTINCT session_id FROM segments_fts WHERE segments_fts MATCH ?))")
            params += [f"%{q.strip()}%", match]
        elif q:
            where.append("title LIKE ?")
            params.append(f"%{q.strip()}%")
        sql = "SELECT * FROM sessions" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY started_at DESC LIMIT ? OFFSET ?"
        with self.db.lock:
            rows = self.db.conn.execute(sql, (*params, limit, offset)).fetchall()
        return [session_row(r) for r in rows]

    def count(self) -> int:
        with self.db.lock:
            return self.db.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]

    def first_line(self, session_id: str) -> str:
        """First transcribed line, or the written note when a finished session has no speech."""
        with self.db.lock:
            row = self.db.conn.execute("SELECT text FROM segments WHERE session_id = ? ORDER BY start_s LIMIT 1", (session_id,)).fetchone()
            status = self.db.conn.execute("SELECT status FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if row:
            return row["text"][:160]
        return NO_SPEECH_NOTE if status and status["status"] == "done" else ""

    def tags(self) -> list[dict]:
        with self.db.lock:
            rows = self.db.conn.execute("SELECT value AS tag, COUNT(*) AS n FROM sessions, json_each(sessions.tags) GROUP BY value ORDER BY n DESC, value").fetchall()
        return [{"tag": r["tag"], "count": r["n"]} for r in rows]

    # ---------- segments ----------
    def add_segments(self, session_id: str, segments: list[Labelled], live: bool) -> list[dict]:
        session = self.get(session_id)
        if session is None:
            raise LookupError(f"Unknown session: {session_id}")
        stored: list[dict] = []
        with self.db.lock:
            for seg in segments:
                cursor = self.db.conn.execute(
                    "INSERT INTO segments(session_id, start_s, end_s, speaker, text, confidence, live, words) VALUES (?,?,?,?,?,?,?,?)",
                    (session_id, seg.start_s, seg.end_s, seg.speaker, seg.text, seg.confidence, int(live), json.dumps(seg.words) if seg.words else None),
                )
                segment_id = cursor.lastrowid
                self.db.conn.execute(
                    "INSERT INTO segments_fts(text, title, session_id, segment_id) VALUES (?,?,?,?)",
                    (seg.text, session["title"], session_id, segment_id),
                )
                stored.append({"id": segment_id, "session_id": session_id, "start_s": seg.start_s, "end_s": seg.end_s, "speaker": seg.speaker, "text": seg.text, "confidence": seg.confidence, "live": live})
        return stored

    def replace_segments(self, session_id: str, segments: list[Labelled]) -> list[dict]:
        """Final pass: drop every segment (live or not) and store the definitive ones."""
        with self.db.lock:
            self.db.conn.execute("BEGIN")
            try:
                self.db.conn.execute("DELETE FROM segments_fts WHERE session_id = ?", (session_id,))
                self.db.conn.execute("DELETE FROM segments WHERE session_id = ?", (session_id,))
                stored = self.add_segments(session_id, segments, live=False)
                self.db.conn.execute("COMMIT")
            except Exception:
                self.db.conn.execute("ROLLBACK")
                raise
        return stored

    def correct_segments(self, session_id: str, changes: list[dict]) -> list[dict]:
        """Correct what lines say or who says them: ``[{id, text?, speaker?}]``. An empty ``text`` takes the line out.
        All of them or none; returns the lines as they were, so a correction can be taken back."""
        before = []
        with self.db.lock:
            known = {s["id"]: s for s in self.segments(session_id)}
            missing = [c["id"] for c in changes if int(c["id"]) not in known]
            if missing:
                raise LookupError(f"This transcript has no line {missing[0]}.")
            self.db.conn.execute("SAVEPOINT correct_lines")
            try:
                for change in changes:
                    old = known[int(change["id"])]
                    text = " ".join(str(change["text"]).split()) if change.get("text") is not None else old["text"]
                    speaker = clean_speaker(change["speaker"]) if change.get("speaker") is not None else old["speaker"]
                    if text == old["text"] and speaker == old["speaker"]:
                        continue
                    before.append(old)
                    if not text:
                        self.db.conn.execute("DELETE FROM segments_fts WHERE segment_id = ?", (old["id"],))
                        self.db.conn.execute("DELETE FROM segments WHERE id = ?", (old["id"],))
                        continue
                    self.db.conn.execute("UPDATE segments SET text = ?, speaker = ?, words = CASE WHEN text = ? THEN words ELSE NULL END WHERE id = ?",
                                         (text, speaker, text, old["id"]))
                    self.db.conn.execute("UPDATE segments_fts SET text = ? WHERE segment_id = ?", (text, old["id"]))
                if before:
                    self.db.conn.execute("UPDATE sessions SET edited_at = ? WHERE id = ?", (time.time(), session_id))
                self.db.conn.execute("RELEASE correct_lines")
            except Exception:
                self.db.conn.execute("ROLLBACK TO correct_lines")
                self.db.conn.execute("RELEASE correct_lines")
                raise
        return before

    def restore_segment(self, session_id: str, line: dict) -> dict:
        """Put back a line that was taken out, with the number it had."""
        with self.db.lock:
            session = self.get(session_id)
            if session is None:
                raise LookupError(f"Unknown session: {session_id}")
            free = line.get("id") and self.db.conn.execute("SELECT 1 FROM segments WHERE id = ?", (int(line["id"]),)).fetchone() is None
            cursor = self.db.conn.execute(
                "INSERT INTO segments(id, session_id, start_s, end_s, speaker, text, confidence, live) VALUES (?,?,?,?,?,?,?,0)",
                (int(line["id"]) if free else None, session_id, float(line["start_s"]), float(line["end_s"]), clean_speaker(line.get("speaker") or "S1"),
                 " ".join(str(line["text"]).split()), float(line.get("confidence") or 1.0)))
            self.db.conn.execute("INSERT INTO segments_fts(text, title, session_id, segment_id) VALUES (?,?,?,?)",
                                 (line["text"], session["title"], session_id, cursor.lastrowid))
            self.db.conn.execute("UPDATE sessions SET edited_at = ? WHERE id = ?", (time.time(), session_id))
        return {**line, "id": cursor.lastrowid}

    def rename_speaker(self, session_id: str, speaker: str, name: str) -> int:
        """Give a voice its name in the whole transcript (and in the quotes of its minutes); returns the lines that changed."""
        name = clean_speaker(name)
        with self.db.lock:
            changed = self.db.conn.execute("UPDATE segments SET speaker = ? WHERE session_id = ? AND speaker = ?", (name, session_id, speaker)).rowcount
            if not changed:
                raise LookupError(f"Nobody called {speaker!r} speaks in this session.")
            self.db.conn.execute("UPDATE sessions SET edited_at = ? WHERE id = ?", (time.time(), session_id))
            row = self.db.conn.execute("SELECT summary, decisions, action_items, open_questions, participants FROM minutes WHERE session_id = ?", (session_id,)).fetchone()
            if row:
                items = json.loads(row["action_items"] or "[]")
                for item in items:
                    evidence = item.get("evidence") or {}
                    evidence["speaker"] = "+".join(name if part == speaker else part for part in str(evidence.get("speaker") or "").split("+"))
                said = {**dict(row), "action_items": json.dumps(items, ensure_ascii=False)}
                if VOICE_LABEL.match(speaker):       # «Voz 2» is also written in the words of the minutes
                    inside, words = json.dumps(name, ensure_ascii=False)[1:-1], re.compile(rf"\b{re.escape(speaker)}\b")
                    said = {key: words.sub(lambda _: name if key == "summary" else inside, value or "") for key, value in said.items()}
                self.db.conn.execute(f"UPDATE minutes SET {', '.join(f'{key} = ?' for key in said)} WHERE session_id = ?", (*said.values(), session_id))
        return changed

    def divide_segments(self, session_id: str, pieces: dict[int, list[dict]]) -> dict[int, list[int]]:
        """Say who says each line: ``{line: [{speaker, text, start_s, end_s}]}``. A line of several people becomes several,
        the first with its number; the quotes of the minutes follow. All of them or none; returns the lines each one became."""
        numbers: dict[int, list[int]] = {}
        with self.db.lock:
            session = self.get(session_id)
            if session is None:
                raise LookupError(f"Unknown session: {session_id}")
            lines = {s["id"]: s for s in self.segments(session_id)}
            self.db.conn.execute("SAVEPOINT divide_lines")
            try:
                for ident, parts in pieces.items():
                    line = lines[ident]
                    whole = len(parts) == 1
                    numbers[ident] = [ident]
                    for index, part in enumerate(parts):
                        start, end = (line["start_s"], line["end_s"]) if whole else (round(part["start_s"], 2), round(part["end_s"], 2))
                        text, speaker = line["text"] if whole else part["text"], clean_speaker(part["speaker"])
                        if index == 0:
                            self.db.conn.execute("UPDATE segments SET speaker = ?, text = ?, start_s = ?, end_s = ?, words = CASE WHEN ? THEN words ELSE NULL END WHERE id = ?",
                                                 (speaker, text, start, end, whole, ident))
                            if not whole:
                                self.db.conn.execute("UPDATE segments_fts SET text = ? WHERE segment_id = ?", (text, ident))
                        else:
                            numbers[ident].append(self.add_segments(session_id, [Labelled(start, end, speaker, text, line["confidence"])], live=False)[0]["id"])
                self.db.conn.execute("UPDATE sessions SET edited_at = ? WHERE id = ?", (time.time(), session_id))
                self._quotes_follow(session_id)
                self.db.conn.execute("RELEASE divide_lines")
            except Exception:
                self.db.conn.execute("ROLLBACK TO divide_lines")
                self.db.conn.execute("RELEASE divide_lines")
                raise
        return numbers

    def put_back(self, session_id: str, lines: list[dict]) -> None:
        """The transcript as it was, each line with its number."""
        with self.db.lock:
            self.db.conn.execute("SAVEPOINT put_back")
            try:
                self.db.conn.execute("DELETE FROM segments_fts WHERE session_id = ?", (session_id,))
                self.db.conn.execute("DELETE FROM segments WHERE session_id = ?", (session_id,))
                for line in lines:
                    self.restore_segment(session_id, line)
                    if line.get("words"):
                        self.db.conn.execute("UPDATE segments SET words = ? WHERE id = ?", (json.dumps(line["words"]), line["id"]))
                self._quotes_follow(session_id)
                self.db.conn.execute("RELEASE put_back")
            except Exception:
                self.db.conn.execute("ROLLBACK TO put_back")
                self.db.conn.execute("RELEASE put_back")
                raise

    def _quotes_follow(self, session_id: str) -> None:
        """Who said the quotes of the minutes, from the lines there are now."""
        row = self.db.conn.execute("SELECT action_items FROM minutes WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            return
        lines, items = self.segments(session_id), json.loads(row["action_items"] or "[]")
        for item in items:
            evidence = item.get("evidence") or {}
            quote, start = str(evidence.get("quote") or ""), float(evidence.get("start_s") or 0)
            line = next((s for s in lines if quote and quote in s["text"]), None) or next((s for s in reversed(lines) if s["start_s"] <= start + 0.5), None)
            if line is not None and evidence.get("speaker"):
                evidence["speaker"] = line["speaker"]
        self.db.conn.execute("UPDATE minutes SET action_items = ? WHERE session_id = ?", (json.dumps(items, ensure_ascii=False), session_id))

    def delete_segments(self, session_id: str, segment_ids: list[int]) -> int:
        """Remove the given segments of one session (and their search entries); returns how many were removed."""
        removed = 0
        with self.db.lock:
            for segment_id in segment_ids:
                self.db.conn.execute("DELETE FROM segments_fts WHERE segment_id = ?", (segment_id,))
                removed += self.db.conn.execute("DELETE FROM segments WHERE id = ? AND session_id = ?", (segment_id, session_id)).rowcount
        return removed

    def segments(self, session_id: str, from_s: float | None = None, to_s: float | None = None, limit: int | None = None) -> list[dict]:
        where, params = ["session_id = ?"], [session_id]
        if from_s is not None:
            where.append("start_s >= ?")
            params.append(from_s)
        if to_s is not None:
            where.append("start_s <= ?")
            params.append(to_s)
        sql = "SELECT * FROM segments WHERE " + " AND ".join(where) + " ORDER BY start_s, id"
        if limit:
            sql += f" LIMIT {int(limit)}"
        with self.db.lock:
            rows = self.db.conn.execute(sql, params).fetchall()
        return [segment_row(r) for r in rows]

    # ---------- search ----------
    def search(self, q: str, kind: str | None = None, start: float | None = None, end: float | None = None, limit: int = 60, session_id: str | None = None) -> dict:
        match = fts_query(q)
        if not match:
            return {"query": q, "total": 0, "sessions": []}
        where, params = ["segments_fts MATCH ?"], [match]
        if session_id:
            where.append("g.session_id = ?")
            params.append(session_id)
        if kind:
            where.append("s.kind = ?")
            params.append(kind)
        if start is not None:
            where.append("s.started_at >= ?")
            params.append(start)
        if end is not None:
            where.append("s.started_at <= ?")
            params.append(end)
        sql = f"""SELECT g.id, g.session_id, g.start_s, g.end_s, g.speaker, g.text,
                         s.title, s.kind, s.started_at, s.duration_s, s.status,
                         bm25(segments_fts, 1.0, 3.0) AS rank,
                         snippet(segments_fts, 0, '<mark>', '</mark>', '…', 14) AS snip
                  FROM segments_fts
                  JOIN segments g ON g.id = segments_fts.segment_id
                  JOIN sessions s ON s.id = g.session_id
                  WHERE {' AND '.join(where)}
                  ORDER BY rank LIMIT ?"""
        with self.db.lock:
            rows = self.db.conn.execute(sql, (*params, limit)).fetchall()
        grouped: dict[str, dict] = {}
        for row in rows:
            entry = grouped.setdefault(
                row["session_id"],
                {"session": {"id": row["session_id"], "title": row["title"], "kind": row["kind"], "started_at": row["started_at"], "duration_s": row["duration_s"], "status": row["status"]}, "hits": [], "best_rank": row["rank"]},
            )
            entry["hits"].append({"segment_id": row["id"], "start_s": row["start_s"], "end_s": row["end_s"], "speaker": row["speaker"], "snippet": re.sub(r"\s+", " ", row["snip"] or "").strip(), "text": row["text"]})
        sessions = sorted(grouped.values(), key=lambda e: e["best_rank"])
        for entry in sessions:
            entry["hits"].sort(key=lambda h: h["start_s"])
            entry.pop("best_rank")
        return {"query": q, "total": len(rows), "sessions": sessions}

    # ---------- storage ----------
    def storage_bytes(self) -> int:
        total = 0
        if self.sessions_dir.is_dir():
            for path in self.sessions_dir.rglob("*"):
                if path.is_file():
                    try:
                        total += path.stat().st_size
                    except OSError:
                        pass
        return total
