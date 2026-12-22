"""Tools exposed to the assistant. One list drives /api/agent/* and mcp_server.py."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from funes_hoard.hoard_link import agentkit
from funes_hoard.hoard_link.agentkit import Empty, Tool, ann as _ann
from funes_hoard.hoard_link.media.subs import to_srt

from .export import FORMATS, hms, render
from .importer import ALLOWED_EXT, MAX_UPLOAD_BYTES
from . import meeting_commitments, meeting_import, minutes_revisions
from .commitment_transfer import transfer_commitments
from .follow_up import follow_up
from .meeting_changes import edit_minutes
from .minutes import family_view
from .services import Services
from .timeparse import TIME_HELP, iso_local, parse_bound
from .transcript_text import import_transcript

AGENT_INSTRUCTIONS = """Funes Audio records the user's meetings, interviews and voice notes on their own PC and transcribes them locally.
Quote transcripts as transcripts: automatic speech recognition may contain errors, so never present a line as a verbatim fact and prefer "según la transcripción".
Always give timestamps (mm:ss) and the session title when citing what someone said; the user can jump to that moment.
Never summarise a session you have not read with scribe_transcript; scribe_sessions only gives titles and first lines. Page through long transcripts with from_s/to_s until you have read what the user asked about.
Speaker labels "yo" and "otros" come from the audio channel (microphone vs. system loopback): "otros" may be several people and "S1" is a single track with no speaker information. scribe_voices tells those voices apart: "Voz 2" is one person nobody has named yet, and a `maybe` name is a guess to ask about, with its confidence.
Never start a recording unless the user explicitly asks for it in the current message. When you start one, say clearly that recording has started and how to stop it (scribe_stop or the app). scribe_delete is permanent: confirm first.
Prefer scribe_search to find a topic across sessions, then scribe_transcript around the hit for context.
scribe_minutes gives the minutes (acta) of a transcribed session: summary, decisions, action items and open questions. They were written by a local model and checked against the transcript; every action item carries a literal quote with its time, so cite that quote and time, and say "según el acta" rather than presenting the summary as certain. status "no_model" means no local language model is available: say so, never write minutes yourself as if they were stored ones.
minutes_get gives the same minutes in a compact shape for other apps (title, date, attendees, action items with owner and due, summary).
scribe_import_file turns an audio or video file already on this computer into a session (the original is never moved or deleted); with wait_s it waits for the transcript.
scribe_chapters gives the chapters of a meeting (start time and short title of each topic, written by the global model and cleaned by code: every start is a real transcript line). Quote them as "capítulo" with their time. status "no_model" means no language model is available; "too_short" means under three minutes.
scribe_requirements reads a transcribed meeting with plain Spanish and English linguistic rules (no model) and sorts what was said into firm commitments, proposals, open questions (with who must answer), decisions and requirements, each with the exact cue, a confidence and the segment to play back. "podríamos", "could", "maybe", "intentaré" and conditionals are proposals, never commitments. format md gives a Markdown report, format commitments gives only the firm commitments in the exchange shape other apps import (proposals come back as rejected, with the reason). scribe_requirement_link ties a requirement or decision to a deliverable or decision id of an engagement (a free external reference; this is not a CRM).
When the user says who a voice is, name it with scribe_speaker (otros -> Marta); when a line was heard wrong, fix it with scribe_correct (line ids come from scribe_transcript). scribe_import_transcript makes a session from subtitles or from a transcript written elsewhere.
scribe_echo_check finds microphone lines that are the other side coming back through the speakers (apply=false only lists them; apply=true removes them from the transcript, which cannot be undone except by re-transcribing).
scribe_bench measures the configured transcription engine on hard recordings (overlapping speech, echo, music, silence) and returns a job; poll scribe_bench_status. It occupies the transcription lane for a minute or two."""

KindArg = Literal["meeting", "interview", "note", "other"]
LangArg = Literal["auto", "es", "en"]


class SessionsArgs(BaseModel):
    q: str | None = Field(None, max_length=200, description="Words in the title or transcript.")
    kind: KindArg | None = Field(None, description="meeting | interview | note | other")
    tag: str | None = Field(None, max_length=40)
    from_: str | None = Field(None, alias="from", description=f"Sessions started after this. {TIME_HELP}")
    to: str | None = Field(None, description=f"Sessions started before this. {TIME_HELP}")
    limit: int = Field(20, ge=1, le=100)
    model_config = {"populate_by_name": True}


class TranscriptArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    from_s: float | None = Field(None, ge=0, description="Start offset in seconds (page through long sessions).")
    to_s: float | None = Field(None, ge=0, description="End offset in seconds.")
    max_chars: int = Field(12000, ge=500, le=60000, description="Cut the page here; the reply tells you where to continue.")


class SearchArgs(BaseModel):
    q: str = Field(..., min_length=1, max_length=200, description="Words to find (all must appear; last word matches as prefix).")
    session_id: str | None = Field(None, max_length=64, description="Only this exact session id. Empty or omitted searches all sessions; an unknown id returns no matches.")
    kind: KindArg | None = None
    from_: str | None = Field(None, alias="from", description=f"Sessions started after this. {TIME_HELP}")
    to: str | None = Field(None, description=f"Sessions started before this. {TIME_HELP}")
    limit: int = Field(40, ge=1, le=200)
    model_config = {"populate_by_name": True}


class StartArgs(BaseModel):
    title: str = Field("", max_length=200)
    kind: KindArg = "meeting"
    mic: bool = Field(True, description="Capture the microphone (the user, labelled 'yo').")
    system: bool = Field(True, description="Capture system audio / loopback (the others, labelled 'otros'). Windows only.")
    language: LangArg = "auto"


class SessionIdArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)


class LineChange(BaseModel):
    id: int = Field(..., description="Number of the line (`id` in scribe_transcript)")
    text: str | None = Field(None, max_length=4000, description="What it really says; empty takes the line out")
    speaker: str | None = Field(None, max_length=60, description="Who says this line")


class CorrectArgs(BaseModel):
    session_id: str
    changes: list[LineChange] = Field(..., min_length=1, max_length=500)


class SpeakerArgs(BaseModel):
    session_id: str
    speaker: str = Field(..., min_length=1, max_length=60, description="The voice as the transcript calls it now (otros, S1, Voz 2, a name)")
    name: str = Field(..., min_length=1, max_length=60)
    uri: str = Field("", max_length=400, pattern=r"^(hoard://.*)?$", description="Address of the person in People, when known")
    remember: bool = Field(True, description="Recognise this voice in other recordings")


class VoicesArgs(BaseModel):
    session_id: str
    separate: bool = Field(True, description="Tell the voices apart if they are not yet; false only reads what there is")
    again: bool = Field(False, description="Do it once more even if they are already apart")
    not_person: str = Field("", max_length=60, description="A voice («Voz 2») whose proposed name is wrong")
    undo: bool = Field(False, description="Put the transcript back as it was before")
    wait_s: float = Field(60, ge=0, le=150)


class ImportTranscriptArgs(BaseModel):
    text: str = Field(..., min_length=1, max_length=2_000_000, description="SRT, WebVTT or plain text (`[mm:ss] Name: words`, `Name: words` or paragraphs)")
    title: str = Field("", max_length=200)
    kind: KindArg = "meeting"
    started_at: str = Field("", max_length=40, description="When it happened (ISO); now when empty")
    language: LangArg = "auto"


class NoteArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    notes: str = Field(..., min_length=1, max_length=20000, description="Text appended to the session notes.")


class TagArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    add: list[str] = Field(default_factory=list, description="Tags to add (lower-cased, deduplicated).")
    remove: list[str] = Field(default_factory=list)


class ExportArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    format: Literal["txt", "srt", "md"] = "md"


class MinutesArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    regenerate: bool = Field(False, description="Write the minutes again with the model even if some are stored (the old ones are replaced).")


class MinutesGetArgs(BaseModel):
    minutes_id: str = Field(..., min_length=1, max_length=64, description="Id of the meeting session whose minutes you want (the minutes_id of funes.minutes.ready).")
    generate: bool = Field(True, description="Write the minutes with the local model when none are stored. false only reads what is stored.")


class ImportFileArgs(BaseModel):
    path: str = Field(..., min_length=1, max_length=1024, description="Absolute path of an audio/video file on this computer (wav, mp3, m4a, mp4, mkv, webm...).")
    title: str = Field("", max_length=200)
    kind: KindArg = "other"
    language: LangArg = "auto"
    wait_s: float = Field(0, ge=0, le=3600, description="Seconds to wait for the transcription to finish. 0 returns the session at once; poll scribe_sessions or scribe_transcript later.")


class ChaptersArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    regenerate: bool = Field(False, description="Ask the model again even if chapters are stored (the old ones are replaced).")


class RequirementsArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    format: Literal["json", "md", "commitments"] = Field("json", description="json: every item; md: a Markdown report as text; commitments: only the firm commitments in the shape other apps import, plus the rejected ones with the reason.")
    kinds: list[Literal["commitment", "proposal", "question", "decision", "requirement"]] | None = Field(None, description="Only these kinds. Empty: all five.")
    min_confidence: float = Field(0.0, ge=0, le=1, description="Drop items below this confidence.")
    language: Literal["auto", "es", "en"] = Field("auto", description="Rule set to apply. auto applies both, so mixed Spanish/English meetings work.")
    locale: Literal["es", "en"] = Field("es", description="Language of the Markdown headings (format md).")
    engagement_ref: str | None = Field(None, max_length=200, description="Keep only the items linked to this engagement or reference id.")


class FollowUpArgs(BaseModel):
    project: str | None = None
    state: Literal["all", "open", "resolved"] = "open"


class FollowUpSetArgs(BaseModel):
    session_id: str
    item_id: str
    resolved: bool


class CommitmentTransferArgs(BaseModel):
    session_id: str
    min_confidence: float = 0.0
    language: Literal["auto", "es", "en"] = "auto"


class MinutesCommitmentsSendArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    item_ids: list[str] | None = Field(None, max_length=50, description="Only these action items (ids from scribe_minutes). Default: every firm commitment.")


class ActionDueArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    item_id: str = Field(..., min_length=1, max_length=64, description="Id of the action item (scribe_minutes gives it).")
    due: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="Corrected day, YYYY-MM-DD.")


class ActionCorrectArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    item_id: str = Field(..., min_length=1, max_length=64, description="Id of the action item (scribe_minutes gives it).")
    due: str | None = Field(None, pattern=r"^(\d{4}-\d{2}-\d{2})?$", description="Corrected day, YYYY-MM-DD; empty text removes it.")
    owner: str | None = Field(None, max_length=80, description="Who does it: a name, or yo for the user; empty text leaves nobody.")
    counterpart: str | None = Field(None, max_length=80, description="Who it is for.")
    action: str | None = Field(None, max_length=300, description="Corrected words of the agreement.")


class ActionChange(BaseModel):
    id: str | None = Field(None, max_length=64, description="The agreement to change (from scribe_minutes or minutes_get). Without it, a new one.")
    action: str | None = Field(None, max_length=300)
    owner: str | None = Field(None, max_length=80, description="yo for the user")
    counterpart: str | None = Field(None, max_length=80)
    due: str | None = Field(None, max_length=120, description="YYYY-MM-DD or the words said («el viernes»); empty clears it")
    quote: str | None = Field(None, max_length=1000, description="Exact words of the transcript that show it")
    remove: bool = False


class MinutesEditArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    summary: list[str] | None = Field(None, max_length=40, description="The whole summary, one line each")
    decisions: list[str] | None = Field(None, max_length=60, description="All the decisions as they must stay")
    open_questions: list[str] | None = Field(None, max_length=60)
    participants: list[str] | None = Field(None, max_length=60)
    actions: list[ActionChange] | None = Field(None, max_length=100)
    replace_actions: bool = Field(False, description="True: agreements not listed in `actions` go away")


class MinutesRevisionArgs(BaseModel):
    minutes_id: str = Field(..., min_length=1, max_length=64)
    revision: int | None = Field(None, ge=1, description="Version number. Default: the current one.")
    list_all: bool = Field(False, description="Also list every version with what each one changed and where it was filed.")


class MinutesArchiveArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    dossier: str = Field("", max_length=200, description="Existing Kafka dossier (id or hoard://kafka/dossier address). Default: the dossier of this meeting, created the first time.")


class MeetingImportArgs(BaseModel):
    path: str = Field("", max_length=1024, description="Absolute path of the meeting folder, its events.jsonl or a minutes file (.md). Empty: the last meeting of Baird's meeting mode.")
    session_id: str = Field("", max_length=64, description="Write the imported minutes as a new version of this session. Default: the session of the same meeting, or a new one.")
    title: str = Field("", max_length=200)


class SegmentsArgs(BaseModel):
    v: Literal[1] = 1
    request_id: str = Field(..., min_length=1, max_length=120, description="Reused for a retry.")
    flow_id: str = ""
    origin: dict = Field(..., description="The recording or meeting the segments come from {uri, revision}. The same origin updates the same session.")
    scope: dict = Field(default_factory=dict, description="{sphere personal|work|freelance, project}.")
    project: dict | None = None
    payload: dict = Field(..., description="{segments: [{key, start_ms, end_ms, text, speaker}], language, media (optional), title, started_at (ISO), markdown (optional, minutes already written)}.")


class AgendaChangeArgs(BaseModel):
    v: Literal[1] = 1
    request_id: str = Field(..., min_length=1, max_length=120, description="Reused for a retry.")
    flow_id: str = ""
    origin: dict = Field(..., description="The record that changed in the sending app {uri, revision}.")
    scope: dict = Field(default_factory=dict)
    project: dict | None = None
    payload: dict = Field(..., description="{key, start (date or date-time), end, state planned|done|cancelled, original {uri, locator, revision}}.")


class DeliveryGetArgs(BaseModel):
    request_id: str = Field(..., min_length=1, max_length=120)


class RequirementLinkArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    item_id: str = Field(..., min_length=1, max_length=64, description="The id of a requirement or decision from scribe_requirements.")
    ref: str = Field(..., min_length=1, max_length=200, description="Free external id of the deliverable or decision it belongs to (a ticket, a document, a contract clause).")
    ref_kind: Literal["deliverable", "decision"] = "deliverable"
    engagement: str = Field("", max_length=200, description="Free id of the engagement (optional).")
    remove: bool = Field(False, description="Remove this link instead of adding it.")


class EchoCheckArgs(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    apply: bool = Field(False, description="false (default) only lists the echo lines; true deletes them from the stored transcript.")


class BenchArgs(BaseModel):
    cases: list[str] | None = Field(None, max_length=8, description="Cases to run (call, call-speakers, music, silence). Empty: all of them.")
    language: str = Field("auto", max_length=12, description="'auto' or a language code; the recordings are in English.")
    wait_s: float = Field(0, ge=0, le=150, description="Seconds to wait for the result (max 150). 0 returns {job_id, status} at once.")


class BenchStatusArgs(BaseModel):
    job_id: str | None = Field(None, max_length=64, description="Job returned by scribe_bench. Empty: the last saved result.")
    wait_s: float = Field(0, ge=0, le=150, description="Seconds to wait for the job to finish (max 150).")


class TranscribeFileArgs(BaseModel):
    path: str = Field(..., min_length=1, max_length=1024, description="Absolute path of an audio/video file on this computer (wav, mp3, m4a, mp4, mkv, webm...). Paths, never bytes.")
    language: str = Field("auto", max_length=12, description="'auto' (detect it) or a language code such as 'es' or 'en'.")
    model: str | None = Field(None, max_length=60, description="Whisper size (tiny, base, small, medium, large-v3...). Empty: the one Funes is configured with.")
    engine: Literal["auto", "whisper", "whistle"] = Field("auto", description="auto (the settings decide), whisper (faster-whisper) or whistle (the small CPU engine: ~17 MB, Spanish, English, German, French, Italian, Dutch, Polish).")
    word_timestamps: bool = Field(True, description="Timestamp every word.")
    initial_prompt: str = Field("", max_length=1000, description="Names and jargon to prime the model with.")
    vad: bool = Field(True, description="Skip silence before decoding.")
    wait_s: float = Field(0, ge=0, le=150, description="Seconds to wait for the job (max 150). 0 returns {job_id, status} at once; poll transcribe_status.")


class TranscribeStatusArgs(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=64)
    wait_s: float = Field(0, ge=0, le=150, description="Seconds to wait for the job to finish (max 150).")
    format: Literal["segments", "srt"] = Field("segments", description="srt: the finished job as SubRip subtitles in `srt`, instead of `segments`.")


class TranscribeCancelArgs(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=64)


def _session_brief(svc: Services, s: dict) -> dict:
    return {
        "id": s["id"],
        "title": s["title"],
        "kind": s["kind"],
        "status": s["status"],
        "started_at": iso_local(s["started_at"]),
        "duration": hms(s["duration_s"]),
        "duration_s": s["duration_s"],
        "sources": s["sources"],
        "tags": s["tags"],
        "first_line": svc.sessions.first_line(s["id"]),
        "no_speech": bool(s.get("stats", {}).get("no_speech")),
    }


def _require(svc: Services, session_id: str) -> dict:
    session = svc.sessions.get(session_id)
    if session is None:
        raise LookupError(f"Unknown session: {session_id}")
    return session


def run_status(svc: Services, _: Empty):
    st = svc.status()
    return {
        "recording": st["recording"],
        "backend": st["backend"],
        "devices": {"mic": [d["name"] for d in st["devices"]["mic"]], "system": [d["name"] for d in st["devices"]["system"]]},
        "transcriber": st["transcriber"],
        "queue_depth": st["queue_depth"],
        "sessions_total": st["sessions_total"],
        "last_error": st["last_error"],
    }


def run_sessions(svc: Services, a: SessionsArgs):
    rows = svc.sessions.list(a.q or "", a.kind, a.tag, parse_bound(a.from_), parse_bound(a.to, end=True), limit=a.limit)
    return {"total": len(rows), "sessions": [_session_brief(svc, s) for s in rows]}


def run_transcript(svc: Services, a: TranscriptArgs):
    session = _require(svc, a.session_id)
    segments = svc.sessions.segments(a.session_id, a.from_s, a.to_s)
    lines, used, next_from = [], 0, None
    for seg in segments:
        line = {"id": seg["id"], "t": hms(seg["start_s"]), "start_s": seg["start_s"], "end_s": seg["end_s"], "speaker": seg["speaker"], "text": seg["text"], "live": seg["live"]}
        cost = len(seg["text"]) + 24
        if used + cost > a.max_chars and lines:
            next_from = seg["start_s"]
            break
        lines.append(line)
        used += cost
    return {
        "session": _session_brief(svc, session),
        "status": session["status"],
        "notes": session["notes"],
        "segments": lines,
        "next_from_s": next_from,
        "note": ("No speech was detected in this session (silence or noise only); there is nothing to quote. " if session.get("stats", {}).get("no_speech") else "")
        + "yo = microphone and otros = system audio come from the audio channel; «Voz 2» is one voice of the others, told apart by its sound and not named yet. Live segments are provisional; segments with hallucination signals were dropped.",
    }


def run_search(svc: Services, a: SearchArgs):
    result = svc.sessions.search(a.q, a.kind, parse_bound(a.from_), parse_bound(a.to, end=True), limit=a.limit, session_id=a.session_id)
    for entry in result["sessions"]:
        entry["session"]["started_at"] = iso_local(entry["session"]["started_at"])
        for hit in entry["hits"]:
            hit["t"] = hms(hit["start_s"])
    return result


def run_start(svc: Services, a: StartArgs):
    session = svc.recorder.start(a.title, a.kind, a.mic, a.system, a.language)
    return {"started": True, "session": _session_brief(svc, session), "message": f"Recording '{session['title']}' has started (tracks: {', '.join(svc.recorder.current.tracks) if svc.recorder.current else ''}). Stop it with scribe_stop session_id={session['id']} or from the app."}


def run_stop(svc: Services, a: SessionIdArgs):
    session = svc.recorder.stop(a.session_id)
    return {"stopped": True, "session": _session_brief(svc, session), "message": "Recording stopped; the final transcription is running in the background. Read it with scribe_transcript when status is done."}


def run_correct(svc: Services, a: CorrectArgs):
    _require(svc, a.session_id)
    before = svc.sessions.correct_segments(a.session_id, [c.model_dump(exclude_none=True) for c in a.changes])
    return {"session_id": a.session_id, "changed": len(before), "before": [{k: s[k] for k in ("id", "start_s", "end_s", "speaker", "text")} for s in before]}


def run_speaker(svc: Services, a: SpeakerArgs):
    _require(svc, a.session_id)
    changed = svc.voices.name(a.session_id, a.speaker, a.name, uri=a.uri or None, remember=a.remember)
    return {"session_id": a.session_id, "speaker": a.speaker, "name": a.name, "changed": changed}


def run_voices(svc: Services, a: VoicesArgs):
    _require(svc, a.session_id)
    if a.not_person:
        return svc.voices.refuse(a.session_id, a.not_person)
    if a.undo:
        return svc.voices.undo(a.session_id)
    view = svc.voices.view(a.session_id)
    if a.separate and view["state"] in ("none", "failed") or a.separate and a.again:
        view = svc.voices.schedule(a.session_id)
    limit = time.monotonic() + a.wait_s
    while view["state"] == "working" and time.monotonic() < limit:
        time.sleep(0.3)
        view = svc.voices.view(a.session_id)
    return view


def run_import_transcript(svc: Services, a: ImportTranscriptArgs):
    session = import_transcript(svc, a.text, title=a.title, kind=a.kind, started_at=a.started_at, language=a.language)
    return {"session": _session_brief(svc, session), "status": session["status"], "lines": len(svc.sessions.segments(session["id"]))}


def run_note(svc: Services, a: NoteArgs):
    _require(svc, a.session_id)
    session, existing = svc.sessions.append_notes_once(a.session_id, a.notes)
    return {"ok": True, "notes": session["notes"], "existing": existing}


def run_tag(svc: Services, a: TagArgs):
    _require(svc, a.session_id)
    updated = svc.sessions.change_tags(a.session_id, a.add, a.remove)
    return {"ok": True, "tags": updated["tags"]}


def run_export(svc: Services, a: ExportArgs):
    session = _require(svc, a.session_id)
    stored = svc.chapters.get(a.session_id)
    return {"format": a.format, "text": render(a.format, session, svc.sessions.segments(a.session_id), svc.minutes.get(a.session_id) if a.format == "md" else None,
                                               stored["chapters"] if stored and a.format in ("md", "txt") else None)}


def _agent_minutes(minutes: dict) -> dict:
    """The minutes as the assistant should read them: local ISO time, hh:mm:ss marks next to the seconds."""
    out = dict(minutes)
    out["started_at"] = iso_local(minutes.get("started_at"))
    out["created_at"] = iso_local(minutes.get("created_at"))
    out["action_items"] = [{**item, "evidence": {**item["evidence"], "t": hms(item["evidence"]["start_s"])}}
                           for item in meeting_commitments.with_ids(minutes.get("action_items", []))]
    return out


def run_minutes(svc: Services, a: MinutesArgs):
    _require(svc, a.session_id)
    result = svc.minutes.generate(a.session_id, regenerate=a.regenerate)
    if result.get("minutes"):
        result["minutes"] = _agent_minutes(result["minutes"])
    return {"session_id": a.session_id, **result}


def run_minutes_get(svc: Services, a: MinutesGetArgs):
    """The minutes in the family's shape: title, date, attendees, action items with owner and due, summary."""
    _require(svc, a.minutes_id)
    if a.generate:
        result = svc.minutes.generate(a.minutes_id)
    else:
        stored = svc.minutes.get(a.minutes_id)
        result = {"status": "ready", "cached": True, "minutes": stored} if stored else {"status": "not_generated", "detail": "No minutes are stored for this session; call again with generate=true."}
    if result.get("status") != "ready" or not result.get("minutes"):
        return {"ok": False, "status": result.get("status", "error"), "minutes_id": a.minutes_id, "detail": result.get("detail", "")}
    return {"ok": True, "status": "ready", "cached": bool(result.get("cached")), **family_view(a.minutes_id, result["minutes"])}


