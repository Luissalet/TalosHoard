"""Bring in a meeting whose minutes were written elsewhere: Baird's meeting mode, or a reviewed Markdown copy.

Baird leaves a folder per meeting (``events.jsonl``, ``frames/`` and ``Acta….md``) or keeps the last meeting in memory.
Its Markdown has sections (summary, agreements, tasks, proposals and corrections, open doubts, missing intervals) and
each line may carry its moment ``[mm:ss]`` and its picture ``[imagen f12]``. This module turns that into a session with
its transcript and minutes whose action items have owner, day, literal quote, second and picture, so they can go to the
deadline app and the agenda like any other minutes.

Reading the same meeting again, or a corrected copy of its minutes, writes a new version of the same session.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import time
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path

from funes_hoard.hoard_link import family

from .due_dates import resolve_due
from .merge import Labelled
from .minutes import _ME_WORDS, _NOT_NAMES
from .store import VOICE_LABEL

ORIGIN = "baird"
_SECTIONS = (
    ("summary", r"resumen|summary"), ("decisions", r"acuerdos?|decisiones|agreements?|decisions?"),
    ("tasks", r"tareas?|acciones|compromisos|pendientes|tasks?|action items?|next steps"),
    ("rectifications", r"propuestas?.*|rectificaciones?.*|correcciones?.*|proposals?.*|corrections?.*"),
    ("questions", r"dudas?.*|preguntas?.*|open questions?|questions?"), ("missing", r"tramos? que faltan?|missing.*"),
    ("participants", r"participantes|asistentes|participants|attendees"), ("other", r"marcas|transcripci[oó]n|marks|transcript|notas|notes"),
)
_NAME = r"[A-ZÁÉÍÓÚÑÜ][\wáéíóúñü'’-]+(?:\s+(?:(?:de|del|la)\s+)?[A-ZÁÉÍÓÚÑÜ][\wáéíóúñü'’-]+){0,3}"
_OWNER = re.compile(r"\b(?:responsables?|encargad[oa]s?|asignad[oa]\s+a|a\s+cargo\s+de|owner|assigned\s+to)\b\s*:?\s*([^.;,|()\[\]—–·]+)", re.I)
_DUE = re.compile(r"\b(?:fecha(?:\s+l[ií]mite|\s+de\s+entrega)?|plazo|vence(?:\s+el)?|para\s+cu[aá]ndo|due(?:\s+date)?|deadline)\b\s*:?\s*([^.;|()\[\]—–·]+)", re.I)
_NOBODY = re.compile(r"^(?:responsable\s+)?(?:sin\s+(?:asignar|responsable|identificar|confirmar|definir)|por\s+(?:asignar|confirmar|definir)|nadie|"
                     r"unassigned|tbd|n/?a|-|—)\b", re.I)
_NOT_PEOPLE = {"llamada", "call", "sin identificar", "unknown", "otros", "equipo"}
_CLOCK = re.compile(r"(?<![\d-])(\d{1,2}):(\d{2})(?::(\d{2}))?(?![\d-])")
_FRAME = re.compile(r"\b(?:imagen|image|captura)\s+(f\d+)\b", re.I)
# Baird says who said each thing; here that comes from the line of its moment.
_SAID = re.compile(r"\s*\bLo (?:dijo|dije|dijeron|dijimos) [^.]{1,200}\.?\s*$")
_PEOPLE = re.compile(r"^\s*(?:participantes|asistentes|participants|attendees)\s*:\s*(.+?)\.?\s*$", re.I)
_SPLIT = re.compile(r"\s+(?:—|–|·|\||-)\s+|;\s+")
# What a correction left behind ("antes era el 15", "en vez del martes", "no el lunes") is not the day of the agreement.
_BEFORE = re.compile(r"\(?\b(?:antes\s+(?:era|estaba|iba|dec[ií]a)|en\s+(?:vez|lugar)\s+de|y\s+no|ya\s+no|no\s+(?:el|para|al)|instead\s+of|previously|not\s+on)\b[^.;()]*\)?", re.I)


class ImportProblem(ValueError):
    """What could not be imported and why, in words for the person."""


# ------------------------------------------------------------------------------------------------ the Markdown --
def _section(title: str) -> str:
    plain = title.strip().strip("*:").lower()
    return next((name for name, pattern in _SECTIONS if re.fullmatch(pattern, plain)), "other")


def _seconds(match) -> int:
    a, b, c = match.groups()
    return int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)


def _marks(text: str) -> tuple[str, float | None, list[str]]:
    """The line without its ``[mm:ss]`` and ``[imagen f12]``, its first moment and its pictures."""
    moments, frames = [], []

    def take(match):
        inside = match.group(1)
        found = _CLOCK.search(inside)
        pictures = _FRAME.findall(inside)
        if not found and not pictures:
            return match.group(0)
        if found:
            moments.append(_seconds(found))
        frames.extend(f.lower() for f in pictures)
        rest = _CLOCK.sub("", _FRAME.sub("", inside)).strip(" ,;·-–")
        return f"({rest})" if len(rest) > 3 else ""

    text = re.sub(r"[\[(`]([^\])`\[(]*)[\])`]", take, text)
    text = _SAID.sub("", " ".join(text.split()))
    return re.sub(r"\s+([.,;:])", r"\1", text), (moments[0] if moments else None), list(dict.fromkeys(frames))


def _person(text: str) -> str | None:
    """"yo", a name, "" for nobody, or None when the words are not a person."""
    text = " ".join(str(text or "").replace("*", "").split()).strip(" .,:")
    low = text.lower()
    if low in _ME_WORDS:
        return "yo"
    if _NOBODY.match(low) or low in _NOT_PEOPLE or "sin identificar" in low:
        return ""
    if VOICE_LABEL.match(text):
        return text
    if re.fullmatch(_NAME, text) and text.split()[0].lower() not in _NOT_NAMES:
        return text
    return None


def _entries(lines: list[str]) -> list[str]:
    """One text per bullet; an indented bullet or a following line belongs to the one above. Tables give one per row."""
    out: list[str] = []
    header: list[str] = []
    for raw in lines:
        if not raw.strip():
            header = []
            continue
        line = raw.strip()
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            if not header:
                header = [c.strip("* ").lower() for c in cells]
                continue
            parts = []
            for name, cell in zip(header, cells):
                if not cell or cell in ("-", "—"):
                    continue
                label = "Responsable: " if re.match(r"responsable|qui[eé]n|owner", name) else \
                    "Fecha: " if re.match(r"fecha|plazo|cu[aá]ndo|due", name) else ""
                parts.append(label + cell)
            out.append(" · ".join(parts))
            continue
        bullet = re.match(r"^(?:[-*+•]|\d+[.)])\s+(?:\[[ xX]\]\s+)?", line)
        nested = len(raw) - len(raw.lstrip()) >= 2
        text = line[bullet.end():] if bullet else line
        if out and (nested or (not bullet and not line.startswith("_"))):
            out[-1] += (" · " if bullet else " ") + text
        else:
            out.append(text)
    return [text for text in out if not re.fullmatch(r"[_*(]*(?:ningun[oa]s?|none|no hay.*|sin .{0,30}|no se .*)[_*).]*", text.strip(), re.I)]


def _agreement(text: str, day: date) -> dict:
    """One line of the minutes as {text, owner, counterpart, due_date, due_text, start_s, frames}."""
    text, at, frames = _marks(text)
    owner, counterpart, due_date, due_text = None, "", None, ""
    lead = re.match(rf"^(?:\*\*({_NAME}|[Yy]o)(?:\s*(?:→|->|a)\s*({_NAME}|[Yy]o))?:?\*\*\s*[:→–—-]?|({_NAME}|Yo)(?:\s*(?:→|->)\s*({_NAME}|[Yy]o))?:)\s+", text)
    if lead and _person(lead.group(1) or lead.group(3)) is not None:
        owner, counterpart = _person(lead.group(1) or lead.group(3)), _person(lead.group(2) or lead.group(4) or "-") or ""
        text = text[lead.end():]
    text = text.replace("**", "").replace("__", "")

    def date_in(words: str) -> bool:
        nonlocal due_date, due_text
        found = resolve_due(words, day)
        if found and due_date is None:
            due_date, due_text = found, " ".join(words.split()).strip(" .,:()")
        return bool(found)

    def in_brackets(match):
        nonlocal owner, due_text
        if _BEFORE.search(match.group(1)):
            return match.group(0)
        parts = [p.strip() for p in re.split(r"[,;·]|\s[-–—]\s", match.group(1)) if p.strip()]
        read = []
        for part in parts:
            labelled = _OWNER.search(part) or _DUE.search(part)
            words = labelled.group(1) if labelled else part
            who = _person(words)
            read.append(("who", who) if who is not None or _OWNER.search(part) else ("when", words) if resolve_due(words, day) else ("", part))
        if any(kind == "who" for kind, _ in read) and parts and len(parts) < 4:
            # Beside who does it goes when, also in words that name no day («esta tarde»).
            due_text = due_text or next((words for kind, words in read if kind == "" and len(words.split()) < 6), "")
            read = [(kind, value) for kind, value in read if kind and not (kind == "" and len(value.split()) < 6)]
        if not parts or any(kind == "" for kind, _ in read) or len(parts) > 3:
            return match.group(0)
        for kind, value in read:
            if kind == "who" and owner is None:
                owner = value or ""
            elif kind == "when":
                date_in(value)
        return ""

    text = re.sub(r"\(([^()]*)\)", in_brackets, text)
    kept = []
    for index, chunk in enumerate(_SPLIT.split(text)):
        chunk = chunk.strip()
        who, when = _OWNER.search(chunk), _DUE.search(chunk)
        if who:
            person = _person(re.split(r"\s+(?:y|para|antes|con)\s+", who.group(1).strip())[0])
            if person is not None:
                owner = person if owner is None else owner
                chunk = (chunk[:who.start()] + chunk[who.end():]).strip(" ,.:")
                when = _DUE.search(chunk)
        if when and date_in(when.group(1)):
            chunk = (chunk[:when.start()] + chunk[when.end():]).strip(" ,.:")
        elif when and _NOBODY.match(when.group(1).strip().lower()):
            chunk = (chunk[:when.start()] + chunk[when.end():]).strip(" ,.:")
        if index and chunk:
            person = _person(chunk)
            if person is not None and owner is None:
                owner, chunk = person, ""
            elif len(chunk) <= 40 and date_in(chunk) and not re.search(r"[a-záéíóúñ]{4,}\s+[a-záéíóúñ]{4,}\s+[a-záéíóúñ]{4,}", chunk.lower()):
                chunk = ""
        if chunk:
            kept.append(chunk)
    text = re.sub(r"\s+([.,;:])", r"\1", " · ".join(kept)).strip(" ·,;:")
    if due_date is None:
        words = due_text
        date_in(_BEFORE.sub(" ", text))
        due_text = "" if due_date else words
    return {"text": text[:1].upper() + text[1:], "owner": owner or "", "counterpart": counterpart if counterpart != owner else "",
            "due_date": due_date, "due_text": due_text[:120] if due_text != due_date else "", "start_s": at, "frames": frames}


def parse_minutes(markdown: str, day: date) -> dict:
    """The sections of written minutes. Unknown headings are left out; a text without headings is all summary."""
    sections: dict[str, list[str]] = {}
    current, title = "summary", ""
    for line in str(markdown or "").replace("\r\n", "\n").split("\n"):
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*#*$", line)
        if heading:
            if len(heading.group(1)) == 1:
                title = title or heading.group(2).strip()
                continue
            current = _section(heading.group(2))
            continue
        people = _PEOPLE.match(line) if current == "summary" else None
        if people:
            sections.setdefault("participants", []).append(people.group(1))
            continue
        if re.fullmatch(r"\s*_[^_]+_\s*", line):
            continue  # a note about how the minutes were written, not something of the meeting
        sections.setdefault(current, []).append(line)
    read = {name: [_agreement(text, day) for text in _entries(sections.get(name, []))] for name in ("decisions", "tasks")}
    read["rectifications"] = [dict(zip(("text", "start_s", "frames"), _marks(text.replace("**", "")))) for text in _entries(sections.get("rectifications", []))]
    plain = {name: [_marks(text)[0].replace("**", "") for text in _entries(sections.get(name, []))] for name in ("summary", "questions", "participants")}
    missing = [" ".join(text.split()) for text in _entries(sections.get("missing", []))]
    return {"title": title, "summary": plain["summary"], "questions": plain["questions"],
            "participants": [p for text in plain["participants"] for p in re.split(r"[,;]\s*|\s+(?:y|and)\s+", re.sub(r"\s*\([^)]*\)", "", text)) if p and not VOICE_LABEL.match(p)], "missing": missing,
            **{name: [item for item in items if item["text"]] for name, items in read.items()}}


# ------------------------------------------------------------------------------------------------ Baird's events --
def parse_events(events: list[dict]) -> dict:
    """The meeting behind Baird's events: start, transcript lines (the last version of each), marks and last minutes."""
    started = ended = None
    session, markdown, missing = "", "", []
    lines: dict[int, dict] = {}
    marks: list[dict] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        data = event.get("data") or {}
        session = str(event.get("session") or session)
        kind = event.get("type")
        if kind == "session" and data.get("state") == "live" and started is None:
            started = float(event.get("t0") or 0)
        elif kind == "session" and data.get("state") == "ended":
            started = float(event.get("t0") or started or 0) if started is None else started
            ended, missing = float(event.get("t1") or 0), data.get("missing") or []
        elif kind == "transcript" and data.get("final"):
            lines[data.get("utterance")] = {"t0": float(event["t0"]), "t1": float(event.get("t1") or event["t0"]), "channel": event.get("source"),
                                            "label": str(data.get("label") or ""), "text": " ".join(str(data.get("text") or "").split()),
                                            "frame": data.get("frame"), "parts": data.get("parts") or [], "out": bool(data.get("echo_of") or data.get("command") or data.get("discarded"))}
        elif kind == "mark":
            marks.append({"t0": float(event.get("t0") or 0), "note": str(data.get("note") or ""), "text": str(data.get("text") or ""), "frame": data.get("frame_then")})
        elif kind == "minutes" and data.get("markdown"):
            markdown = str(data["markdown"])
    if started is None:
        started = min((line["t0"] for line in lines.values()), default=None)
    kept = sorted((line for line in lines.values() if line["text"] and not line["out"]), key=lambda line: line["t0"])
    segments = []
    for line in kept:
        # Baird tells the voices of the call apart: a line where people change comes in parts, each with its moment.
        parts = [p for p in line["parts"] if p.get("text")] if len(line["parts"]) > 1 else []
        parts = [{"t0": float(p.get("t0") or line["t0"]), "label": str(p.get("label") or ""), "text": " ".join(str(p["text"]).split())} for p in parts] or [line]
        for part, after in zip(parts, [*parts[1:], None]):
            person = _person(part["label"])
            speaker = "yo" if line["channel"] == "mic" and person in (None, "", "yo") else person or "otros"
            start, end = max(0.0, part["t0"] - started), (after["t0"] if after else line["t1"]) - started
            segments.append({"start_s": round(start, 2), "end_s": round(max(start + 0.2, end), 2), "speaker": speaker,
                             "text": part["text"], "frame": line["frame"]})
    return {"ref": f"baird:{session}" if session else "", "started_at": started, "ended_at": ended, "segments": segments, "markdown": markdown,
            "marks": [{**mark, "start_s": round(max(0.0, mark["t0"] - started), 2)} for mark in marks] if started is not None else [],
            "missing": [f"{g.get('from')}–{g.get('to')}: {g.get('why')}" for g in missing if isinstance(g, dict)]}


