"""One identity per firm commitment of the minutes, kept in step between the deadline app and the agenda.

A firm commitment is an action item of the stored minutes that says who does it and by which day. Its key is the
follow-up id (kind, words and owner), so a corrected date keeps the same identity. Its address is
``hoard://talos/minutes/<session>#action:<key>``, which opens the minutes at that item.

Talos sends each commitment with the same request to Kafka (a deadline) and to People (an agenda milestone) through
``agenda_put_milestone``; the receiver keys it by origin address and key, and a repeated request id returns the
saved receipt, so a retry after a lost answer never duplicates it. When the date is corrected in the minutes Talos
sends the new date to both; when it is corrected in Kafka or People, that app sends ``agenda_apply_change`` here,
Talos stores the new date in the minutes and passes it on to the other app.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime
from urllib.parse import quote, unquote, urlsplit

from funes_hoard.hoard_link import family

from .follow_up import item_key, set_resolved
from .minutes import _ME_WORDS

TARGETS = ("kafka", "people")
FLOW = "talos.meeting-commitments"
TOOL = "agenda_put_milestone"
STATES = ("planned", "done", "cancelled")


def minutes_uri(session_id: str) -> str:
    return "hoard://talos/minutes/" + quote(str(session_id), safe="")


def action_locator(item_id: str) -> str:
    return "action:" + item_id


def action_id(item: dict) -> str:
    return item_key("action", item.get("action"), item.get("owner"))


def _is_me(name) -> bool:
    return str(name or "").strip().lower() in _ME_WORDS


def with_ids(items: list[dict]) -> list[dict]:
    """The action items with their stable id and address fields (``id``, ``firm``)."""
    return [{**item, "id": action_id(item), "firm": bool(item.get("owner") and item.get("due_date"))} for item in items or []]


def firm_commitments(minutes: dict) -> list[dict]:
    return [item for item in with_ids(minutes.get("action_items") or []) if item["firm"]]


def _local_day(value) -> str:
    """The local calendar day of an ISO date or date-time (an aware time is converted to local time first)."""
    text = str(value or "").strip()
    if len(text) == 10:
        return date.fromisoformat(text).isoformat()
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (moment.astimezone() if moment.tzinfo else moment).date().isoformat()


def _resolved(db, session_id: str) -> set[str]:
    with db.lock:
        return {row[0] for row in db.conn.execute("SELECT item_id FROM minutes_follow_up WHERE session_id=?", (session_id,))}


def _request(app: str, session: dict, item: dict, state: str) -> dict:
    sid = session["id"]
    uri = minutes_uri(sid)
    owner, counterpart = str(item.get("owner") or ""), str(item.get("counterpart") or "")
    mine = _is_me(owner)
    person = counterpart if mine else owner
    caption = f"{item['action']} ({'yo' if mine else owner}{' → ' + counterpart if counterpart and not _is_me(counterpart) else ''})"
    payload = {
        "key": item["id"], "caption": caption[:300], "start": f"{item['due_date']}T09:00:00", "state": state,
        "person": person if not _is_me(person) else "", "direction": "i_owe" if mine else "owed_to_me",
        "quote": str((item.get("evidence") or {}).get("quote") or "")[:500],
    }
    body = {
        "v": 1, "flow_id": FLOW,
        "origin": {"uri": uri, "locator": action_locator(item["id"]), "revision": f"{item['due_date']}|{state}"},
        "scope": {"sphere": session.get("sphere") or "personal", **({"project": session["project"]} if session.get("project") else {})},
        "project": {"uri": uri, "revision": "1"}, "payload": payload,
    }
    # The same commitment with the same date and state is the same request: a retry reuses its id.
    body["request_id"] = "talos-" + hashlib.sha256(json.dumps([app, body], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
    return body


def _save_link(db, sid: str, item_id: str, app: str, request: dict, state: str, uri: str = "", detail: str = "") -> None:
    with db.lock:
        db.conn.execute(
            "INSERT INTO minutes_commitment_links(session_id,item_id,app,uri,due,state,request_id,detail,updated_at) VALUES (?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(session_id,item_id,app) DO UPDATE SET uri=CASE WHEN excluded.uri<>'' THEN excluded.uri ELSE uri END,"
            " due=excluded.due, state=excluded.state, request_id=excluded.request_id, detail=excluded.detail, updated_at=excluded.updated_at",
            (sid, item_id, app, uri, request["payload"]["start"][:10], state, request["request_id"], detail[:300], time.time()),
        )


def links(db, session_id: str) -> dict[str, dict[str, dict]]:
    """``{item_id: {app: {uri, due, state, detail}}}`` for the commitments of one session."""
    out: dict[str, dict[str, dict]] = {}
    with db.lock:
        rows = db.conn.execute("SELECT item_id, app, uri, due, state, detail FROM minutes_commitment_links WHERE session_id=?",
                               (session_id,)).fetchall()
    for row in rows:
        out.setdefault(row["item_id"], {})[row["app"]] = {"uri": row["uri"], "due": row["due"], "state": row["state"], "detail": row["detail"]}
    return out


def send(svc, session_id: str, *, item_ids=None, skip_app: str = "", targets=TARGETS) -> dict:
    """Deliver the firm commitments of the stored minutes (or only ``item_ids``) to every target but ``skip_app``."""
    session = svc.sessions.get(session_id)
    if session is None:
        raise LookupError(f"Unknown session: {session_id}")
    minutes = svc.minutes.store.get(session_id)
    if minutes is None:
        raise LookupError("This session has no minutes yet; write them first.")
    resolved = _resolved(svc.db, session_id)
    wanted = set(item_ids) if item_ids else None
    out = {"session_id": session_id, "uri": minutes_uri(session_id), "state": "empty", "commitments": [],
           "skipped": [{"id": i["id"], "text": i["action"], "reason": "no owner" if not i.get("owner") else "no date"}
                       for i in with_ids(minutes.get("action_items") or []) if not i["firm"]]}
    failures = 0
    for item in firm_commitments(minutes):
        if wanted is not None and item["id"] not in wanted:
            continue
        state = "done" if item["id"] in resolved else "planned"
        entry = {"id": item["id"], "text": item["action"], "owner": item.get("owner"), "due": item["due_date"],
                 "address": f"{minutes_uri(session_id)}#{action_locator(item['id'])}", "delivered": {}}
        for app in targets:
            if app == skip_app:
                continue
            request = _request(app, session, item, state)
            response = family.call(app, TOOL, request, timeout=20)
            result = response.get("result") if response.get("ok") else None
            if isinstance(result, dict) and result.get("status") == "done":
                ref = result.get("result") or {}
                uri = str(ref.get("uri") or "") + (f"#{ref['locator']}" if ref.get("locator") else "")
                _save_link(svc.db, session_id, item["id"], app, request, "done", uri)
                entry["delivered"][app] = {"state": "done", "uri": uri, "action": (result.get("details") or {}).get("action")}
            else:
                failures += 1
                detail = str((result or {}).get("code") or response.get("error") or "no answer")
                _save_link(svc.db, session_id, item["id"], app, request, "failed", detail=detail)
                entry["delivered"][app] = {"state": "failed", "detail": detail, "retry": "send again: the same request is reused"}
        out["commitments"].append(entry)
    if out["commitments"]:
        out["state"] = "partial" if failures else "sent"
    return out


def _find(minutes: dict, item_id: str) -> int:
    for index, item in enumerate(minutes.get("action_items") or []):
        if action_id(item) == item_id:
            return index
    raise LookupError(f"No action item {item_id} in these minutes.")


def set_due(svc, session_id: str, item_id: str, due: str, *, skip_app: str = "") -> dict:
    """Correct the date of one action item and pass it on to the apps that hold it."""
    day = _local_day(due)
    minutes = svc.minutes.store.get(session_id)
    if minutes is None:
        raise LookupError("This session has no minutes yet.")
    index = _find(minutes, item_id)
    item = minutes["action_items"][index]
    changed = item.get("due_date") != day
    if changed:
        item.setdefault("due_original", item.get("due_date"))
        item["due_date"], item["due_text"] = day, ""
        svc.minutes.store.save(minutes)
    sent = send(svc, session_id, item_ids=[item_id], skip_app=skip_app)
    return {"session_id": session_id, "item_id": item_id, "due": day, "changed": changed, "sent": sent}


def _fingerprint(request: dict) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def delivery_get(db, request_id: str) -> dict:
    with db.lock:
        row = db.conn.execute("SELECT response FROM family_receipts WHERE request_id=?", (request_id,)).fetchone()
    return json.loads(row["response"]) if row else {"status": "missing", "request_id": request_id}


def apply_change(svc, request: dict) -> dict:
    """A date or state corrected in another app (``agenda_apply_change``): store it in the minutes, tell the other app."""
    request_id = str(request.get("request_id") or "")
    fingerprint = _fingerprint(request)
    with svc.db.lock:
        saved = svc.db.conn.execute("SELECT fingerprint, response FROM family_receipts WHERE request_id=?", (request_id,)).fetchone()
    if saved:
        return json.loads(saved["response"]) if saved["fingerprint"] == fingerprint else \
            {"status": "failed", "request_id": request_id, "code": "request_mismatch", "retryable": False}
    payload = request.get("payload") or {}
    original = payload.get("original") or {}
    address = urlsplit(str(original.get("uri") or ""))
    prefix = "/"
    if address.scheme != "hoard" or address.netloc != "talos" or not address.path.startswith("/minutes/"):
        return {"status": "failed", "request_id": request_id, "code": "not_talos_minutes", "retryable": False}
    session_id = unquote(address.path[len("/minutes/"):].strip(prefix))
    item_id = str(payload.get("key") or "")
    sender = urlsplit(str((request.get("origin") or {}).get("uri") or "")).netloc
    state = payload.get("state") if payload.get("state") in STATES else "planned"
    try:
        minutes = svc.minutes.store.get(session_id)
        if minutes is None or svc.sessions.get(session_id) is None:
            raise LookupError("unknown minutes")
        _find(minutes, item_id)
        start = payload.get("start") or payload.get("due")
        due_result = set_due(svc, session_id, item_id, start, skip_app=sender) if start else None
        resolved = item_id in _resolved(svc.db, session_id)
        if (state != "planned") != resolved:
            set_resolved(svc.db, session_id, item_id, state != "planned")
            due_result = {"sent": send(svc, session_id, item_ids=[item_id], skip_app=sender)}
    except (LookupError, ValueError) as error:
        return {"status": "failed", "request_id": request_id, "code": "not_found" if isinstance(error, LookupError) else "invalid",
                "detail": str(error)[:200], "retryable": False}
    minutes = svc.minutes.store.get(session_id)
    item = minutes["action_items"][_find(minutes, item_id)]
    passed_on = {app: info for c in ((due_result or {}).get("sent") or {}).get("commitments", []) for app, info in c["delivered"].items()}
    response = {"status": "done", "request_id": request_id,
                "result": {"uri": minutes_uri(session_id), "locator": action_locator(item_id), "revision": f"{item.get('due_date')}|{state}"},
                "outputs": [], "details": {"due": item.get("due_date"), "state": state, "passed_on": passed_on}}
    with svc.db.lock:
        svc.db.conn.execute("INSERT OR IGNORE INTO family_receipts(request_id,session_id,fingerprint,response,created_at) VALUES (?,?,?,?,?)",
                            (request_id, session_id, fingerprint, json.dumps(response, ensure_ascii=False), time.time()))
    return response