def run_chapters(svc: Services, a: ChaptersArgs):
    _require(svc, a.session_id)
    result = svc.chapters.generate(a.session_id, regenerate=a.regenerate)
    if result.get("chapters"):
        result["chapters"] = [{"t": hms(c["start_s"]), **c} for c in result["chapters"]]
        result["created_at"] = iso_local(result.get("created_at"))
    return result


def run_follow_up(svc: Services, a: FollowUpArgs):
    return follow_up(svc.db, project=a.project, state=a.state)


def run_follow_up_set(svc: Services, a: FollowUpSetArgs):
    return meeting_commitments.resolve(svc, a.session_id, a.item_id, a.resolved)


def run_commitment_transfer(svc: Services, a: CommitmentTransferArgs):
    return transfer_commitments(svc.requirements, a.session_id, min_confidence=a.min_confidence, language=a.language)


def run_minutes_commitments_send(svc: Services, a: MinutesCommitmentsSendArgs):
    _require(svc, a.session_id)
    return meeting_commitments.send(svc, a.session_id, item_ids=a.item_ids)


def run_action_due(svc: Services, a: ActionDueArgs):
    _require(svc, a.session_id)
    return meeting_commitments.set_due(svc, a.session_id, a.item_id, a.due)


def run_action_correct(svc: Services, a: ActionCorrectArgs):
    _require(svc, a.session_id)
    return meeting_commitments.correct(svc, a.session_id, a.item_id, {"due": a.due, "owner": a.owner, "counterpart": a.counterpart, "action": a.action})


