"""A transcript written elsewhere (subtitles, a call app's export, plain notes of who said what) turned into a session."""
from __future__ import annotations

import re
import time
from datetime import datetime

from funes_hoard.hoard_link.media.subs import subtitle_cues

from .merge import Labelled

ORIGIN = "transcript"
CHARS_PER_SECOND = 15.0
_CLOCK = re.compile(r"^[\[(]?(\d{1,2}):(\d{2})(?::(\d{2}))?(?:[.,]\d{1,3})?[\])]?\s*[-–—:]?\s*")
_NAME = re.compile(r"^(?:\*\*)?([^\W\d_][\w .'’-]{0,40}?)(?:\*\*)?\s*(?:[\[(](\d{1,2}):(\d{2})(?::(\d{2}))?[\])])?\s*:(?:\*\*)?\s+(?=\S)")
_NOT_NAMES = {"nota", "notas", "note", "notes", "acta", "resumen", "summary", "fecha", "date", "tema", "topic", "asunto", "ps", "pd", "http", "https"}


def _seconds(h_or_m, m_or_s, s=None) -> float:
    a, b = int(h_or_m), int(m_or_s)
    return a * 3600 + b * 60 + int(s) if s is not None else a * 60 + b


def _named(text: str) -> tuple[str, str]:
    found = _NAME.match(text)
    if found and found.group(1).strip().lower() not in _NOT_NAMES and len(found.group(1).split()) <= 4:
        return found.group(1).strip(), text[found.end():].strip()
    return "", text


def read_transcript(content: str) -> list[Labelled]:
    """The lines of a transcript with who says them and when. Text without times gets them from its length."""
    content = (content or "").lstrip("\ufeff").replace("\r\n", "\n")
    out: list[Labelled] = []
    if "-->" in content or content.lstrip().startswith(("WEBVTT", '{"wireMagic"')):
        for cue in subtitle_cues(content):
            speaker, text = (cue.speaker, cue.text) if cue.speaker else _named(" ".join(cue.text.split()))
            if text.strip():
                start = float(cue.start_s or 0)
                out.append(Labelled(round(start, 2), round(max(start + 0.2, float(cue.end_s or start + 2)), 2), speaker or "S1", " ".join(text.split()), 1.0))
        return out
    at, who = 0.0, ""
    timed = False
    for raw in content.split("\n"):
        line = re.sub(r"^\s*(?:[-*>]\s+|#+\s+)?", "", raw).strip().replace("`", "")
        if not line:
            continue
        clock = _CLOCK.match(line)
        if clock:
            at, timed = max(at, _seconds(*clock.groups())), True
            line = line[clock.end():].strip()
        named = _NAME.match(line)
        if named and named.group(2):
            at, timed = max(at, _seconds(*named.groups()[1:])), True
        speaker, text = _named(line)
        if speaker:
            who = speaker
        if not text:  # a line with only the time, or only the name: the words come below
            continue
        end = at + max(1.0, len(text) / CHARS_PER_SECOND)
        out.append(Labelled(round(at, 2), round(end, 2), who or "S1", text, 1.0))
        at = end
    if timed:  # a line lasts until the next one begins, not more
        for i in range(len(out) - 1):
            out[i].end_s = round(max(out[i].start_s + 0.2, min(out[i].end_s, out[i + 1].start_s) if out[i + 1].start_s > out[i].start_s else out[i].end_s), 2)
    return out


def import_transcript(svc, content: str, *, title: str = "", kind: str = "meeting", started_at: str = "", language: str = "auto") -> dict:
    """A session with that transcript and no sound; its minutes are written like those of any other meeting."""
    lines = read_transcript(content)
    if not lines:
        raise ValueError("There is no line of speech in that text.")
    try:
        started = datetime.fromisoformat(started_at.replace("Z", "+00:00")).timestamp() if started_at else time.time()
    except ValueError as error:
        raise ValueError("started_at must be an ISO date or date and time.") from error
    length = max(line.end_s for line in lines)
    session = svc.sessions.create(title, kind, mic=False, system=False, language=language, origin=ORIGIN, status="processing", started_at=started)
    svc.sessions.replace_segments(session["id"], lines)
    svc.sessions.update(session["id"], status="done", ended_at=started + length, duration_s=round(length, 2))
    svc.minutes.after_transcription(session["id"])
    svc.chapters.after_transcription(session["id"])
    return svc.sessions.get(session["id"])
