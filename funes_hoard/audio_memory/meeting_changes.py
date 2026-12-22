"""Change the minutes and the transcript of a meeting piece by piece, by hand or as a proposal somebody keeps or discards.

``edit_minutes`` writes a new version of the minutes with some parts changed. ``install`` tells the family's proposals
how to read a meeting as a document and how to put one value in one place, so an agent (or the model, when it writes the
minutes again) can leave its changes apart and the person decides on each one where it is.
"""
from __future__ import annotations

import contextlib
import json
from datetime import date, datetime

from funes_hoard.hoard_link import fam_proposals
from funes_hoard.hoard_link.agentkit import AppError
from funes_hoard.hoard_link.fam_proposals import MISSING, rehearsing

from . import meeting_commitments, minutes_revisions
from .due_dates import resolve_due
from .minutes import Transcript, text_ids

TEXTS = {"decisions": "decisions", "questions": "open_questions"}
REHEARSED = {"scribe_correct", "scribe_note", "scribe_tag", "minutes_edit", "minutes_action_correct", "minutes_action_set_due",
             "scribe_transcript", "minutes_get"}
COVERS = {"sessions", "segments", "segments_fts*", "minutes", "minutes_revisions"}


def _line(value, limit=400) -> str:
    return " ".join(str(value or "").split())[:limit]


def _day(value, meeting: date) -> tuple[str | None, str]:
    """``(day, words)`` of a due date given as ISO or as it was said («el viernes»)."""
    text = _line(value, 120)
    if not text:
        return None, ""
    with contextlib.suppress(ValueError):
        return date.fromisoformat(text[:10]).isoformat(), ""
    return resolve_due(text, meeting), text


def edit_minutes(svc, session_id: str, *, summary=None, decisions=None, questions=None, participants=None, actions=None,
                 replace_actions: bool = False, reason: str = "corrected") -> dict:
    """A new version of the minutes with the given parts changed; the rest stays. ``actions`` are matched by ``id``: with
    one, that agreement changes (or goes, with ``remove``); without, it is new. ``replace_actions`` drops the others."""
    session = svc.sessions.get(session_id)
    if session is None:
        raise LookupError(f"Unknown session: {session_id}")
    with svc.db.lock:
        now = svc.minutes.store.get(session_id)
        if now is None:
            raise LookupError("This session has no minutes yet; write them first.")
        if summary is not None:
            now["summary"] = "\n".join(x for x in (_line(v) for v in (summary.split("\n") if isinstance(summary, str) else summary)) if x)
        for key, value in (("decisions", decisions), ("open_questions", questions), ("participants", participants)):
            if value is not None:
                now[key] = list(dict.fromkeys(x for x in (_line(v) for v in value) if x))
        if actions is not None or replace_actions:
            now["action_items"] = _merge_actions(svc, session, now["action_items"], actions or [], replace_actions)
        revision = svc.minutes.store.save(now, reason)
    stored = svc.minutes.store.get(session_id)
    return {"session_id": session_id, "minutes_id": session_id, "revision": revision, "decisions": len(stored["decisions"]),
            "action_items": len(stored["action_items"]), "open_questions": len(stored["open_questions"])}