def run_minutes_edit(svc: Services, a: MinutesEditArgs):
    return edit_minutes(svc, a.session_id, summary=a.summary, decisions=a.decisions, questions=a.open_questions, participants=a.participants,
                        actions=[c.model_dump() for c in a.actions] if a.actions is not None else None, replace_actions=a.replace_actions)


def run_minutes_revision(svc: Services, a: MinutesRevisionArgs):
    _require(svc, a.minutes_id)
    version = meeting_commitments.revision_text(svc, a.minutes_id, a.revision)
    version.pop("content")
    if a.list_all:
        version["revisions"] = [{**row, "created_at": iso_local(row["created_at"])} for row in minutes_revisions.listing(svc.db, a.minutes_id)]
    return version


def run_minutes_archive(svc: Services, a: MinutesArchiveArgs):
    _require(svc, a.session_id)
    return meeting_commitments.archive(svc, a.session_id, a.dossier.strip())


def run_meeting_import(svc: Services, a: MeetingImportArgs):
    bundle = meeting_import.read_path(a.path) if a.path.strip() else meeting_import.read_baird()
    return meeting_import.adopt(svc, bundle, title=a.title.strip(), session_id=a.session_id.strip())


def run_minutes_from_segments(svc: Services, a: SegmentsArgs):
    return meeting_import.from_segments(svc, a.model_dump(exclude_none=True))