def _jsonl(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue  # the last line of a meeting that was cut short
    return out


def _stamp(*texts: str) -> float | None:
    """The day and time minutes say in their title or file name ("14-12-2026 22:54", "2026-12-14 22.54")."""
    for text in texts:
        for pattern, order in ((r"(\d{4})-(\d{2})-(\d{2})[ T_]+(\d{1,2})[.:h](\d{2})", (0, 1, 2)), (r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})\D{1,5}(\d{1,2})[.:h](\d{2})", (2, 1, 0)),
                               (r"(\d{4})-(\d{2})-(\d{2})", (0, 1, 2)), (r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", (2, 1, 0))):
            found = re.search(pattern, text or "")
            if found:
                parts = [int(p) for p in found.groups()]
                try:
                    return datetime(parts[order[0]], parts[order[1]], parts[order[2]], *(parts[3:5] if len(parts) > 3 else ())).timestamp()
                except ValueError:
                    continue
    return None


def read_files(files: dict[str, bytes]) -> dict:
    """A meeting from loose files: ``{name: bytes}`` with the minutes (.md, .txt), ``events.jsonl`` and pictures."""
    bundle: dict = {"ref": "", "started_at": None, "ended_at": None, "segments": [], "markdown": "", "marks": [], "missing": []}
    names = {name.replace("\\", "/").rsplit("/", 1)[-1]: data for name, data in files.items()}
    for name, data in names.items():
        if name.lower().endswith(".jsonl"):
            bundle.update(parse_events(_jsonl(data.decode("utf-8", "replace"))))
    written = [name for name in names if name.lower().endswith((".md", ".markdown", ".txt"))]
    if written:
        name = sorted(written)[-1]
        bundle["markdown"] = names[name].decode("utf-8-sig", "replace")
        bundle["file"] = name
        if bundle["started_at"] is None:
            bundle["started_at"] = _stamp(bundle["markdown"].split("\n", 1)[0], name)
    if not bundle["markdown"].strip() and not bundle["segments"]:
        raise ImportProblem("No hay ni acta (.md) ni transcripción (events.jsonl) en lo que has elegido.")
    pictures = {name.rsplit(".", 1)[0].lower(): data for name, data in names.items() if name.lower().endswith((".jpg", ".jpeg", ".png"))}
    bundle["picture"] = pictures.get
    return bundle


def read_path(path: str) -> dict:
    """A meeting from this computer: Baird's folder, its ``events.jsonl`` or a minutes file."""
    source = Path(str(path).strip().strip('"')).expanduser()
    if not source.is_absolute() or not source.exists():
        raise ImportProblem(f"No encuentro {source}. Da la ruta completa de la carpeta de la reunión o del acta.")
    # A folder is told by what it is, not by its name: Baird's end in the time ("Reunión 2030-12-14 10.30").
    whole = source.is_dir()
    folder = source if whole else source.parent
    kind = "" if whole else source.suffix.lower()
    if not whole and kind not in (".jsonl", ".md", ".markdown", ".txt"):
        raise ImportProblem(f"{source.name} no es un acta: usa la carpeta de la reunión, su events.jsonl o un archivo .md.")
    files: dict[str, bytes] = {}
    events = source if kind == ".jsonl" else folder / "events.jsonl"
    if events.is_file():
        files["events.jsonl"] = events.read_bytes()
    written = [source] if kind in (".md", ".markdown", ".txt") else sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime)
    if written:
        files[written[-1].name] = written[-1].read_bytes()
    bundle = read_files(files)

    def picture(frame: str) -> bytes | None:
        for suffix in (".jpg", ".png"):
            file = folder / "frames" / f"{frame}{suffix}"
            if file.is_file():
                return file.read_bytes()
        return None

    return {**bundle, "picture": picture, "path": str(source)}


def read_baird() -> dict:
    """The last meeting of Baird's meeting mode, asked to the app (nothing there is started, stopped or changed)."""
    def ask(tool: str, arguments: dict, timeout: float = 60):
        answer = family.call("baird", tool, arguments, timeout=timeout)
        if not answer.get("ok") or not isinstance(answer.get("result"), dict):
            raise ImportProblem(f"Baird no respondió ({answer.get('error') or 'sin respuesta'}).")
        return answer["result"]

    events, since = [], 0
    while True:
        page = ask("meeting_events", {"since": since, "client": "talos", "types": ["session", "transcript", "mark", "minutes"]})
        events += page.get("events") or []
        if page.get("state") in ("live", "paused"):
            raise ImportProblem("La reunión de Baird sigue en marcha: termínala para traer su acta.")
        last = int(page.get("last") or 0)
        if last <= since or last >= int(page.get("total") or 0):
            break
        since = last
    if not events:
        raise ImportProblem("Baird no tiene ninguna reunión en memoria; si la guardaste, importa su carpeta.")
    bundle = parse_events(events)
    minutes = ask("meeting_minutes", {"wait_s": 90}, 120)
    bundle["markdown"] = str(minutes.get("markdown") or "") or bundle["markdown"]

    def picture(frame: str) -> bytes | None:
        answer = family.call("baird", "meeting_frame", {"frame": frame}, timeout=30)
        result = answer.get("result") if answer.get("ok") else None
        image = (result or {}).get("_image") or (result or {}).get("image") or {}
        data = image.get("data") if isinstance(image, dict) else None
        return base64.b64decode(data) if data else None

    return {**bundle, "picture": picture}


# ------------------------------------------------------------------------------------------------ into a session --
def _evidence(item: dict, segments: list[dict]) -> dict:
    """Where the agreement was said: the transcript line at its moment, or the one that shares most of its words."""
    at = item["start_s"]
    found = None
    if segments and at is not None:
        found = next((s for s in segments if int(s["start_s"]) == at), None) or \
            next((s for s in reversed(segments) if s["start_s"] <= at + 0.99), segments[0])
    elif segments:
        wanted = set(re.findall(r"\w{4,}", item["text"].lower()))
        scored = [(len(wanted & set(re.findall(r"\w{4,}", s["text"].lower()))), s) for s in segments] if wanted else []
        best = max(scored, key=lambda pair: pair[0], default=(0, None))
        found = best[1] if best[0] >= max(2, len(wanted) * 0.4) else None
    if found is None:
        return {"start_s": float(at or 0), "end_s": float(at or 0), "speaker": "", "quote": item["text"], "frames": item["frames"], "from_minutes": True}
    frames = item["frames"] or ([found["frame"]] if found.get("frame") else [])
    return {"start_s": found["start_s"], "end_s": found["end_s"], "speaker": found["speaker"], "quote": found["text"], "frames": frames}


def _minutes_from(bundle: dict, segments: list[dict], day: date) -> dict:
    read = parse_minutes(bundle["markdown"], day)
    tasks = list(read["tasks"])
    for item in read["decisions"]:  # an agreement with owner and day is also something to do, unless a task already says it
        if item["owner"] and item["due_date"] and not any(
                SequenceMatcher(None, item["text"].lower(), t["text"].lower(), autojunk=False).ratio() >= 0.6 for t in tasks):
            tasks.append(item)
    people = read["participants"] + [s["speaker"] for s in segments] + [t["owner"] for t in tasks] + [t["counterpart"] for t in tasks]
    participants = list(dict.fromkeys(p for p in people if p and p.lower() not in _ME_WORDS | {"otros", "s1"}))
    said = [{"text": item["text"], **({"start_s": item["start_s"]} if item["start_s"] is not None else {}), "frames": item["frames"]}
            for item in read["decisions"]]
    return {
        "summary": "\n".join(read["summary"]), "decisions": [item["text"] for item in read["decisions"]],
        "action_items": [{"owner": t["owner"], "action": t["text"], "counterpart": t["counterpart"], "due_date": t["due_date"],
                          "due_text": t["due_text"], "evidence": _evidence(t, segments)} for t in tasks],
        "open_questions": read["questions"], "participants": participants,
        "stats": {"acta": {"decisions": said, "missing": read["missing"] or bundle["missing"], "source": ORIGIN,
                           "rectifications": [{"text": r["text"], **({"start_s": r["start_s"]} if r["start_s"] is not None else {}), "frames": r["frames"]}
                                              for r in read["rectifications"]],
                           "marks": [{"text": m["note"] or m["text"], "start_s": m["start_s"], "frames": [m["frame"]] if m["frame"] else []}
                                     for m in bundle["marks"]]}},
    }


def _existing(svc, bundle: dict) -> dict | None:
    with svc.db.lock:
        row = svc.db.conn.execute("SELECT id FROM sessions WHERE source_ref=? AND source_ref<>''", (bundle["ref"],)).fetchone() if bundle["ref"] else None
        if row is None and bundle["started_at"]:  # the reviewed copy of a meeting already here only says when it was
            minute = bundle["started_at"] // 60 * 60
            row = svc.db.conn.execute("SELECT id FROM sessions WHERE origin=? AND started_at>=? AND started_at<? ORDER BY started_at LIMIT 1",
                                      (ORIGIN, minute, minute + 60)).fetchone()
    return svc.sessions.get(row["id"]) if row else None


def adopt(svc, bundle: dict, *, title: str = "", session_id: str = "", language: str = "es") -> dict:
    """Store the meeting, or a new version of its minutes when the session is already here."""
    session = svc.sessions.get(session_id) if session_id else _existing(svc, bundle)
    if session_id and session is None:
        raise LookupError(f"Unknown session: {session_id}")
    started = bundle["started_at"] or (session["started_at"] if session else time.time())
    segments = bundle["segments"]
    created = session is None
    if created:
        heading = re.sub(r"^acta(?:\s+de\s+la\s+reuni[oó]n)?(?:\s+del)?[\s:]*", "", parse_minutes(bundle["markdown"], date.fromtimestamp(started))["title"], flags=re.I)
        name = title or (heading if heading and not _stamp(heading) else f"Reunión {datetime.fromtimestamp(started).strftime('%d/%m/%Y %H:%M')}")
        session = svc.sessions.create(name, "meeting", True, True, language, origin=ORIGIN, status="done", started_at=started)
        end = bundle["ended_at"] or (started + max((s["end_s"] for s in segments), default=0))
        svc.sessions.update(session["id"], ended_at=end, duration_s=round(max(0.0, end - started), 2))
    elif title:
        svc.sessions.update(session["id"], title=title)
    sid = session["id"]
    if bundle["ref"]:
        with svc.db.lock:
            svc.db.conn.execute("UPDATE sessions SET source_ref=? WHERE id=?", (bundle["ref"], sid))
    if segments and (created or session["origin"] == ORIGIN):
        svc.sessions.replace_segments(sid, [Labelled(s["start_s"], s["end_s"], s["speaker"], s["text"], 1.0) for s in segments])
    elif not segments:
        segments = svc.sessions.segments(sid)
    out = {"session_id": sid, "uri": f"hoard://talos/minutes/{sid}", "created": created, "title": svc.sessions.get(sid)["title"],
           "segments": len(segments), "pictures": 0}
    if not bundle["markdown"].strip():
        out["minutes"] = "queued" if svc.minutes.schedule(sid) else "pending"
        return out
    minutes = {"session_id": sid, "model": "", "created_at": time.time(), **_minutes_from(bundle, segments, date.fromtimestamp(started))}
    out["pictures"] = _keep_pictures(svc, sid, minutes, bundle.get("picture"))
    out["revision"] = svc.minutes.store.save(minutes, "imported")
    out["action_items"] = len(minutes["action_items"])
    out["minutes"] = "ready"
    svc.minutes.announce(svc.sessions.get(sid), minutes)
    return out


def _keep_pictures(svc, sid: str, minutes: dict, picture) -> int:
    """Only the pictures the minutes cite are kept with the session; the rest stay where the meeting was recorded."""
    acta = minutes["stats"]["acta"]
    groups = [item["evidence"]["frames"] for item in minutes["action_items"]] + [x["frames"] for key in ("decisions", "rectifications", "marks") for x in acta[key]]
    folder = svc.sessions.session_dir(sid) / "frames"
    have = set()
    for frame in dict.fromkeys(f for group in groups for f in group):
        file = folder / f"{frame}.jpg"
        data = None if file.is_file() or picture is None else picture(frame)
        if data:
            folder.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        if file.is_file():
            have.add(frame)
    for group in groups:  # a picture that could not be read is not offered
        group[:] = [f for f in group if f in have]
    if not have:
        shutil.rmtree(folder, ignore_errors=True)
    return len(have)


def from_segments(svc, request: dict) -> dict:
    """``minutes_from_segments``: another app hands over a transcribed meeting. Same origin, same session."""
    from . import meeting_commitments as commitments

    request_id = str(request["request_id"])
    saved = commitments.replay(svc.db, request)
    if saved:
        return saved
    payload, origin, scope = request.get("payload") or {}, request.get("origin") or {}, request.get("scope") or {}
    uri = str(origin.get("uri") or "")
    segments = []
    for item in payload.get("segments") or []:
        text = " ".join(str(item.get("text") or "").split())
        if text:
            start = max(0, int(item.get("start_ms") or 0)) / 1000
            person = _person(item.get("speaker") or "")
            segments.append({"start_s": round(start, 2), "end_s": round(max(start + 0.2, int(item.get("end_ms") or 0) / 1000), 2),
                             "speaker": person or "otros", "text": text, "frame": None})
    if not uri or not segments:
        return {"status": "failed", "request_id": request_id, "code": "invalid", "detail": "origin.uri and at least one segment are needed.", "retryable": False}
    try:
        started = datetime.fromisoformat(str(payload.get("started_at") or "").replace("Z", "+00:00")).timestamp() if payload.get("started_at") else None
    except ValueError:
        started = None
    bundle = {"ref": uri, "started_at": started, "ended_at": None, "segments": sorted(segments, key=lambda s: s["start_s"]),
              "markdown": str(payload.get("markdown") or ""), "marks": [], "missing": [], "picture": None}
    language = str(payload.get("language") or "es").split("-")[0].lower()
    out = adopt(svc, bundle, title=str(payload.get("title") or "")[:200], language=language if language in ("es", "en") else "auto")
    sphere = {key: scope[key] for key in ("sphere", "project") if scope.get(key)}
    if sphere:
        svc.sessions.update(out["session_id"], **{**sphere, "sphere": sphere.get("sphere") if sphere.get("sphere") in ("personal", "work", "freelance") else None})
    response = {"status": "done", "request_id": request_id, "outputs": [], "details": out,
                "result": {"uri": out["uri"], "revision": str(out.get("revision") or origin.get("revision") or "1")}}
    return commitments.keep_receipt(svc.db, request, out["session_id"], response)


def picture_file(svc, session_id: str, frame: str) -> Path | None:
    if not re.fullmatch(r"f\d{1,6}", frame or ""):
        return None
    file = svc.sessions.session_dir(session_id) / "frames" / f"{frame}.jpg"
    return file if file.is_file() else None