def _merge_actions(svc, session: dict, items: list[dict], given: list[dict], replace: bool) -> list[dict]:
    items = meeting_commitments.with_ids(items)
    by_id = {item["id"]: item for item in items}
    meeting = datetime.fromtimestamp(session["started_at"]).date()
    said = None
    out, touched = [], set()
    for change in given:
        ident = change.get("id") or ""
        if ident and ident not in by_id:
            raise LookupError(f"No action item {ident} in these minutes.")
        if ident:
            touched.add(ident)
        if change.get("remove"):
            continue
        item = by_id.get(ident) or {"owner": "", "action": "", "counterpart": "", "due_date": None, "due_text": "", "evidence": None}
        values = {k: _line(change[k], 300 if k == "action" else 80) for k in ("action", "owner", "counterpart") if change.get(k) is not None}
        for key in ("owner", "counterpart"):
            if values.get(key, "").lower() in ("yo", "me", "i"):
                values[key] = "yo"
        if change.get("due") is not None:
            values["due_date"], words = _day(change["due"], meeting)
            if not ident:
                values["due_text"] = words
        if ident:
            for key, value in values.items():
                if (item.get(key) or None) != (value or None):
                    meeting_commitments.by_hand(item, key, value)
        item.update(values)
        if not item["action"]:
            raise ValueError("The agreement needs its words.")
        if change.get("quote") or not item.get("evidence"):
            said = said or Transcript(svc.sessions.segments(session["id"]))
            found = said.locate(change.get("quote") or "")
            item["evidence"] = found or item.get("evidence") or {"start_s": 0.0, "end_s": 0.0, "speaker": "", "quote": item["action"], "from_minutes": True}
        if not ident:
            out.append(item)
    kept = [item for item in items if (item["id"] in touched and not _removed(given, item["id"])) or (item["id"] not in touched and not replace)]
    return [{k: v for k, v in item.items() if k != "firm"} for item in [*kept, *out]]


def _removed(given: list[dict], ident: str) -> bool:
    return any(change.get("id") == ident and change.get("remove") for change in given)


# ---- the meeting as a document -----------------------------------------------------------------------------------------
def voices_of(lines: list[dict]) -> list[dict]:
    """Who speaks. A voice is known by the first line it says, so it is the same one after it gets a name."""
    first: dict[str, str] = {}
    for line in lines:
        first.setdefault(line["speaker"], str(line["id"]))
    return [{"id": ident, "name": name} for name, ident in first.items()]


def load_recording(svc, sid: str):
    session = svc.sessions.get(sid)
    if session is None:
        return None
    lines = svc.sessions.segments(sid)
    return {"title": session["title"], "notes": session["notes"], "tags": session["tags"],
            "voices": voices_of(lines),
            "lines": [{"id": str(line["id"]), "text": line["text"], "speaker": line["speaker"], "start_s": line["start_s"], "end_s": line["end_s"]} for line in lines]}


def apply_recording(svc, ref, value):
    parts = ref.parts
    if parts in (("title",), ("notes",), ("tags",)):
        svc.sessions.update(ref.id, **{parts[0]: value if value is not MISSING else ([] if parts[0] == "tags" else "")})
        return None
    if parts[0] == "voices" and parts[2:] == ("name",):
        now = {voice["id"]: voice["name"] for voice in voices_of(svc.sessions.segments(ref.id))}
        if parts[1] not in now:
            raise LookupError("That voice is not in the transcript any more.")
        if value in now.values():
            raise AppError("conflict", f"Ya habla alguien con el nombre «{value}»; juntar dos voces no se puede deshacer.")
        svc.voices.name(ref.id, now[parts[1]], value, remember=not rehearsing())
        return None
    if parts[0] == "lines" and len(parts) == 2:
        if value is MISSING:
            svc.sessions.correct_segments(ref.id, [{"id": int(parts[1]), "text": ""}])
            return None
        return f"lines/{svc.sessions.restore_segment(ref.id, value)['id']}"
    if parts[0] == "lines" and parts[2:] in (("text",), ("speaker",)):
        svc.sessions.correct_segments(ref.id, [{"id": int(parts[1]), parts[2]: value}])
        return None
    raise AppError("invalid_arguments", f"A recording has no place «{ref.path}».")


def load_minutes(svc, sid: str):
    minutes = svc.minutes.store.get(sid)
    if minutes is None:
        return None
    return {"summary": minutes["summary"],
            **{name: [{"id": i, "text": t} for i, t in zip(text_ids(minutes, key), minutes[key])] for name, key in TEXTS.items()},
            "actions": [{"id": a["id"], "action": a["action"], "owner": a.get("owner") or "", "counterpart": a.get("counterpart") or "", "due": a.get("due_date"),
                         "quote": (a.get("evidence") or {}).get("quote") or ""} for a in meeting_commitments.with_ids(minutes["action_items"])],
            "participants": minutes["participants"]}


