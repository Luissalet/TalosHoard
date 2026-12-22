"""Sessions: start/stop, list, detail, edit, delete, live SSE, audio, peaks, export, import."""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from ..audio.wav import peaks as compute_peaks, read_wav
from .. import meeting_commitments, meeting_import, minutes_revisions
from ..commitment_transfer import transfer_commitments
from ..export import FORMATS, MIME, render
from ..follow_up import item_key, follow_up
from ..importer import MAX_UPLOAD_BYTES
from ..minutes import render_minutes_md, text_ids
from ..live import live_events
from ..meeting_changes import edit_minutes
from typing import Literal

from ..settings import Kind, Language
from ..store import KINDS
from ..transcript_text import import_transcript
from .deps import bounds, require_session, services

router = APIRouter(prefix="/api/sessions")


class StartBody(BaseModel):
    title: str = Field("", max_length=200)
    kind: Kind = "meeting"
    sources: dict[str, bool] = Field(default_factory=lambda: {"mic": True, "system": True})
    language: Language = "auto"


class MinutesBody(BaseModel):
    regenerate: bool = False
    propose: bool = False  # True: what the new minutes change is left as a proposal; the stored ones stay
    wait: bool = False  # True: answer when the minutes are written (can take minutes); False: queue and poll GET


class PatchBody(BaseModel):
    title: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=20000)
    tags: list[str] | None = Field(None, max_length=30)
    kind: Kind | None = None
    # Tag changes that merge into the stored list (a stale copy of `tags` would overwrite a tag added meanwhile).
    add_tags: list[str] | None = Field(None, max_length=30)
    remove_tags: list[str] | None = Field(None, max_length=30)
    # Where the minutes go in the family's memory: a sphere and an optional project ("" clears it). Unset sessions
    # stay in the personal sphere without a project, as before.
    sphere: Literal["personal", "work", "freelance"] | None = None
    project: str | None = Field(None, max_length=120)


def _lookup(error: Exception) -> HTTPException:
    if isinstance(error, LookupError):
        return HTTPException(404, str(error))
    if isinstance(error, ValueError):
        return HTTPException(409, str(error))
    return HTTPException(503, str(error))


@router.post("/start", status_code=201)
def start(request: Request, body: StartBody):
    svc = services(request)
    try:
        return svc.recorder.start(body.title, body.kind, bool(body.sources.get("mic")), bool(body.sources.get("system")), body.language)
    except (LookupError, ValueError, RuntimeError) as error:
        raise _lookup(error) from error


@router.post("/{session_id}/stop")
def stop(request: Request, session_id: str):
    try:
        return services(request).recorder.stop(session_id)
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error


@router.get("")
def list_sessions(request: Request, q: str = "", kind: str | None = None, tag: str | None = None, from_: str | None = Query(None, alias="from"), to: str | None = None, status: str | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    if kind and kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(KINDS)}")
    start_at, end_at = bounds(from_, to)
    svc = services(request)
    rows = svc.sessions.list(q, kind, tag, start_at, end_at, status, limit, offset)
    counts = svc.minutes.store.counts([row["id"] for row in rows])
    for row in rows:
        row["first_line"] = svc.sessions.first_line(row["id"])
        row["minutes_items"] = counts.get(row["id"])  # None: no minutes yet
    return {"sessions": rows}


@router.get("/{session_id}")
def detail(request: Request, session_id: str):
    svc = services(request)
    session = require_session(svc, session_id)
    return {**session, "segments": svc.sessions.segments(session_id), "has_minutes": svc.minutes.store.get(session_id) is not None,
            "has_chapters": svc.chapters.get(session_id) is not None}


