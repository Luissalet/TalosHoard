"""What Talos holds, shows and hands to the other apps of the family: recordings, minutes, kept copies, kept captures,
the day's story, investigations, incidents and watched sites.

Everything is read straight from each module's own database, read-only and only while a request is answered, so a module
that is off keeps its workers stopped and its things can still be found. Sessions tagged as private and copies marked as
sensitive are left out of the lists.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime
from pathlib import Path

from funes_hoard.audio_memory.chapters import render_chapters_md
from funes_hoard.audio_memory.export import hms, render_md, render_srt, render_txt
from funes_hoard.audio_memory.follow_up import with_ids
from funes_hoard.audio_memory.minutes import render_minutes_md
from funes_hoard.audio_memory.store import fts_query, segment_row, session_row
from funes_hoard.hoard_link import fam_materials as fm
from funes_hoard.hoard_link import ics

from . import moments

PRIVATE_TAGS = {"privado", "privada", "private"}
MAX_LINES = 1200
DATABASES = {"audio": "scribe-hoard.db", "clipboard": "echo-hoard.db", "screen": "argus-hoard.db", "activity": "funes.sqlite3",
             "services": "cassandra.db"}
WHO = {"yo": "Yo", "otros": "Otros", "S1": ""}


def _day(ts) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y") if ts else ""


def _when(ts) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M") if ts else ""


def _length(seconds) -> str:
    seconds = int(seconds or 0)
    if seconds < 60:
        return f"{seconds} s"
    hours, minutes = divmod(round(seconds / 60), 60)
    return (f"{hours} h {minutes} min" if minutes else f"{hours} h") if hours else f"{minutes} min"


def _rev(*parts) -> str:
    return "r-" + hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _csv(columns, rows) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return "\ufeff" + out.getvalue()


def _who(name: str) -> str:
    return WHO.get(name, name)


class Materials:
    def __init__(self, folders):
        """``folders`` gives the data folder of a module: ``folders("audio")``."""
        self.folders = folders
        self.kinds = {
            "recording": (self.recordings, self.recording_preview, self.recording_material),
            "minutes": (self.minutes, self.minutes_preview, self.minutes_material),
            "clip": (self.clips, self.clip_preview, self.clip_material),
            "selection": (self.selections, self.selection_preview, self.selection_material),
            "capture": (self.captures, self.capture_preview, self.capture_material),
            "day": (self.days, self.day_preview, self.day_material),
            "investigation": (self.investigations, self.investigation_preview, self.investigation_material),
            "incident": (self.incidents, self.incident_preview, self.incident_material),
            "site": (self.sites, self.site_preview, self.site_material),
        }

    # ---- the three functions of the contract ----
    def things(self, q) -> list[dict]:
        rows = []
        for kind, (listing, _, _) in self.kinds.items():
            if q.kinds is None or kind in q.kinds:
                rows += listing(q)
        return rows

    def preview(self, ref):
        return self.kinds[ref.kind][1](ref.id) if ref.kind in self.kinds else None

    def material(self, ref, type):
        return self.kinds[ref.kind][2](ref.id, type) if ref.kind in self.kinds else None

    # ---- reading ----
    def _rows(self, module: str, sql: str, params=()) -> list[sqlite3.Row]:
        path = Path(self.folders(module)) / DATABASES[module]
        if not path.is_file():
            return []
        try:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA query_only=ON")
                return db.execute(sql, params).fetchall()
        except sqlite3.OperationalError as error:
            if "no such" in str(error):  # written by an older version: that kind has nothing to show yet
                return []
            raise

    def _one(self, module: str, sql: str, params=()):
        return next(iter(self._rows(module, sql, params)), None)

    # ---- recordings ----
    def _sessions(self, q, where: str) -> list[sqlite3.Row]:
        params: list = []
        found = "0"
        if q.id is not None:
            where += " AND s.id = ?"
            params.append(q.id)
        else:
            where += "".join(f" AND NOT EXISTS (SELECT 1 FROM json_each(s.tags) WHERE value = '{tag}')" for tag in sorted(PRIVATE_TAGS))
            match = fts_query(q.text) if q.text else ""
            if match:
                found = "s.id IN (SELECT session_id FROM segments_fts WHERE segments_fts MATCH ?)"
                params.insert(0, match)
        return self._rows("audio", f"""
            SELECT s.*, {found} AS found, g.lines, g.last, g.voices, m.summary AS acta, m.action_items, m.decisions, m.created_at AS written_at,
                   r.revision, r.created_at AS revised_at
            FROM sessions s
            LEFT JOIN (SELECT session_id, COUNT(*) AS lines, MAX(id) AS last, GROUP_CONCAT(DISTINCT speaker) AS voices FROM segments GROUP BY session_id) g
                   ON g.session_id = s.id
            LEFT JOIN minutes m ON m.session_id = s.id
            LEFT JOIN (SELECT session_id, MAX(revision) AS revision, MAX(created_at) AS created_at FROM minutes_revisions GROUP BY session_id) r
                   ON r.session_id = s.id
            WHERE {where} ORDER BY s.started_at DESC LIMIT ?""", (*params, 2000 if q.text else q.limit))

    @staticmethod
    def _project(row):
        value = row["project"] if "project" in row.keys() else ""
        return value if str(value or "").startswith("hoard://") else None

    def _audio_file(self, session: dict) -> Path | None:
        folder = Path(self.folders("audio")) / "sessions" / session["id"]
        named = Path(session["audio_path"]) if session["audio_path"] else None
        return next((p for p in (named, folder / "audio.wav", folder / "mic.wav", folder / "system.wav") if p and p.is_file()), None)

    def recordings(self, q) -> list[dict]:
        out = []
        for row in self._sessions(q, "s.status IN ('done', 'failed')"):
            edited = row["edited_at"] if "edited_at" in row.keys() else 0
            voices = [_who(v) for v in str(row["voices"] or "").split(",") if _who(v)]
            facts = [_length(row["duration_s"])] if row["duration_s"] else []
            if len(voices) > 1:
                facts.append(", ".join(voices[:3]) + (f" y {len(voices) - 3} más" if len(voices) > 3 else ""))
            if row["action_items"]:
                facts.append(_count(len(json.loads(row["action_items"])), "acuerdo", "acuerdos"))
            if not row["lines"]:
                facts.append("sin transcribir" if row["status"] == "failed" else "sin voz")
            written = ["text/markdown", "text/plain", "text/srt", "table/csv"] if row["lines"] else []
            sound = ["audio/wav", "audio/ogg"] if row["audio_path"] else []
            if not written and not sound:
                continue
            out.append(fm.thing("recording", row["id"], row["title"], created=row["started_at"], updated=max(row["ended_at"] or row["started_at"], edited or 0),
                                revision=_rev(row["title"], row["notes"], row["tags"], row["duration_s"], row["lines"], row["last"], edited),
                                summary=", ".join(facts), project=self._project(row), type=None if sound else "text",
                                formats=sound + written, matched=bool(row["found"])))
        return out

    def _session(self, sid: str):
        row = self._one("audio", "SELECT * FROM sessions WHERE id = ?", (sid,))
        if row is None:
            return None
        session = session_row(row)
        segments = [segment_row(r) for r in self._rows("audio", "SELECT * FROM segments WHERE session_id = ? ORDER BY start_s, id", (sid,))]
        stored = self._one("audio", "SELECT items FROM chapters WHERE session_id = ?", (sid,))
        return session, segments, json.loads(stored["items"] or "[]") if stored else []

    def _acta(self, sid: str) -> dict | None:
        row = self._one("audio", "SELECT * FROM minutes WHERE session_id = ?", (sid,))
        if row is None:
            return None
        out = {key: row[key] for key in ("summary", "model", "created_at")}
        out.update({key: json.loads(row[key] or "[]") for key in ("decisions", "action_items", "open_questions", "participants")})
        out["stats"] = json.loads(row["stats"] or "{}")
        done = {r["item_id"]: r["outcome"] for r in self._rows("audio", "SELECT item_id, outcome FROM minutes_follow_up WHERE session_id = ?", (sid,))}
        out["action_items"] = [{**item, "state": done.get(item["id"], "open")} for item in with_ids(out["action_items"])]
        last = self._one("audio", "SELECT MAX(revision) AS n FROM minutes_revisions WHERE session_id = ?", (sid,))
        out["revision"] = (last["n"] if last else None) or 1
        return out

    def _frames(self, sid: str, acta: dict | None) -> list[dict]:
        folder = Path(self.folders("audio")) / "sessions" / sid / "frames"
        if not folder.is_dir():
            return []
        said: dict[str, str] = {}
        for item in (acta or {}).get("action_items") or []:
            for frame in (item.get("evidence") or {}).get("frames") or []:
                said.setdefault(frame, f"{hms(item['evidence'].get('start_s') or 0)} {item['action']}")
        extra = ((acta or {}).get("stats") or {}).get("acta") or {}
        for entry in [x for key in ("decisions", "rectifications", "marks") for x in extra.get(key) or []]:
            for frame in entry.get("frames") or []:
                said.setdefault(frame, entry.get("text") or "")
        return [fm.image(p, alt=said.get(p.stem, "")) for p in sorted(folder.glob("f*.jpg"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))]

    def _screens(self, sid: str, chapters: list[dict]) -> list[dict]:
        """What was on the screen in each chapter, from the captures of that same time."""
        found = moments.moments(self, sid)
        return [fm.image(path, alt=f"{hms(chapter['start_s'])} {chapter['title']}: {window['title'] or window['app']}")
                for chapter, window in moments.by_chapter(found, chapters)
                if (path := moments.picture(self, sid, window["frame"], False))] if found else []

    def recording_preview(self, sid: str):
        found = self._session(sid)
        if found is None:
            return None
        session, segments, chapters = found
        acta = self._acta(sid)
        blocks = []
        sound = self._audio_file(session)
        if sound:
            cache = sound.parent / "peaks-400.json"
            peaks = json.loads(cache.read_text(encoding="utf-8"))["peaks"] if cache.is_file() else None
            track = fm.audio(sound, seconds=session["duration_s"] or None, peaks=peaks)
            if chapters:
                track["chapters"] = [{"at": c["start_s"], "title": c["title"]} for c in chapters]
            track["lines"] = [{"at": s["start_s"], "to": s["end_s"], "who": _who(s["speaker"]), "text": s["text"]} for s in segments[:MAX_LINES]]
            blocks.append(track)
        if acta:
            blocks.append(fm.text(self._short_acta(acta), format="markdown"))
        voices = list(dict.fromkeys(_who(s["speaker"]) for s in segments if _who(s["speaker"])))
        items = (acta or {}).get("action_items") or []
        dated = sum(1 for i in items if i.get("due_date"))
        blocks.append(fm.facts([
            (("Cuándo", "When"), _when(session["started_at"])), (("Duración", "Length"), _length(session["duration_s"])),
            (("Hablan", "Voices"), ", ".join(voices)),
            (("Acuerdos", "Agreements"), f"{len(items)}, {dated} con fecha" if dated else len(items) or ""),
            (("Proyecto", "Project"), session["project"] or ""), (("Etiquetas", "Tags"), ", ".join(session["tags"])),
            (("Error", "Error"), session["error"]),
        ]))
        frames = self._frames(sid, acta) or self._screens(sid, chapters)
        if frames:
            blocks.append(fm.gallery(frames))
        if segments:
            blocks.append(fm.text(self._talk(segments, chapters), format="markdown"))
        if session["notes"]:
            blocks.append(fm.text(session["notes"]))
        return blocks

    @staticmethod
    def _talk(segments, chapters) -> str:
        """The transcript to read: turns under their chapter, one paragraph for each person who takes the floor."""
        out, pending, who = [], sorted(chapters, key=lambda c: c["start_s"]), None
        for seg in segments:
            while pending and pending[0]["start_s"] <= seg["start_s"] + 0.01:
                out.append(f"### {pending.pop(0)['title']}")
                who = None
            name = _who(seg["speaker"])
            if who == name and out:
                out[-1] += " " + seg["text"]
            else:
                out.append(f"`{hms(seg['start_s'])}` " + (f"**{name}** " if name else "") + seg["text"])
            who = name
        return "\n\n".join(out)

    @staticmethod
    def _agreement(item: dict) -> str:
        who = _who(item.get("owner") or "")
        due = f", {_day(datetime.fromisoformat(item['due_date']).timestamp())}" if item.get("due_date") else f", «{item['due_text']}»" if item.get("due_text") else ""
        mark = {"done": "x", "cancelled": "-"}.get(item.get("state") or "", " ")
        return f"- [{mark}] {item['action']}" + (f" ({who}{due})" if who else f" ({due[2:]})" if due else "")

    def _short_acta(self, acta: dict) -> str:
        parts = ["\n".join(f"- {line}" for line in acta["summary"].split("\n") if line.strip())]
        if acta["decisions"]:
            parts.append("**Decisiones**\n\n" + "\n".join(f"- {d}" for d in acta["decisions"]))
        if acta["action_items"]:
            parts.append("**Acuerdos**\n\n" + "\n".join(self._agreement(i) for i in acta["action_items"]))
        if acta["open_questions"]:
            parts.append("**Por resolver**\n\n" + "\n".join(f"- {q}" for q in acta["open_questions"]))
        return "\n\n".join(p for p in parts if p)

    def recording_material(self, sid: str, type: str):
        found = self._session(sid)
        if found is None:
            return None
        session, segments, chapters = found
        if type.startswith("audio/"):
            sound = self._audio_file(session)
            if sound is None:
                return None
            return fm.file(sound if type == "audio/wav" else self._ogg(sound), type, name=f"{_name(session['title'])}.{type[6:]}")
        if type == "table/csv":
            return fm.content(_csv(["Inicio", "Fin", "Quién", "Texto"], [[hms(s["start_s"]), hms(s["end_s"]), _who(s["speaker"]), s["text"]] for s in segments]))
        if type == "text/srt":
            return fm.content(render_srt(session, segments))
        if type == "text/plain":
            return fm.content(render_txt(session, segments, chapters))
        return fm.content(render_md(session, segments, self._acta(sid), chapters))

    @staticmethod
    def _ogg(sound: Path) -> Path:
        """The recording in Opus (about 12 MB an hour), made once and kept next to the original."""
        from funes_hoard.audio_memory.importer import ffmpeg_path

        target = sound.with_name(sound.stem + "-voice.ogg")
        if target.is_file() and target.stat().st_mtime >= sound.stat().st_mtime:
            return target
        program = ffmpeg_path()
        if program is None:
            raise RuntimeError("ffmpeg is needed to make the Ogg file; ask for audio/wav.")
        part = target.with_suffix(".part.ogg")
        subprocess.run([program, "-y", "-v", "error", "-i", str(sound), "-ac", "1", "-c:a", "libopus", "-b:a", "28k", str(part)], check=True,
                       stdin=subprocess.DEVNULL, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        part.replace(target)
        return target

    # ---- minutes ----
    def minutes(self, q) -> list[dict]:
        out = []
        for row in self._sessions(q, "s.status = 'done' AND m.session_id IS NOT NULL"):
            items = json.loads(row["action_items"] or "[]")
            late = [i["due_date"] for i in items if i.get("due_date")]
            facts = [_count(len(items), "acuerdo", "acuerdos")] if items else []
            if late:
                facts.append(f"el primero para el {datetime.fromisoformat(min(late)).strftime('%d/%m')}")
            first = next((line for line in (row["acta"] or "").split("\n") if line.strip()), "")
            out.append(fm.thing("minutes", row["id"], f"Acta: {row['title']}", created=row["started_at"], updated=row["revised_at"] or row["written_at"],
                                revision=_rev(row["title"], row["revision"], row["written_at"] if not row["revision"] else ""),
                                summary=", ".join(p for p in [*facts, first] if p), project=self._project(row), matched=bool(row["found"])))
        return out

    def minutes_preview(self, sid: str):
        found, acta = self._session(sid), self._acta(sid)
        if found is None or acta is None:
            return None
        session, _, _ = found
        states = {"done": "Hecho", "cancelled": "Cancelado"}
        head = {**acta, "action_items": []}
        blocks = [fm.text(self._short_acta(head), format="markdown")]
        if acta["action_items"]:
            blocks.append(fm.table(["Acuerdo", "Quién", "Para cuándo", "Estado"], [
                [i["action"], _who(i.get("owner") or ""), _day(datetime.fromisoformat(i["due_date"]).timestamp()) if i.get("due_date") else i.get("due_text") or "",
                 states.get(i["state"], "")] for i in acta["action_items"]]))
        blocks.append(fm.facts([(("Reunión", "Meeting"), session["title"]), (("Cuándo", "When"), _when(session["started_at"])),
                                (("Asistentes", "Attendees"), ", ".join(acta["participants"])), (("Versión", "Version"), acta["revision"]),
                                (("Proyecto", "Project"), session["project"] or "")]))
        frames = self._frames(sid, acta)
        return blocks + ([fm.gallery(frames)] if frames else [])

    def minutes_material(self, sid: str, type: str):
        found, acta = self._session(sid), self._acta(sid)
        if found is None or acta is None:
            return None
        session, _, chapters = found
        items = acta["action_items"]
        if type == "text/markdown":
            return fm.content(render_minutes_md(session, acta, chapters=chapters or None))
        if type == "document/html":
            return fm.content(_acta_html(session, acta, chapters))
        if type == "table/csv":
            return fm.content(_csv(["Acuerdo", "Quién", "Para quién", "Fecha", "Estado", "Minuto", "Lo que se dijo"], [
                [i["action"], _who(i.get("owner") or ""), _who(i.get("counterpart") or ""), i.get("due_date") or i.get("due_text") or "",
                 {"done": "hecho", "cancelled": "cancelado"}.get(i["state"], "pendiente"), hms((i.get("evidence") or {}).get("start_s") or 0),
                 (i.get("evidence") or {}).get("quote") or ""] for i in items]))
        address = f"hoard://talos/minutes/{sid}#action:"
        dated = [i for i in items if i.get("due_date")]
        if type == "deadline/ics":
            return fm.content(ics.build_ics([
                {"uid": f"{i['id']}@talos", "start": i["due_date"], "summary": f"{i['action']}" + (f" ({_who(i['owner'])})" if i.get("owner") else ""),
                 "description": f"{session['title']}: «{(i.get('evidence') or {}).get('quote') or ''}»", "url": address + i["id"]}
                for i in dated if i["state"] == "open"], name=session["title"]))
        rows = [{"id": i["id"], "uri": address + i["id"], "title": i["action"], "owner": i.get("owner") or "", "counterpart": i.get("counterpart") or "",
                 "due": i.get("due_date"), "due_text": i.get("due_text") or "", "done": i["state"] == "done", "cancelled": i["state"] == "cancelled",
                 "quote": (i.get("evidence") or {}).get("quote") or "", "source": {"uri": f"hoard://talos/minutes/{sid}", "title": session["title"]}}
                for i in (dated if type == "deadline/json" else items)]
        return fm.data({"title": session["title"], "date": datetime.fromtimestamp(session["started_at"]).date().isoformat(), "items": rows})

    # ---- clipboard ----
    def clips(self, q) -> list[dict]:
        where, params = ("id = ?", [int(q.id)]) if q.id is not None and str(q.id).isdigit() else ("pinned = 1 AND sensitive = 0", [])
        if q.id is not None and not params:
            return []
        out = []
        for r in self._rows("clipboard", f"SELECT * FROM clips WHERE {where} AND deleted_at IS NULL ORDER BY last_seen_at DESC LIMIT ?", (*params, 2000 if q.text else q.limit)):
            image = r["kind"] == "image"
            first = " ".join((r["text"] or "").split())
            size = f"{r['image_width']} × {r['image_height']}" if image else _count(r["chars"], "letra", "letras")
            out.append(fm.thing("clip", r["id"], r["label"] or first[:80] or "Imagen copiada", created=r["first_seen_at"], updated=r["last_seen_at"],
                                revision=_rev(r["sha256"], r["label"]), summary=", ".join(p for p in (first[:110] if r["label"] else "", r["source_app"], size) if p),
                                type="image" if image else "text", formats=["image/png", "text/plain"] if image else ["text/plain"],
                                matched=bool(q.text) and all(w in fm._fold(r["text"]) for w in fm._fold(q.text).split())))
        return out

    def _clip(self, cid):
        return self._one("clipboard", "SELECT * FROM clips WHERE id = ? AND deleted_at IS NULL", (int(cid),)) if str(cid).isdigit() else None

    def _clip_image(self, cid) -> Path:
        return Path(self.folders("clipboard")) / "images" / f"{int(cid)}.png"

    def clip_preview(self, cid):
        r = self._clip(cid)
        if r is None:
            return None
        facts = fm.facts([(("Copiado", "Copied"), _when(r["last_seen_at"])), (("Desde", "From"), r["source_title"] or r["source_app"]), (("Veces", "Times"), r["times"])])
        if r["kind"] == "image" and self._clip_image(cid).is_file():
            read = [fm.text(r["text"])] if r["text"] and not r["text"].startswith("[imagen ") else []
            return [fm.image(self._clip_image(cid), alt=r["label"] or "", width=r["image_width"], height=r["image_height"]), *read, facts]
        return [fm.code(r["text"]) if r["kind"] == "code" else fm.text(r["text"]), facts]

    def clip_material(self, cid, type: str):
        r = self._clip(cid)
        if r is None or (type == "image/png" and not self._clip_image(cid).is_file()):
            return None
        return fm.file(self._clip_image(cid), type, name=f"{_name(r['label'] or 'imagen copiada')}.png") if type == "image/png" else fm.content(r["text"])

    def selections(self, q) -> list[dict]:
        where, params = ("WHERE id = ?", [q.id]) if q.id is not None else ("", [])
        return [fm.thing("selection", r["id"], r["name"], created=r["created_at"], updated=r["updated_at"],
                         revision=_rev(r["name"], r["ids"], r["separator"], r["include_origins"]), summary=_count(len(json.loads(r["ids"])), "copia reunida", "copias reunidas"))
                for r in self._rows("clipboard", f"SELECT * FROM clip_selections {where} ORDER BY updated_at DESC LIMIT ?", (*params, q.limit))]

    def _bundle(self, sid) -> tuple | None:
        r = self._one("clipboard", "SELECT * FROM clip_selections WHERE id = ?", (sid,))
        if r is None:
            return None
        parts = []
        for cid in json.loads(r["ids"]):
            clip = self._clip(cid)
            if clip is not None:
                origin = f"[{_when(clip['last_seen_at'])}{' · ' + clip['source_app'] if clip['source_app'] else ''}]\n" if r["include_origins"] else ""
                parts.append(origin + clip["text"])
        return r, parts

    def selection_preview(self, sid):
        found = self._bundle(sid)
        return found and [fm.text(found[0]["separator"].join(found[1]) or "")]

    def selection_material(self, sid, type: str):
        found = self._bundle(sid)
        return found and fm.content(found[0]["separator"].join(found[1]))

    # ---- captures kept with a star ----
    def captures(self, q) -> list[dict]:
        where, params = ("id = ?", [q.id]) if q.id is not None else ("pinned = 1", [])
        return [fm.thing("capture", r["id"], r["window_title"] or r["app"] or "Captura", created=r["captured_at"], updated=r["captured_at"],
                         revision=_rev(r["phash"], r["ocr_status"]), summary=", ".join(p for p in (r["app"], _when(r["captured_at"]), f"{r['width']} × {r['height']}") if p))
                for r in self._rows("screen", f"SELECT * FROM frames WHERE {where} ORDER BY captured_at DESC LIMIT ?", (*params, q.limit))]

    def _capture(self, fid):
        r = self._one("screen", "SELECT * FROM frames WHERE id = ?", (fid,))
        if r is None:
            return None
        path = Path(self.folders("screen")) / "frames" / r["image_path"]
        read = "\n".join(b["text"] for b in self._rows("screen", "SELECT text FROM blocks WHERE frame_id = ? ORDER BY y, x", (fid,)))
        return (r, path, read) if path.is_file() else None

    def capture_preview(self, fid):
        found = self._capture(fid)
        if found is None:
            return None
        r, path, read = found
        return [fm.image(path, alt=r["window_title"], width=r["width"], height=r["height"]),
                fm.facts([(("Aplicación", "App"), r["app"]), (("Ventana", "Window"), r["window_title"]), (("Cuándo", "When"), _when(r["captured_at"]))]),
                *([fm.text(read)] if read else [])]

    def capture_material(self, fid, type: str):
        found = self._capture(fid)
        if found is None:
            return None
        r, path, read = found
        return fm.content(read) if type == "text/plain" else fm.file(path, "image/webp", name=f"{_name(r['window_title'] or r['app'] or 'captura')}.webp")

    # ---- the day's story and the saved investigations ----
    def days(self, q) -> list[dict]:
        where, params = ("WHERE day = ?", [q.id]) if q.id is not None else ("", [])
        return [fm.thing("day", r["day"], f"El día {datetime.fromisoformat(r['day']).strftime('%d/%m/%Y')}", created=r["generated_at"], updated=r["generated_at"],
                         revision=_rev(r["text"]), summary=" ".join(r["text"].split())[:150],
                         matched=bool(q.text) and all(w in fm._fold(r["text"]) for w in fm._fold(q.text).split()))
                for r in self._rows("activity", f"SELECT * FROM day_narratives {where} ORDER BY day DESC LIMIT ?", (*params, q.limit))]

    def _narrative(self, day):
        return self._one("activity", "SELECT * FROM day_narratives WHERE day = ?", (day,))

    def day_preview(self, day):
        r = self._narrative(day)
        return r and [fm.text(r["text"], format="markdown")]

    def day_material(self, day, type: str):
        r = self._narrative(day)
        return r and fm.content(f"# El día {datetime.fromisoformat(r['day']).strftime('%d/%m/%Y')}\n\n{r['text'].strip()}\n")

    def investigations(self, q) -> list[dict]:
        where, params = ("WHERE id = ?", [q.id]) if q.id is not None else ("", [])
        out = []
        for r in self._rows("activity", f"SELECT * FROM recall_cases {where} ORDER BY updated_at DESC LIMIT ?", (*params, q.limit)):
            body = json.loads(r["body"])
            out.append(fm.thing("investigation", r["id"], body.get("name") or body.get("query") or "Investigación", updated=r["updated_at"], revision=_rev(r["body"]),
                                summary=", ".join(p for p in (_count(len(body.get("pins") or []), "prueba", "pruebas"), " ".join((body.get("note") or "").split())) if p)))
        return out

    def _case(self, cid) -> str | None:
        r = self._one("activity", "SELECT * FROM recall_cases WHERE id = ?", (cid,))
        if r is None:
            return None
        body = json.loads(r["body"])
        lines = [f"# {body.get('name') or 'Investigación'}", ""]
        if body.get("note"):
            lines += [body["note"].strip(), ""]
        span = " a ".join(p[:16].replace("T", " ") for p in (body.get("since"), body.get("until")) if p) or (body.get("at") or "")[:16].replace("T", " ")
        lines += [f"- Se buscó: {body['query']}"] if body.get("query") else []
        lines += [f"- Entre: {span}"] if span else []
        if body.get("pins"):
            names = {"scribe": "Audio", "argus": "Pantalla", "echo": "Portapapeles"}
            lines += ["", "## Pruebas", ""] + [f"- {names.get(p['source'], p['source'])}{', ' + p['time'][:16].replace('T', ' ') if p.get('time') else ''}: {p['citation']}" for p in body["pins"]]
        return "\n".join(lines).rstrip() + "\n"

    def investigation_preview(self, cid):
        text = self._case(cid)
        return text and [fm.text(text.split("\n", 2)[2], format="markdown")]

    def investigation_material(self, cid, type: str):
        text = self._case(cid)
        return text and fm.content(text)

    # ---- incidents and sites ----
    def _names(self) -> dict[str, str]:
        return {f"site:{s['id']}": s["name"] for s in self._site_list()}

    def incidents(self, q) -> list[dict]:
        where, params = ("WHERE id = ?", [q.id]) if q.id is not None else ("", [])
        names = self._names()
        out = []
        for r in self._rows("services", f"SELECT * FROM incidents {where} ORDER BY opened_at DESC LIMIT ?", (*params, q.limit)):
            name = names.get(r["service"], r["service"])
            state = f"duró {_length(r['closed_at'] - r['opened_at'])}" if r["closed_at"] else "sigue abierto"
            out.append(fm.thing("incident", r["id"], f"{name}, {_when(r['opened_at'])}", created=r["opened_at"], updated=r["closed_at"] or r["opened_at"],
                                revision=_rev(r["closed_at"], r["probable_cause"], r["actions"], r["context_final"]), summary=", ".join(p for p in (state, _cause(r)) if p)))
        return out

    def _incident(self, iid) -> tuple | None:
        r = self._one("services", "SELECT * FROM incidents WHERE id = ?", (iid,))
        if r is None:
            return None
        from cassandra_hoard.incident_timeline import incident_timeline

        item = {**dict(r), "context": json.loads(r["context"] or "{}"), "actions": json.loads(r["actions"] or "[]")}
        words = {"opened": "Se cayó", "closed": "Volvió", "correlated": "A la vez", "gpu": "GPU", "log": "Registro", "action": "Acción"}
        moments = []
        for e in incident_timeline(item):
            said = " ".join(str(p) for p in (e.get("name"), e.get("detail"), f"{e['memory_pct']} % de memoria en la {e['gpu']}" if e["kind"] == "gpu" else None) if p)
            moments.append([datetime.fromtimestamp(e["ts"]).strftime("%H:%M:%S") if e.get("ts") else "", words.get(e["kind"], e["kind"]), said])
        return r, self._names().get(r["service"], r["service"]), moments

    def incident_preview(self, iid):
        found = self._incident(iid)
        if found is None:
            return None
        r, name, moments = found
        return [fm.facts([(("Servicio", "Service"), name), (("Empezó", "Started"), _when(r["opened_at"])),
                          (("Duración", "Length"), _length(r["closed_at"] - r["opened_at"]) if r["closed_at"] else "sigue abierto"),
                          (("Causa probable", "Probable cause"), _cause(r)), (("Detalle", "Detail"), r["detail"])]),
                fm.table(["Hora", "Qué", "Detalle"], moments)]

    def incident_material(self, iid, type: str):
        found = self._incident(iid)
        if found is None:
            return None
        r, name, moments = found
        if type == "table/csv":
            return fm.content(_csv(["Hora", "Qué", "Detalle"], moments))
        lines = [f"# {name}: incidente del {_when(r['opened_at'])}", "", f"- Duración: {_length(r['closed_at'] - r['opened_at']) if r['closed_at'] else 'sigue abierto'}"]
        lines += [f"- Causa probable: {_cause(r)}"] if _cause(r) else []
        lines += [f"- Detalle: {r['detail']}"] if r["detail"] else []
        lines += ["", "## Qué pasó", ""] + [f"- `{hour}` {what}{': ' + said if said else ''}" for hour, what, said in moments]
        return fm.content("\n".join(lines) + "\n")

    def _site_list(self) -> list[dict]:
        path = Path(self.folders("services")) / "sites.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")).get("sites") or []
        except (OSError, ValueError):
            return []

    def _site_state(self) -> dict[str, tuple[dict, float]]:
        return {r["site"]: (json.loads(r["data"] or "{}"), r["updated_at"]) for r in self._rows("services", "SELECT * FROM site_state")}

    def sites(self, q) -> list[dict]:
        states, out = self._site_state(), []
        file = Path(self.folders("services")) / "sites.json"
        audited = {r["site"] for r in self._rows("services", "SELECT DISTINCT site FROM seo_runs WHERE ok = 1")}
        for s in self._site_list():
            if q.id is not None and s["id"] != q.id:
                continue
            state, at = states.get(s["id"], ({}, None))
            says = {"up": "responde", "down": "no responde"}.get(str(state.get("state") or ""), "sin comprobar")
            out.append(fm.thing("site", s["id"], s["name"], updated=state.get("since") or at or file.stat().st_mtime,
                                revision=_rev(s["name"], s["url"]), summary=f"{says}, {s['url']}",
                                formats=["link/url", "table/csv"] if s["id"] in audited else ["link/url"]))
        return out[:q.limit]

    def _site(self, sid):
        return next((s for s in self._site_list() if s["id"] == sid), None)

    def _audits(self, sid) -> list[list]:
        return [[_when(r["ts"]), r["score"], sum((json.loads(r["counts"] or "{}")).values()) if r["counts"] else 0]
                for r in self._rows("services", "SELECT * FROM seo_runs WHERE site = ? AND ok = 1 ORDER BY ts DESC LIMIT 200", (sid,))]

    def site_preview(self, sid):
        s = self._site(sid)
        if s is None:
            return None
        state, at = self._site_state().get(sid, ({}, None))
        audits = self._audits(sid)
        return [fm.link(s["url"], s["name"], site=sid),
                fm.facts([(("Estado", "State"), {"up": "Responde", "down": "No responde"}.get(str(state.get("state") or ""), "Sin comprobar")),
                          (("Última comprobación", "Last check"), _when(state.get("last_check") or at)), (("Tiempo de respuesta", "Response time"), f"{round(state['latency_ms'])} ms" if state.get("latency_ms") else ""),
                          (("Se mira cada", "Checked every"), f"{s.get('interval_min', 5):g} min")]),
                *([fm.table(["Auditoría", "Nota", "Avisos"], audits)] if audits else [])]

    def site_material(self, sid, type: str):
        s = self._site(sid)
        if s is None:
            return None
        return fm.content(_csv(["Auditoría", "Nota", "Avisos"], self._audits(sid))) if type == "table/csv" else fm.url(s["url"], title=s["name"])


def _cause(row) -> str:
    raw = row["probable_cause"] or ""
    try:
        value = json.loads(raw)
    except ValueError:
        return raw
    first = value[0] if isinstance(value, list) and value else value
    return str(first.get("text") or first.get("summary") or first.get("code") or "") if isinstance(first, dict) else str(first or "")


def _name(title: str) -> str:
    return " ".join(re.sub(r"[<>:|?*/\\\"\x00-\x1f]+", " ", str(title or "")).split())[:100] or "sin título"


def _acta_html(session: dict, acta: dict, chapters: list[dict]) -> str:
    """The minutes as a page ready to print: A4, black on white, no scripts and nothing loaded from outside."""
    e = html.escape

    def listed(title, rows):
        return f"<h2>{title}</h2><ul>" + "".join(f"<li>{e(r)}</li>" for r in rows) + "</ul>" if rows else ""

    rows = "".join(
        f"<tr><td>{e(i['action'])}<div class=q>{hms((i.get('evidence') or {}).get('start_s') or 0)} «{e((i.get('evidence') or {}).get('quote') or '')}»</div></td>"
        f"<td>{e(_who(i.get('owner') or '') or 'Sin asignar')}</td>"
        f"<td>{_day(datetime.fromisoformat(i['due_date']).timestamp()) if i.get('due_date') else e(i.get('due_text') or 'Sin fecha')}</td></tr>" for i in acta["action_items"])
    table = f"<h2>Acuerdos</h2><table><thead><tr><th>Qué</th><th>Quién</th><th>Para cuándo</th></tr></thead><tbody>{rows}</tbody></table>" if rows else ""
    people = f"<p>Asistentes: {e(', '.join(acta['participants']))}</p>" if acta["participants"] else ""
    return (
        f"<!doctype html><html lang=es><head><meta charset=utf-8><title>Acta: {e(session['title'])}</title><style>"
        "@page{size:A4;margin:20mm 18mm}body{font:11pt/1.5 Georgia,'Times New Roman',serif;color:#111;max-width:174mm;margin:0 auto;padding:8mm 0}"
        "h1{font-size:20pt;line-height:1.2;margin:0 0 2mm}h2{font-size:12pt;margin:7mm 0 2mm;break-after:avoid}p{margin:0 0 1mm}ul{margin:0;padding-left:5mm}"
        "li{margin:0 0 1mm}table{width:100%;border-collapse:collapse}th{text-align:left;font-weight:600;border-bottom:1px solid #111}"
        "th,td{padding:1.6mm 4mm 1.6mm 0;vertical-align:top}td{border-bottom:1px solid #ccc}tr{break-inside:avoid}td:nth-child(n+2){white-space:nowrap}"
        ".q{font-size:9.5pt;color:#555}</style></head><body>"
        f"<h1>{e(session['title'])}</h1><p>{_when(session['started_at'])}{', ' + _length(session['duration_s']) if session['duration_s'] else ''}</p>{people}"
        + listed("Resumen", [line for line in acta["summary"].split("\n") if line.strip()]) + listed("Decisiones", acta["decisions"]) + table
        + listed("Por resolver", acta["open_questions"]) + listed("Capítulos", [f"{hms(c['start_s'])} {c['title']}" for c in chapters]) + "</body></html>")


def install(app, folders) -> fm.Provider:
    found = Materials(folders)
    moments.install(app, found)
    app.state.materials = found
    return fm.install_fastapi(app, "talos", things=found.things, preview=found.preview, material=found.material)