def apply_minutes(svc, ref, value):
    parts, sid = ref.parts, ref.id
    if parts == ("summary",):
        edit_minutes(svc, sid, summary=value or "")
        return None
    if parts == ("participants",):
        edit_minutes(svc, sid, participants=value or [])
        return None
    if parts[0] in TEXTS:
        return _apply_text(svc, sid, parts, ref.after, value)
    if parts[0] != "actions":
        raise AppError("invalid_arguments", f"The minutes have no place «{ref.path}».")
    if len(parts) == 2 and value is MISSING:
        edit_minutes(svc, sid, actions=[{"id": parts[1], "remove": True}])
        return None
    if len(parts) == 2:
        with svc.db.lock:
            minutes = svc.minutes.store.get(sid)
            session = svc.sessions.get(sid)
            new = minutes_revisions.last_item(svc.db, sid, parts[1])
            if new:  # it was here before: it comes back whole, with its moment, its pictures and the words of its day
                for name, field in (("action", "action"), ("owner", "owner"), ("counterpart", "counterpart"), ("due", "due_date")):
                    if name in value and (value[name] or None) != (new.get(field) or None):
                        meeting_commitments.by_hand(new, field, value[name])
            else:
                new = _merge_actions(svc, session, [], [{**value, "id": None}], False)[0]
            new["id"] = parts[1]
            items = meeting_commitments.with_ids(minutes["action_items"])
            at = next((i + 1 for i, item in enumerate(items) if item["id"] == ref.after), 0 if ref.after is None else len(items))
            items.insert(at, new)
            minutes["action_items"] = items
            svc.minutes.store.save(minutes, "corrected")
        return None
    field = parts[2]
    if field not in ("action", "owner", "counterpart", "due"):
        raise AppError("invalid_arguments", f"An agreement has no «{field}».")
    meeting_commitments.correct(svc, sid, parts[1], {field: value or ""})
    return None


def _apply_text(svc, sid: str, parts, after, value):
    key = TEXTS[parts[0]]
    with svc.db.lock:
        minutes = svc.minutes.store.get(sid)
        ids, texts = text_ids(minutes, key), list(minutes[key])
        at = ids.index(parts[1]) if parts[1] in ids else -1
        if len(parts) == 2 and value is not MISSING:
            place = ids.index(after) + 1 if after in ids else 0 if after is None else len(ids)
            ids.insert(place, parts[1])
            texts.insert(place, _line(value["text"]))
        elif at < 0:
            raise LookupError("That line is not in the minutes any more.")
        elif value is MISSING:
            del ids[at], texts[at]
        else:
            _follow(minutes, key, texts[at], _line(value))
            texts[at] = _line(value)
        minutes[key] = texts
        minutes["stats"].setdefault("ids", {})[key] = ids
        svc.minutes.store.save(minutes, "corrected")


def _follow(minutes: dict, key: str, old: str, new: str) -> None:
    """The moment and the picture an imported decision carries stay with it when its words change."""
    for entry in ((minutes.get("stats") or {}).get("acta") or {}).get(key) or []:
        if isinstance(entry, dict) and entry.get("text") == old:
            entry["text"] = new


FIELDS = {"summary": "Resumen", "participants": "Asistentes", "title": "Título", "notes": "Notas", "tags": "Etiquetas"}


def label(doc, path: str) -> str:
    from .export import hms

    parts = fam_proposals.split_path(path)
    if parts[0] in FIELDS:
        return FIELDS[parts[0]]
    if parts[0] == "voices":
        return "Nombre de la voz"
    if parts[0] == "lines":
        line = next((x for x in doc["lines"] if x["id"] == parts[1]), None)
        return f"Transcripción, {hms(line['start_s'])}" if line else "Transcripción"
    if parts[0] == "actions":
        item = next((x for x in doc["actions"] if x["id"] == parts[1]), None)
        what = {"owner": "quién", "due": "fecha", "counterpart": "para quién"}.get(parts[2] if len(parts) > 2 else "", "")
        return "Acuerdo" + (f", {what}" if what else "") + (f": {item['action'][:60]}" if item and what else "")
    return {"decisions": "Decisión", "questions": "Pregunta abierta"}.get(parts[0], path)