@router.get("/{session_id}/minutes")
def get_minutes(request: Request, session_id: str, format: str = Query("json")):
    """The minutes of a session (`minutes` is null until written) with the generation state; format=md gives Markdown."""
    svc = services(request)
    session = require_session(svc, session_id)
    if format == "md":
        minutes = svc.minutes.get(session_id)
        if minutes is None:
            raise HTTPException(404, "This session has no minutes yet.")
        stored = svc.chapters.get(session_id)
        return PlainTextResponse(render_minutes_md(session, minutes, chapters=stored["chapters"] if stored else None), media_type=MIME["md"])
    if format != "json":
        raise HTTPException(400, "format must be json or md")
    return _with_commitments(svc, session_id, svc.minutes.view(session_id))


def _with_commitments(svc, session_id: str, view: dict) -> dict:
    """Each action item with its id, whether it is a firm commitment and where it was delivered (Kafka, People)."""
    minutes = view.get("minutes")
    if minutes:
        delivered = meeting_commitments.links(svc.db, session_id)
        done = meeting_commitments._resolved(svc.db, session_id)
        items = [{**i, "outcome": done.get(i["id"])} for i in meeting_commitments.with_ids(minutes.get("action_items") or [])]
        gone = [{"id": i["id"], "text": i["action"], "apps": i["apps"]} for i in meeting_commitments.withdrawn(svc.db, session_id, minutes)]
        revisions = minutes_revisions.listing(svc.db, session_id)
        view = {**view, "minutes": {**minutes, "action_items": [{**i, "delivered": delivered.get(i["id"], {})} for i in items], "withdrawn": gone,
                                    "decision_ids": text_ids(minutes, "decisions"), "question_ids": text_ids(minutes, "open_questions"),
                                    "question_follow": [{"id": key, "outcome": done.get(key)} for key in (item_key("question", q, None) for q in minutes["open_questions"])],
                                    "revision": revisions[0]["revision"] if revisions else 1, "revisions": revisions,
                                    "archive": meeting_commitments.archive_of(svc.db, session_id)}}
    return view