def run_agenda_apply_change(svc: Services, a: AgendaChangeArgs):
    return meeting_commitments.apply_change(svc, a.model_dump(exclude_none=True))


def run_delivery_get(svc: Services, a: DeliveryGetArgs):
    return meeting_commitments.delivery_get(svc.db, a.request_id)


def run_requirements(svc: Services, a: RequirementsArgs):
    _require(svc, a.session_id)
    options = {"lang": a.language, "min_confidence": a.min_confidence, "kinds": a.kinds, "engagement_ref": a.engagement_ref}
    if a.format == "md":
        return {"format": "md", "session_id": a.session_id, "text": svc.requirements.export(a.session_id, "md", locale=a.locale, **options)}
    if a.format == "commitments":
        return svc.requirements.importable_commitments(a.session_id, lang=a.language, min_confidence=a.min_confidence)
    return svc.requirements.analyze(a.session_id, **options)


def run_requirement_link(svc: Services, a: RequirementLinkArgs):
    _require(svc, a.session_id)
    return svc.requirements.link(a.session_id, a.item_id, a.ref, a.ref_kind, a.engagement, a.remove)


def run_echo_check(svc: Services, a: EchoCheckArgs):
    from .echo import find_echo
    from .pipeline import load_tracks

    session = _require(svc, a.session_id)
    if svc.recorder.current and svc.recorder.current.session_id == a.session_id:
        raise ValueError("Stop the recording before checking it.")
    segments = svc.sessions.segments(a.session_id)
    mine = [s for s in segments if s["speaker"] == "yo"]
    theirs = [s for s in segments if s["speaker"] == "otros"]
    if not mine or not theirs:
        return {"session_id": a.session_id, "echo": [], "removed": 0, "applied": False,
                "note": "Echo needs both sides in the transcript (microphone «yo» and system «otros»); this session has " + ("no microphone lines." if not mine else "no system lines.")}
    tracks = load_tracks(svc.sessions.session_dir(a.session_id))
    verdicts = find_echo([(s["start_s"], s["end_s"], s["text"]) for s in mine], [(s["start_s"], s["end_s"], s["text"]) for s in theirs],
                         tracks.get("mic"), tracks.get("system"))
    found = [{"segment_id": s["id"], "t": hms(s["start_s"]), "start_s": s["start_s"], "text": s["text"], "reason": v}
             for s, v in zip(mine, verdicts) if v]
    removed = svc.sessions.delete_segments(a.session_id, [f["segment_id"] for f in found]) if a.apply and found else 0
    audio_note = "" if "mic" in tracks and "system" in tracks else " The audio tracks are not on disk, so only the word rule was applied."
    return {"session_id": a.session_id, "checked": len(mine), "echo": found, "removed": removed, "applied": bool(a.apply),
            "note": (f"{removed} echo lines removed. Minutes and chapters written before this still describe the old text; regenerate them if you need them." if removed
                     else "No echo lines found." if not found else "Nothing was changed; call again with apply=true to remove these lines.") + audio_note}