@contextlib.contextmanager
def _transaction(svc):
    with svc.db.lock:
        svc.db.conn.execute("BEGIN IMMEDIATE")
        try:
            yield svc.db.conn
        except BaseException:
            svc.db.conn.execute("ROLLBACK")
            raise
        svc.db.conn.execute("COMMIT")


def _things(name: str, args: dict, _result) -> list[str]:
    ident = str(args.get("session_id") or args.get("minutes_id") or "")
    kind = "minutes" if name.startswith("minutes_") else "recording"
    return [f"hoard://talos/{kind}/{ident}"] if ident else []


def _voices(svc, name: str, args: dict):
    """Naming a voice is one change, not one for each of its lines."""
    if name != "scribe_speaker":
        return None
    ident, speaker = str(args.get("session_id") or ""), str(args.get("speaker") or "")
    voice = next((v["id"] for v in voices_of(svc.sessions.segments(ident)) if v["name"] == speaker), None)
    if voice is None:
        raise AppError("not_found", f"Nobody called {speaker!r} speaks in this session.")
    return {"uri": f"hoard://talos/recording/{ident}", "changes": [{"path": f"voices/{voice}/name", "after": _line(args.get("name"), 60)}]}


def make_proposals(data_dir, services) -> fam_proposals.Proposals:
    """The proposals of the meetings, kept in ``data_dir``. ``services()`` gives the running audio services."""
    from .agent_tools import TOOLS, call_tool

    proposals = fam_proposals.Proposals(data_dir, app="talos", ctx=services, sandbox=_transaction)
    title = lambda svc, sid: (svc.sessions.get(sid) or {}).get("title") or sid  # noqa: E731
    proposals.kind("recording", load=load_recording, apply=apply_recording, title=title, label=label, url=lambda sid, path: f"/audio/#/sesiones/{sid}")
    proposals.kind("minutes", load=load_minutes, apply=apply_minutes, title=lambda svc, sid: f"Acta: {title(svc, sid)}", label=label,
                   url=lambda sid, path: f"/audio/#/sesiones/{sid}" + (f"?accion={fam_proposals.split_path(path)[1]}" if path.startswith("actions/") else ""))
    proposals.tools(TOOLS, call=call_tool, rehearse=REHEARSED, covers=COVERS, things=_things, propose=_voices)
    return proposals


def propose_minutes(svc, proposals, session_id: str) -> dict:
    """Write the minutes again with the model and leave what changes as a proposal; the stored ones are not touched."""
    drafted = svc.minutes.draft(session_id)
    if drafted.get("status") != "ready":
        return drafted
    minutes = drafted["minutes"]
    current = svc.minutes.store.get(session_id)
    items = minutes_revisions.reconcile(current["action_items"], minutes["action_items"])
    old = {item["id"] for item in meeting_commitments.with_ids(current["action_items"])}
    actions = [{"id": item["id"] if item["id"] in old else None, "action": item["action"], "owner": item.get("owner") or "", "counterpart": item.get("counterpart") or "",
                "due": item.get("due_date") or (item.get("due_text") if item["id"] not in old else "") or "", "quote": (item.get("evidence") or {}).get("quote") or ""} for item in items]
    args = {"session_id": session_id, "summary": minutes["summary"].split("\n"), "decisions": minutes["decisions"], "open_questions": minutes["open_questions"],
            "participants": minutes["participants"], "actions": actions, "replace_actions": True}
    opened = proposals.open(f"hoard://talos/minutes/{session_id}", "Volver a escribir el acta", agent=minutes.get("model") or "modelo", bind=False)
    proposals.plan("minutes_edit", json.loads(json.dumps(args)), write=True, agent=minutes.get("model") or "modelo", mode="propose", proposal=opened["id"])()
    found = proposals.get(opened["id"])
    if not found["counts"]["total"]:
        proposals.withdraw(opened["id"])
        return {"status": "same", "detail": "El acta nueva dice lo mismo que la que ya está."}
    ready = proposals.ready(opened["id"], f"{found['counts']['total']} cambios sobre el acta que ya está")
    return {"status": "ready", "proposal": ready.get("id") or opened["id"], "changes": found["counts"]["total"]}