class ActionBody(BaseModel):
    """Only the fields sent change; "" clears the day, the owner or the counterpart."""
    due: str | None = Field(None, pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    owner: str | None = Field(None, max_length=80)
    counterpart: str | None = Field(None, max_length=80)
    action: str | None = Field(None, max_length=300)


@router.post("/{session_id}/minutes/commitments")
def send_minutes_commitments(request: Request, session_id: str):
    """Send the firm commitments of the minutes to Kafka (deadline) and People (agenda); a repeat updates, never copies."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        return meeting_commitments.send(svc, session_id)
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error


@router.put("/{session_id}/minutes/actions/{item_id}")
def correct_action(request: Request, session_id: str, item_id: str, body: ActionBody):
    """Correct the day, the owner or the words of one action item; its deadline and appointment follow."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        return meeting_commitments.correct(svc, session_id, item_id, body.model_dump())
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error


@router.get("/{session_id}/minutes/revisions/{revision}")
def minutes_revision(request: Request, session_id: str, revision: int):
    """One version of the minutes as Markdown."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        version = meeting_commitments.revision_text(svc, session_id, revision)
    except LookupError as error:
        raise _lookup(error) from error
    return PlainTextResponse(version["text"], media_type=MIME["md"])


class ArchiveBody(BaseModel):
    dossier: str = Field("", max_length=200)


@router.post("/{session_id}/minutes/archive")
def archive_minutes(request: Request, session_id: str, body: ArchiveBody | None = None):
    """File the current version of the minutes in the dossier of the meeting in Kafka."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        return meeting_commitments.archive(svc, session_id, (body or ArchiveBody()).dossier.strip())
    except (LookupError, ValueError, RuntimeError) as error:
        raise _lookup(error) from error


@router.get("/{session_id}/frames/{frame}")
def frame(request: Request, session_id: str, frame: str):
    """The picture of a moment cited by the minutes of an imported meeting."""
    svc = services(request)
    require_session(svc, session_id)
    file = meeting_import.picture_file(svc, session_id, frame)
    if file is None:
        raise HTTPException(404, "That picture is not kept with this session.")
    return FileResponse(file, media_type="image/jpeg")


@router.post("/{session_id}/minutes", status_code=202)
def make_minutes(request: Request, session_id: str, body: MinutesBody | None = None):
    """Write (or rewrite) the minutes with the local model. Queued by default; poll GET until `generating` is false."""
    body = body or MinutesBody()
    svc = services(request)
    session = require_session(svc, session_id)
    if session["status"] != "done":
        raise HTTPException(409, "The session is not transcribed yet.")
    proposals = getattr(request.app.state, "proposals", None)
    if body.propose and proposals is not None and svc.minutes.store.get(session_id) is not None:
        from ..meeting_changes import propose_minutes
        queued = svc.minutes.schedule_as(session_id, lambda: propose_minutes(svc, proposals, session_id))
        return {**_with_commitments(svc, session_id, svc.minutes.view(session_id)), "queued": queued}
    if body.wait:
        result = svc.minutes.generate(session_id, regenerate=body.regenerate)
        return {**_with_commitments(svc, session_id, svc.minutes.view(session_id)), "result": result["status"]}
    queued = svc.minutes.schedule(session_id, regenerate=body.regenerate)
    return {**_with_commitments(svc, session_id, svc.minutes.view(session_id)), "queued": queued}


class MinutesEditBody(BaseModel):
    summary: list[str] | None = Field(None, max_length=40)
    decisions: list[str] | None = Field(None, max_length=60)
    open_questions: list[str] | None = Field(None, max_length=60)
    participants: list[str] | None = Field(None, max_length=60)
    actions: list[dict] | None = Field(None, max_length=100)


@router.patch("/{session_id}/minutes")
def change_minutes(request: Request, session_id: str, body: MinutesEditBody):
    """Change some parts of the minutes by hand; the rest stays and a new version is kept."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        edit_minutes(svc, session_id, summary=body.summary, decisions=body.decisions, questions=body.open_questions, participants=body.participants, actions=body.actions)
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error
    return _with_commitments(svc, session_id, svc.minutes.view(session_id))


class LineBody(BaseModel):
    id: int
    text: str | None = Field(None, max_length=4000)
    speaker: str | None = Field(None, max_length=60)


class LinesBody(BaseModel):
    changes: list[LineBody] = Field(..., min_length=1, max_length=500)


class VoiceBody(BaseModel):
    speaker: str = Field(..., min_length=1, max_length=60)


class SpeakerBody(VoiceBody):
    name: str = Field(..., min_length=1, max_length=60)
    uri: str = Field("", max_length=400, pattern=r"^(hoard://.*)?$")
    remember: bool = True


@router.patch("/{session_id}/segments")
def correct_lines(request: Request, session_id: str, body: LinesBody):
    """Correct what some lines say or who says them; an empty text takes the line out."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        before = svc.sessions.correct_segments(session_id, [c.model_dump(exclude_none=True) for c in body.changes])
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error
    return {"changed": len(before), "before": before, "segments": svc.sessions.segments(session_id)}


@router.post("/{session_id}/segments/restore")
def restore_line(request: Request, session_id: str, line: dict):
    """Put back a line that was taken out."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        return {"line": svc.sessions.restore_segment(session_id, line), "segments": svc.sessions.segments(session_id)}
    except (KeyError, TypeError) as error:
        raise HTTPException(400, "A line needs start_s, end_s, speaker and text.") from error


@router.post("/{session_id}/speakers")
def rename_speaker(request: Request, session_id: str, body: SpeakerBody):
    """Give a voice its name in the whole session."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        changed = svc.voices.name(session_id, body.speaker, body.name, uri=body.uri or None, remember=body.remember)
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error
    return {"changed": changed, "segments": svc.sessions.segments(session_id), "voices": svc.voices.view(session_id)}


@router.get("/{session_id}/voices")
def get_voices(request: Request, session_id: str):
    """The voices of a session, who each one may be and how the work of telling them apart is going."""
    svc = services(request)
    require_session(svc, session_id)
    return svc.voices.view(session_id)


@router.post("/{session_id}/voices", status_code=202)
def separate_voices(request: Request, session_id: str):
    """Tell the voices apart, in the background; poll GET until ``state`` is not ``working``."""
    svc = services(request)
    session = require_session(svc, session_id)
    if session["status"] != "done":
        raise HTTPException(409, "The session is not transcribed yet.")
    return svc.voices.schedule(session_id)


@router.post("/{session_id}/voices/refuse")
def refuse_voice(request: Request, session_id: str, body: VoiceBody):
    """The name proposed for a voice is wrong."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        return svc.voices.refuse(session_id, body.speaker)
    except LookupError as error:
        raise _lookup(error) from error


@router.post("/{session_id}/voices/undo")
def join_voices(request: Request, session_id: str):
    """The transcript as it was before telling its voices apart."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        view = svc.voices.undo(session_id)
    except LookupError as error:
        raise _lookup(error) from error
    return {"segments": svc.sessions.segments(session_id), "voices": view}


class LinkBody(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=64)
    ref: str = Field(..., min_length=1, max_length=200)
    ref_kind: str = "deliverable"
    engagement: str = Field("", max_length=200)


@router.get("/{session_id}/requirements")
def get_requirements(request: Request, session_id: str, format: str = Query("json", pattern="^(json|md|commitments)$"), kinds: str = "", min_confidence: float = Query(0.0, ge=0, le=1),
                     language: str = Query("auto", pattern="^(auto|es|en)$"), locale: str = Query("es", pattern="^(es|en)$"), engagement_ref: str | None = None):
    """Commitments, proposals, open questions, decisions and requirements of a meeting (plain rules, no model); format md is a Markdown report."""
    svc = services(request)
    require_session(svc, session_id)
    wanted = [k for k in kinds.split(",") if k] or None
    try:
        if format == "md":
            text = svc.requirements.export(session_id, "md", locale=locale, lang=language, min_confidence=min_confidence, kinds=wanted, engagement_ref=engagement_ref)
            return PlainTextResponse(text, media_type=MIME["md"])
        if format == "commitments":
            return svc.requirements.importable_commitments(session_id, lang=language, min_confidence=min_confidence)
        return svc.requirements.analyze(session_id, lang=language, min_confidence=min_confidence, kinds=wanted, engagement_ref=engagement_ref)
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error


class FollowUpBody(BaseModel):
    resolved: bool


@router.get("/follow-ups/items")
def list_follow_up(request: Request, project: str | None = None, state: Literal["all", "open", "resolved"] = "open"):
    return follow_up(services(request).db, project=project, state=state)


@router.put("/follow-ups/{session_id}/{item_id}")
def update_follow_up(request: Request, session_id: str, item_id: str, body: FollowUpBody):
    try:
        return meeting_commitments.resolve(services(request), session_id, item_id, body.resolved)
    except LookupError as error:
        raise _lookup(error) from error


class CommitmentTransferBody(BaseModel):
    min_confidence: float = 0.0
    language: Literal["auto", "es", "en"] = "auto"


@router.post("/{session_id}/requirements/transfer")
def send_requirements(request: Request, session_id: str, body: CommitmentTransferBody):
    svc = services(request)
    require_session(svc, session_id)
    try:
        return transfer_commitments(svc.requirements, session_id, min_confidence=body.min_confidence, language=body.language)
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error


@router.post("/{session_id}/requirements/links")
def link_requirement(request: Request, session_id: str, body: LinkBody):
    """Tie a requirement or decision to a free external reference (deliverable or decision id of an engagement)."""
    svc = services(request)
    require_session(svc, session_id)
    try:
        return svc.requirements.link(session_id, body.item_id, body.ref, body.ref_kind, body.engagement)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.delete("/{session_id}/requirements/links")
def unlink_requirement(request: Request, session_id: str, item_id: str, ref: str):
    svc = services(request)
    require_session(svc, session_id)
    return svc.requirements.link(session_id, item_id, ref, remove=True)


@router.get("/{session_id}/chapters")
def get_chapters(request: Request, session_id: str):
    """The chapters of a session (`chapters` is null until written) with the generation state and whether a model exists."""
    svc = services(request)
    require_session(svc, session_id)
    return svc.chapters.view(session_id)


@router.post("/{session_id}/chapters", status_code=202)
def make_chapters(request: Request, session_id: str, body: MinutesBody | None = None):
    """Write (or rewrite) the chapters with the global model. Queued by default; poll GET until `generating` is false."""
    body = body or MinutesBody()
    svc = services(request)
    session = require_session(svc, session_id)
    if session["status"] != "done":
        raise HTTPException(409, "The session is not transcribed yet.")
    if body.wait:
        result = svc.chapters.generate(session_id, regenerate=body.regenerate)
        return {**svc.chapters.view(session_id), "result": result["status"], "detail": result.get("detail", "")}
    queued = svc.chapters.schedule(session_id, regenerate=body.regenerate)
    return {**svc.chapters.view(session_id), "queued": queued}


@router.patch("/{session_id}")
def patch(request: Request, session_id: str, body: PatchBody):
    svc = services(request)
    require_session(svc, session_id)
    # Only the fields sent are touched (title, notes, kind and tags are independent columns).
    fields = body.model_dump(exclude_none=True)
    add, remove = fields.pop("add_tags", None), fields.pop("remove_tags", None)
    session = svc.sessions.update(session_id, **fields)
    if add or remove:
        session = svc.sessions.change_tags(session_id, add or [], remove or [])
    return session


@router.delete("/{session_id}")
def delete(request: Request, session_id: str):
    svc = services(request)
    require_session(svc, session_id)
    if svc.recorder.current and svc.recorder.current.session_id == session_id:
        raise HTTPException(409, "Stop the recording before deleting it.")
    return {"ok": svc.sessions.delete(session_id)}


@router.post("/{session_id}/retranscribe")
def retranscribe(request: Request, session_id: str):
    svc = services(request)
    session = require_session(svc, session_id)
    if session["status"] == "recording":
        raise HTTPException(409, "The session is still recording.")
    svc.pipeline.enqueue_final(session_id)
    return {"ok": True, "queue_depth": svc.worker.depth}


@router.get("/{session_id}/live")
async def live(request: Request, session_id: str):
    """Server-sent events: `segment` for each new live/final segment, `status`, `done`."""
    svc = services(request)
    require_session(svc, session_id)
    stream = live_events(svc, session_id, request.is_disconnected)
    return StreamingResponse(stream, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _audio_file(svc, session: dict) -> Path:
    path = Path(session["audio_path"]) if session["audio_path"] else None
    if path is None or not path.is_file():
        folder = svc.sessions.session_dir(session["id"])
        for name in ("audio.wav", "mic.wav", "system.wav"):
            if (folder / name).is_file():
                return folder / name
        raise HTTPException(404, "No audio for this session yet.")
    return path


@router.get("/{session_id}/audio")
def audio(request: Request, session_id: str):
    svc = services(request)
    path = _audio_file(svc, require_session(svc, session_id))
    return FileResponse(path, media_type="audio/wav", filename=f"{session_id}.wav")


@router.get("/{session_id}/peaks")
def peaks(request: Request, session_id: str, n: int = Query(400, ge=20, le=2000)):
    svc = services(request)
    session = require_session(svc, session_id)
    cache = svc.sessions.session_dir(session_id) / f"peaks-{n}.json"
    if cache.is_file() and session["status"] == "done":
        return json.loads(cache.read_text(encoding="utf-8"))
    samples, rate = read_wav(_audio_file(svc, session))
    result = {"peaks": compute_peaks(samples, n), "duration_s": round(len(samples) / rate, 2)}
    if session["status"] == "done":
        cache.write_text(json.dumps(result), encoding="utf-8")
    return result


@router.get("/{session_id}/export")
def export(request: Request, session_id: str, format: str = Query("txt", alias="format")):
    if format not in FORMATS:
        raise HTTPException(400, f"format must be one of {', '.join(FORMATS)}")
    svc = services(request)
    session = require_session(svc, session_id)
    stored = svc.chapters.get(session_id)
    text = render(format, session, svc.sessions.segments(session_id), svc.minutes.get(session_id) if format == "md" else None,
                  stored["chapters"] if stored and format in ("md", "txt") else None)
    return PlainTextResponse(text, media_type=MIME[format], headers={"Content-Disposition": f'attachment; filename="{session_id}.{format}"'})


import_router = APIRouter(prefix="/api")


class MeetingImportBody(BaseModel):
    path: str = Field("", max_length=1024)
    session_id: str = Field("", max_length=64)
    title: str = Field("", max_length=200)


class TranscriptImportBody(BaseModel):
    text: str = Field(..., min_length=1, max_length=2_000_000)
    title: str = Field("", max_length=200)
    kind: Kind = "meeting"
    started_at: str = Field("", max_length=40)
    language: Language = "auto"


@import_router.post("/import/transcript", status_code=201)
def import_written_transcript(request: Request, body: TranscriptImportBody):
    """A session from subtitles or from a transcript written elsewhere."""
    try:
        return import_transcript(services(request), body.text, title=body.title, kind=body.kind, started_at=body.started_at, language=body.language)
    except (LookupError, ValueError) as error:
        raise HTTPException(400, str(error)) from error


@import_router.post("/import/meeting", status_code=201)
def import_meeting(request: Request, body: MeetingImportBody):
    """The last meeting of Baird's meeting mode, or the one in a folder or minutes file of this computer."""
    try:
        bundle = meeting_import.read_path(body.path) if body.path.strip() else meeting_import.read_baird()
        return meeting_import.adopt(services(request), bundle, title=body.title.strip(), session_id=body.session_id.strip())
    except (LookupError, ValueError, OSError) as error:
        raise _lookup(error) from error


@import_router.post("/import/meeting/files", status_code=201)
async def import_meeting_files(request: Request, files: list[UploadFile] = File(...), session_id: str = Form(""), title: str = Form("")):
    """A meeting from chosen files: the minutes (.md) and, if there are, events.jsonl and its pictures."""
    read = {(file.filename or f"file{index}"): await file.read() for index, file in enumerate(files)}
    svc = services(request)
    try:
        return await asyncio.to_thread(lambda: meeting_import.adopt(svc, meeting_import.read_files(read), title=title.strip()[:200], session_id=session_id.strip()))
    except (LookupError, ValueError) as error:
        raise _lookup(error) from error


@import_router.post("/import", status_code=201)
async def import_file(request: Request, file: UploadFile = File(...), title: str = Form(""), kind: str = Form("other"), language: str = Form("auto")):
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(KINDS)}")
    if language not in ("auto", "es", "en"):
        raise HTTPException(400, "language must be auto, es or en")
    svc = services(request)
    svc.config.data_dir.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(delete=False, dir=svc.config.data_dir, suffix=Path(file.filename or "upload").suffix.lower())
    size = 0
    with handle:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                Path(handle.name).unlink(missing_ok=True)
                raise HTTPException(413, "File too large.")
            handle.write(chunk)
    try:
        return await asyncio.to_thread(svc.importer.import_file, Path(handle.name), file.filename or "upload.wav", title[:200], kind, language)
    except ValueError as error:
        Path(handle.name).unlink(missing_ok=True)
        raise HTTPException(400, str(error)) from error