def run_bench(svc: Services, a: BenchArgs):
    job = svc.bench.start(a.cases, a.language)
    return svc.bench.status(job["job_id"], a.wait_s) if a.wait_s else job


def run_bench_status(svc: Services, a: BenchStatusArgs):
    if a.job_id:
        return svc.bench.status(a.job_id, a.wait_s)
    return {"running": svc.bench.running(), "last": svc.bench.last()}


TRANSCRIPT_TEXT_MAX_CHARS = 60000


def run_import_file(svc: Services, a: ImportFileArgs):
    source = Path(a.path).expanduser()
    if not source.is_absolute():
        raise ValueError("path must be absolute (for example C:\\Users\\me\\Videos\\clase.mp4).")
    if not source.exists():
        raise ValueError(f"No such file: {source}")
    if not source.is_file():
        raise ValueError(f"Not a file: {source}")
    if source.suffix.lower() not in ALLOWED_EXT:
        raise ValueError(f"Unsupported file type {source.suffix.lower() or '(none)'}; allowed: {', '.join(sorted(ALLOWED_EXT))}.")
    size = source.stat().st_size
    if size == 0:
        raise ValueError("The file is empty.")
    if size > MAX_UPLOAD_BYTES:
        raise ValueError(f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB, the import limit.")
    session = svc.importer.import_file(source, source.name, a.title, a.kind, a.language, keep_source=True)
    sid = session["id"]
    deadline = time.monotonic() + a.wait_s
    while a.wait_s > 0 and time.monotonic() < deadline:
        current = svc.sessions.get(sid)
        if current is None or current["status"] in ("done", "failed"):
            break
        time.sleep(0.25)
    session = svc.sessions.get(sid)
    status = session["status"]
    out: dict[str, Any] = {"session": _session_brief(svc, session), "status": status}
    if status == "failed":
        out["error"] = session["error"]
    if a.wait_s <= 0:
        out["message"] = f"Imported; the transcription runs in the background. Read it with scribe_transcript session_id={sid} when status is done."
        return out
    if status == "processing":
        out["message"] = f"Still transcribing after {a.wait_s:g} s. Read it later with scribe_transcript session_id={sid}."
        return out
    if status == "done":
        text, used, next_from = [], 0, None
        for seg in svc.sessions.segments(sid):
            speaker = "" if seg["speaker"] == "S1" else f"{seg['speaker']}: "
            line = f"[{hms(seg['start_s'])}] {speaker}{seg['text']}"
            if used + len(line) + 1 > TRANSCRIPT_TEXT_MAX_CHARS and text:
                next_from = seg["start_s"]
                break
            text.append(line)
            used += len(line) + 1
        out["transcript_text"] = "\n".join(text)
        out["segments"] = len(svc.sessions.segments(sid))
        out["next_from_s"] = next_from
        if next_from is not None:
            out["message"] = f"The transcript was cut at {hms(next_from)}; continue with scribe_transcript session_id={sid} from_s={next_from}."
        elif not text:
            out["message"] = "No speech was detected in the file."
    return out


def run_transcribe_file(svc: Services, a: TranscribeFileArgs):
    return svc.stt.submit(a.path, a.language, a.model, a.word_timestamps, a.initial_prompt, a.vad, a.wait_s, a.engine)


def run_transcribe_engines(svc: Services, _: Empty):
    return svc.stt.engines()


def run_transcribe_status(svc: Services, a: TranscribeStatusArgs):
    view = svc.stt.status(a.job_id, a.wait_s)
    if a.format == "srt" and view.get("status") == "done":
        view = {**view, "srt": to_srt(view.pop("segments", None) or [], min_duration_s=0.5)}
    return view


def run_transcribe_cancel(svc: Services, a: TranscribeCancelArgs):
    return svc.stt.cancel(a.job_id)


def run_delete(svc: Services, a: SessionIdArgs):
    _require(svc, a.session_id)
    if svc.recorder.current and svc.recorder.current.session_id == a.session_id:
        raise ValueError("Stop the recording before deleting it.")
    return {"deleted": svc.sessions.delete(a.session_id)}


TOOLS: list[Tool] = [
    Tool("scribe_status", "Is a recording in progress? Backend, devices, model and queue. Keywords: estado, grabando, micrófono.\nWhether a recording is in progress (title, elapsed time, tracks), which audio backend and devices exist, the transcription model and its download state, and queue depth.\nSinónimos: estado, grabando, está grabando, micrófono, modelo, transcripción, dispositivos.", Empty, _ann(True), run_status),
    Tool("scribe_sessions", "List recorded sessions newest first, with filters. Keywords: reuniones, grabaciones, sesiones, notas de voz.\nList recorded sessions (meetings, interviews, voice notes, imports) newest first with title, when, duration, kind, tags and the first transcribed line. Filter by words, kind, tag and dates.\nSinónimos: reunión, entrevista, llamada, nota de voz, sesiones, grabaciones, qué reuniones, ayer, esta semana, lista.", SessionsArgs, _ann(True), run_sessions),
    Tool("scribe_transcript", "Transcript of one session with speakers and timestamps, paginated. Keywords: transcripción, qué se dijo.\nTranscript of one session with speaker labels (yo/otros from the audio channel) and timestamps, paginated by time (from_s/to_s, next_from_s). Read it before summarising or quoting a session.\nSinónimos: transcripción, qué dijeron, qué se dijo, leer la reunión, hablaron de, entrevista, llamada. (Para el acta o los acuerdos usa scribe_minutes.)", TranscriptArgs, _ann(True), run_transcript),
    Tool("scribe_search", "Search every transcript by words, grouped by session. Keywords: cuándo hablamos de, buscar en reuniones.\nFull-text search across every transcript: hits grouped by session with time offset, speaker and a snippet. Best first step for 'when did we talk about X'.\nSinónimos: buscar, hablaron de, cuándo dijimos, salario, presupuesto, mencionaron, en qué reunión, reunión, entrevista, transcripción.", SearchArgs, _ann(True), run_search),
    Tool("scribe_start", "Start recording a new session (only when the user asks now). Keywords: graba, empieza a grabar, reunión.\nStart recording a new session (microphone = 'yo', system audio = 'otros'). Only when the user explicitly asks in the current message; not destructive. Tell the user recording has started and that scribe_stop stops it.\nSinónimos: grabar, empieza a grabar, graba la reunión, graba la entrevista, nota de voz, grabación, llamada.", StartArgs, _ann(False, False, False), run_start),
    Tool("scribe_stop", "Stop the recording in progress; the final transcription runs in the background and replaces the live one.\nSinónimos: parar, detener, deja de grabar, termina la grabación, fin de la reunión.", SessionIdArgs, _ann(False, False, True), run_stop),
    Tool("scribe_correct", "Correct lines of a transcript: what they say or who says them. Corregir la transcripción.\nChanges the words or the speaker of the given lines (ids come from scribe_transcript); an empty text takes the line out. The answer carries how they were. Search, exports and new minutes use the corrected text; transcribing the session again replaces it.\nSinónimos: corregir transcripción, está mal transcrito, quien habla es, cambiar una frase, error de transcripción.", CorrectArgs, _ann(False, False, True), run_correct),
    Tool("scribe_speaker", "Give a voice its name in a whole transcript (otros -> Marta). Poner nombre a quien habla.\nRenames one speaker in every line of the session and in the quotes of its minutes. Two voices with the same name become one.\nSinónimos: quién habla, renombrar hablante, ese es, la otra voz es, poner nombre a la voz.", SpeakerArgs, _ann(False, False, True), run_speaker),
    Tool("scribe_voices", "Tell the voices of a recording apart and say who each one may be. Separar las voces, quién habla.\nThe lines of «otros» (or of a single track) become «Voz 1», «Voz 2»…, cut where people change, and each voice that sounds like somebody named before comes with `maybe` {name, confidence}: a question for the person, never a fact. Name a voice with scribe_speaker and it is remembered for the next recordings; not_person takes a wrong proposal away; undo puts the transcript back. Runs in Boltagon on this computer, without internet; about a minute and a half for an hour of sound.\nSinónimos: quién dijo qué, separar hablantes, diarización, de quién es la voz, varias personas en otros.", VoicesArgs, _ann(False, False, True), run_voices),
    Tool("scribe_import_transcript", "Create a session from a transcript written elsewhere: SRT, WebVTT or `Name: words` text. Importar una transcripción.\nKeeps times and speakers when the text has them. The session has no sound; it can be searched, summarised into minutes and exported like any other.\nSinónimos: importar transcripción, subtítulos, srt, vtt, transcripción de la llamada, notas de quién dijo qué, chat de la reunión.", ImportTranscriptArgs, _ann(False, False, False), run_import_transcript),
    Tool("scribe_note", "Append text to a session's notes (decisions, action items, a summary the user approved).\nAn identical trailing note is returned with existing=true instead of appended again.\nSinónimos: nota, apunta, añade a las notas, apuntes de la sesión.", NoteArgs, _ann(False, False, True), run_note),
    Tool("scribe_tag", "Add or remove tags on a session (idempotent: existing tags are kept once).\nSinónimos: etiqueta, etiquetar, categoría, marcar, cliente, proyecto.", TagArgs, _ann(False, False, True), run_tag),
    Tool("scribe_export", "Render a session as text, SRT or Markdown (md includes notes and minutes). Exportar.\nReturns the transcript as plain text, SRT subtitles or Markdown; the Markdown also carries the notes and, when they exist, the minutes.\nSinónimos: exportar, subtítulos, markdown, texto, descargar la transcripción, exportar el acta.", ExportArgs, _ann(True), run_export),
    Tool("scribe_minutes", "Meeting minutes of a session: summary, decisions, action items with evidence. Acta de reunión.\nWrites (or returns the stored) minutes of a transcribed session with the local model: summary, decisions, action items {owner yo|name, action, counterpart, due_date/due_text, evidence {start_s, end_s, speaker, literal quote}}, open questions and participants. Every action item's quote is verified against the transcript and items without one are dropped. status: ready | no_model (no local language model; nothing was invented) | not_ready (still transcribing) | no_speech | error. regenerate=true replaces stored minutes. Long meetings can take minutes.\nSinónimos: acta, minutas, resumen de la reunión, acuerdos, tareas pendientes, qué se acordó, quién se comprometió, compromisos, action items, decisiones.", MinutesArgs, _ann(False, False, True), run_minutes),
    Tool("minutes_get", "Minutes of a meeting for other apps: title, date, attendees, action items with owner and due, summary.\nReturns the minutes (acta) of a transcribed meeting session in a compact shape: {title, date, attendees: [names], action_items: [{text, owner (yo | a name | empty), counterpart, due (YYYY-MM-DD or null), due_text, quote}], summary, decisions, open_questions}. Writes them with the local model when none are stored (generate=true, the default); status is ready, or no_model, not_ready, no_speech, not_generated. minutes_id is the session id announced by funes.minutes.ready.\nSinónimos: acta, minutas, asistentes, quién estuvo en la reunión, tareas de la reunión, acuerdos, resumen de la reunión.", MinutesGetArgs, _ann(False, False, True), run_minutes_get),
    Tool("scribe_import_file", "Import a local audio/video file as a session and optionally wait for its transcript. Importar audio.\nCreates a session from a file already on this computer, by absolute path (the original is copied, never moved or deleted), and transcribes it in the background. With wait_s > 0 it waits up to that many seconds and returns {session, status, transcript_text} (cut at 60000 characters with next_from_s to continue). Use it to get the text of a recorded class, call or video.\nSinónimos: importar audio, importar vídeo, transcribir un archivo, transcribe este vídeo, pasar a texto, grabación existente, mp3, mp4, subir audio.", ImportFileArgs, _ann(False, False, False), run_import_file),
    Tool("transcribe_file", "Speech to text of an audio/video file by path, no session kept. Transcribir un archivo.\nTranscribes a file on this computer (absolute path) and returns {job_id, status, progress, engine, language, duration_s, text, segments, model, device, note, stats}; with wait_s (max 150) it waits, otherwise poll transcribe_status. engine: auto (the settings decide), whisper (faster-whisper) or whistle (the small CPU engine, ~17 MB, seven languages, a few hundred milliseconds per short clip). Nothing is stored in Funes: no session, no copy of the file. For the user's own recordings use scribe_import_file.\nSinónimos: transcribir, pasar a texto, audio a texto, subtítulos de un vídeo, dictado, speech to text, motor de respaldo, transcribir sin GPU.", TranscribeFileArgs, _ann(True), run_transcribe_file),
    Tool("transcribe_engines", "Which speech engines can transcribe here, their languages and what auto does. Motores de transcripción.\nLists faster-whisper and the small CPU engine (Whistle) with availability, device and languages, plus the rule auto follows: clips up to whistle_short_s seconds go to Whistle first, and Whistle takes over when faster-whisper cannot be loaded. Read-only.\nSinónimos: motores de transcripción, qué motor usa, idiomas del reconocimiento, motor de respaldo, whisper o whistle, sin GPU.", Empty, _ann(True), run_transcribe_engines),
    Tool("transcribe_status", "State and result of a transcription job started with transcribe_file.\nSame answer as transcribe_file; wait_s (max 150) waits for it to finish. Finished jobs are kept for an hour.\nSinónimos: cómo va la transcripción, estado del trabajo, resultado de la transcripción.", TranscribeStatusArgs, _ann(True), run_transcribe_status),
    Tool("transcribe_cancel", "Cancel a transcription job started with transcribe_file (idempotent).\nA finished job is left as it is and its own status returned.\nSinónimos: cancelar la transcripción, parar el trabajo.", TranscribeCancelArgs, _ann(False, False, True), run_transcribe_cancel),
    Tool("scribe_chapters", "Chapters of a meeting: where each topic starts, with a short title. Capítulos.\nWrites (or returns the stored) chapters of a transcribed meeting with the global language model, without tools, and cleans them in code: every start is a real transcript line, sorted, at least a minute apart, 2 to 12 of them, titles of up to six words in the transcript's language. Returns {status, chapters [{t, start_s, title}]}; status: ready | no_model | not_ready | no_speech | too_short (under 3 minutes) | error. regenerate=true replaces the stored ones.\nSinónimos: capítulos, índice de la reunión, por temas, temas de la reunión, marcas de tiempo, de qué se habló y cuándo, dividir la reunión.", ChaptersArgs, _ann(False, False, True), run_chapters),
    Tool("scribe_requirements", "Commitments, proposals, open questions, decisions and requirements of a meeting, by plain rules. Requisitos y pendientes de la reunión.\nClassifies every sentence of a transcript with Spanish and English linguistic rules (modals, conditionals, interrogatives, explicit decision markers), no model: commitment (firm, with owner and due day when the words say them), proposal (podríamos, could, maybe, intentaré, conditionals: never firm), question (open, with who must answer), decision (agreed) and requirement (what the deliverable must do). Each item has the exact cue, the rule, a confidence and the segment (start/end seconds and transcript text) to play back. format md returns a Markdown report; format commitments returns only the firm commitments in the shape other apps import, with the rest as rejected and why. Deterministic and read-only.\nSinónimos: compromisos de la reunión, preguntas abiertas, qué hay que hacer, qué se decidió, requisitos del cliente, propuestas, pendientes de la reunión, acta de requisitos", RequirementsArgs, _ann(True, False, True), run_requirements),
    Tool("scribe_follow_up", "List actions and questions from final meeting minutes / Seguimiento de reuniones. "
         "Filter by project and status. Returns the session and segment of each item.",
         FollowUpArgs, _ann(True, False, True), run_follow_up),
    Tool("scribe_follow_up_set", "Resolve or reopen a meeting follow-up item / Resuelve o reabre un pendiente.",
         FollowUpSetArgs, _ann(False, False, True), run_follow_up_set),
    Tool("scribe_commitments_send", "Send the firm commitments of a meeting to the family address book / "
         "Envía los compromisos firmes de una reunión. Returns imported, queued, duplicate and rejected "
         "counts, plus deep links to the new items. Retrying uses the same source references.",
         CommitmentTransferArgs, _ann(False, False, True), run_commitment_transfer),
    Tool("minutes_commitments_send", "Send the firm commitments of the minutes to Kafka (deadline) and People (agenda) / "
         "Envía los compromisos del acta como plazo y como cita.\nA firm commitment is an action item with owner and day. Both apps "
         "receive the same commitment with the same key and the address hoard://talos/minutes/<session>#action:<id> of its exact "
         "place in the minutes. Sending again (lost answer, corrected date) updates the same deadline and appointment, never a copy.\n"
         "Sinónimos: cierra la reunión, manda los acuerdos, plazos y citas del acta, enviar compromisos",
         MinutesCommitmentsSendArgs, _ann(False, False, True), run_minutes_commitments_send),
    Tool("minutes_action_set_due", "Correct the day of an action item of the minutes and update its deadline and appointment / "
         "Corrige la fecha de un acuerdo del acta.\nThe item keeps its id; Kafka and People get the new day on the same records.\n"
         "Sinónimos: cambia la fecha del acuerdo, corrige el plazo del acta, mueve el compromiso",
         ActionDueArgs, _ann(False, False, True), run_action_due),
    Tool("minutes_action_correct", "Correct who, when or what of an action item of the minutes; its deadline and appointment follow / "
         "Corrige responsable, fecha o texto de un acuerdo del acta.\nOnly the fields given change. The item keeps its id, so Kafka and "
         "People change the same deadline and appointment; without owner or day they are cancelled there. Each correction is a version "
         "of the minutes and survives writing them again.\n"
         "Sinónimos: cambia el responsable del acuerdo, lo hace otra persona, corrige el acta, reasigna el compromiso",
         ActionCorrectArgs, _ann(False, False, True), run_action_correct),
    Tool("minutes_edit", "Change parts of the minutes: summary, decisions, agreements, open questions, attendees. Editar el acta.\nOnly the given parts change and a new version is kept. A decision or question that is only reworded stays the same line; an agreement is named by its id, so its deadline follows. Open a proposal first (proposal_open) to let the person keep or discard each change.\nSinónimos: editar el acta, corregir el acta, cambiar el resumen, añadir un acuerdo, quitar una decisión.", MinutesEditArgs, _ann(False, False, True), run_minutes_edit),
    Tool("minutes_revision_get", "One version of the minutes as Markdown, with its hash, and the list of versions / Versiones del acta.\n"
         "Returns {revision, text, sha256, size_bytes, filename}; list_all adds every version with what changed in each agreement "
         "and the document it was filed as.\nSinónimos: historial del acta, qué cambió en el acta, versión anterior del acta",
         MinutesRevisionArgs, _ann(True), run_minutes_revision),
    Tool("minutes_archive", "File the current version of the minutes in its Kafka dossier / Archiva el acta en su expediente de Kafka.\n"
         "The first time it prepares a dossier for the meeting (or uses the one given). A later version goes to the same dossier, "
         "linked to the previous one, with each agreement as a citation that opens its exact place. Filing the same version again "
         "returns the document it already has.\nSinónimos: guarda el acta en Kafka, expediente de la reunión, archivar acta",
         MinutesArchiveArgs, _ann(False, False, True), run_minutes_archive),
    Tool("meeting_import", "Import a meeting written by Baird's meeting mode, or a reviewed minutes file / Importa un acta de Baird.\n"
         "Without path it asks Baird for its last finished meeting; path is the meeting folder, its events.jsonl or a Markdown file. "
         "Creates a session with the transcript and minutes: agreements, tasks with owner and day, corrections, open doubts, missing "
         "intervals and the picture of each moment. The same meeting again, or a corrected copy, is a new version of the same session "
         "and its agreements keep their deadline and appointment.\n"
         "Sinónimos: trae el acta de Baird, importa la reunión, sube el acta corregida, segunda versión del acta",
         MeetingImportArgs, _ann(False, False, True), run_meeting_import),
    Tool("minutes_from_segments", "Create or update the session and minutes of a meeting from timed segments sent by another app / "
         "Acta a partir de intervalos.\nFor apps that transcribe. Times are milliseconds from the start. The same origin updates the same "
         "session; with markdown the minutes are the given ones, otherwise the local model writes them. Reusing the request id returns "
         "the saved receipt.", SegmentsArgs, _ann(False, False, True), run_minutes_from_segments),
    Tool("agenda_apply_change", "Receive a date or state corrected in another app for a commitment of the minutes / "
         "Recibe una corrección de fecha de un compromiso del acta.\nFor apps that hold a commitment sent by minutes_commitments_send "
         "(payload.original is its hoard://talos/minutes address and payload.key its id). Talos stores the new day in the minutes and "
         "passes it on to the other app. Reusing the request id returns the saved receipt.",
         AgendaChangeArgs, _ann(False, False, True), run_agenda_apply_change),
    Tool("family_delivery_get", "Receipt of a correction another app sent with agenda_apply_change / Recibo de una entrega.",
         DeliveryGetArgs, _ann(True), run_delivery_get),
    Tool("scribe_requirement_link", "Tie a requirement or decision of a meeting to a deliverable or decision id of an engagement. Vincular requisito.\nStores a free external reference (ticket, document, clause) for an item id from scribe_requirements; remove=true deletes it. Only requirements and decisions can be linked. Idempotent. No CRM: the reference is just text.\nSinónimos: vincular requisito, enlazar con entregable, asociar decisión, referencia del encargo", RequirementLinkArgs, _ann(False, False, True), run_requirement_link),
    Tool("scribe_echo_check", "Find (and optionally remove) microphone lines that are the other side's audio coming back. Eco.\nIn a two-track recording the speakers play the other side and the microphone hears it again, so the same sentence appears under «yo». Lists those lines: ≥60 % of their sound over system audio and at least twice as quiet, or the same words as the other track within two seconds. apply=true deletes them from the stored transcript (not undoable).\nSinónimos: eco, duplicado, se oye dos veces, lo repite, altavoces, limpiar la transcripción, línea repetida del micrófono.", EchoCheckArgs, _ann(False, True, True), run_echo_check),
    Tool("scribe_bench", "Measure the transcription engine on hard recordings (overlap, echo, music, silence). Banco de pruebas.\nRuns the configured engine through the app's own path over four synthetic calls with a known script and scores found words, right side of the call, leaked echo, invented lines and seconds, also without the echo clean-up. Returns {job_id, status}; with wait_s (max 150) waits. Poll scribe_bench_status. It uses the transcription lane for a minute or two.\nSinónimos: banco de transcripción, medir whisper, probar el motor, calidad de la transcripción, evaluar el reconocimiento.", BenchArgs, _ann(False, False, False), run_bench),
    Tool("scribe_bench_status", "State and scores of a transcription bench job, or the last saved result.\nWith job_id: {status, current, done, result}; wait_s (max 150) waits. Without: {running, last}.\nSinónimos: resultado del banco, cómo va la medición, última medición del motor.", BenchStatusArgs, _ann(True), run_bench_status),
    Tool("scribe_delete", "Permanently delete a session (only when asked; no undo). Keywords: borrar grabación, eliminar sesión.\nPermanently delete a session: audio, transcript and notes. Only when the user explicitly asks; there is no undo.\nSinónimos: borrar, eliminar, borra la grabación, elimina la reunión, olvidar.", SessionIdArgs, _ann(False, True, True), run_delete),
]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
assert all(f in FORMATS for f in ("txt", "srt", "md"))


def tool_catalog() -> list[dict]:
    return agentkit.tool_catalog(TOOLS)


def call_tool(services: Services, name: str, arguments: dict | None) -> Any:
    """Validate the arguments, run the tool and make the result a dict. Never capped: transcripts page themselves (`max_chars`)."""
    return agentkit.call_tool(TOOLS_BY_NAME, services, name, arguments, cap=False)
