"""One identity per firm commitment of the minutes, kept in step between the deadline app and the agenda.

A firm commitment is an action item of the stored minutes that says who does it and by which day. Its key is the id the
item got the first time it was written, so a corrected date, owner or wording keeps the same identity, also when the
minutes are written again or a corrected copy is imported. Its address is
``hoard://talos/minutes/<session>#action:<key>``, which opens the minutes at that item.

Talos sends each commitment with the same request to Kafka (a deadline) and to People (an agenda milestone) through
``agenda_put_milestone``; the receiver keys it by origin address and key, and a repeated request id returns the
saved receipt, so a retry after a lost answer never duplicates it. When the date is corrected in the minutes Talos
sends the new date to both; when it is corrected in Kafka or People, that app sends ``agenda_apply_change`` here,
Talos stores the new date in the minutes and passes it on to the other app. A commitment that a new version of the
minutes no longer has is cancelled in both apps the next time the commitments are sent.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime
from urllib.parse import quote, unquote, urlsplit

from funes_hoard.hoard_link.fam_proposals import rehearsing
from funes_hoard.hoard_link import family

from . import minutes_revisions
from .follow_up import item_key, set_resolved, with_ids as identified
from .minutes import _ME_WORDS
from .store import VOICE_LABEL

TARGETS = ("kafka", "people")
FLOW = "talos.meeting-commitments"
TOOL = "agenda_put_milestone"
STATES = ("planned", "done", "cancelled")


def minutes_uri(session_id: str) -> str:
    return "hoard://talos/minutes/" + quote(str(session_id), safe="")


def action_locator(item_id: str) -> str:
    return "action:" + item_id


def action_id(item: dict) -> str:
    return item.get("id") or item_key("action", item.get("action"), item.get("owner"))


def _is_me(name) -> bool:
    return str(name or "").strip().lower() in _ME_WORDS


def with_ids(items: list[dict]) -> list[dict]:
    """The action items with their stable id and address fields (``id``, ``firm``)."""
    return [{**item, "firm": bool(item.get("owner") and item.get("due_date") and not VOICE_LABEL.match(item["owner"]))} for item in identified(items)]


def firm_commitments(minutes: dict) -> list[dict]:
    return [item for item in with_ids(minutes.get("action_items") or []) if item["firm"]]


def _local_day(value) -> str:
    """The local calendar day of an ISO date or date-time (an aware time is converted to local time first)."""
    text = str(value or "").strip()
    if len(text) == 10:
        return date.fromisoformat(text).isoformat()
    moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (moment.astimezone() if moment.tzinfo else moment).date().isoformat()


def _resolved(db, session_id: str) -> dict[str, str]:
    """``{item_id: done|cancelled}`` of the closed items."""
    with db.lock:
        return {row[0]: row[1] for row in db.conn.execute("SELECT item_id, outcome FROM minutes_follow_up WHERE session_id=?", (session_id,))}


def _request(app: str, session: dict, item: dict, state: str, link: dict | None = None, dossier: str = "") -> tuple[dict, str]:
    sid = session["id"]
    uri = minutes_uri(sid)
    owner, counterpart = str(item.get("owner") or ""), str(item.get("counterpart") or "")
    mine = _is_me(owner)
    person = counterpart if mine else owner
    who = ("yo" if mine else owner) + (f" → {counterpart}" if counterpart and not _is_me(counterpart) else "")
    caption = item["action"] + (f" ({who})" if who else "")
    payload = {
        "key": item["id"], "caption": caption[:300], "start": f"{item['due_date']}T09:00:00", "state": state,
        "person": person if not _is_me(person) else "", "direction": "i_owe" if mine else "owed_to_me",
        "quote": str((item.get("evidence") or {}).get("quote") or "")[:500],
    }
    if dossier and app == "kafka":
        payload["dossier"] = {"uri": dossier, "revision": "1"}
    body = {
        "v": 1, "flow_id": FLOW,
        "origin": {"uri": uri, "locator": action_locator(item["id"]), "revision": f"{item['due_date']}|{state}"},
        "scope": {"sphere": session.get("sphere") or "personal", **({"project": session["project"]} if session.get("project") else {})},
        "project": {"uri": uri, "revision": "1"}, "payload": payload,
    }
    # What was last sent again is the same request, so a retry reuses its id. Anything else is a new one, also when a
    # date goes back to a value that was sent before: the receiver would answer that one from its old receipt.
    sent = hashlib.sha256(json.dumps([app, body], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
    if link and link.get("sent") in ("", None) and not link.get("changed_there"):
        previous = ""  # a link written before the last request was kept: its id was made from the content alone
    else:
        previous = (link or {}).get("request_id") or ""
    if link and link.get("sent") == sent:
        body["request_id"] = link["request_id"]
    else:
        body["request_id"] = "talos-" + (hashlib.sha256(f"{previous}|{sent}".encode()).hexdigest()[:32] if previous else sent)
    return body, sent


def _link(db, sid: str, item_id: str, app: str) -> dict | None:
    with db.lock:
        row = db.conn.execute("SELECT uri, due, state, request_id, sent, detail FROM minutes_commitment_links WHERE session_id=? AND item_id=?"
                              " AND app=?", (sid, item_id, app)).fetchone()
    return {**dict(row), "changed_there": row["detail"] == "changed there"} if row else None


def _save_link(db, sid: str, item_id: str, app: str, request: dict, sent: str, state: str, uri: str = "", detail: str = "") -> None:
    with db.lock:
        db.conn.execute(
            "INSERT INTO minutes_commitment_links(session_id,item_id,app,uri,due,state,request_id,detail,updated_at,sent) VALUES (?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(session_id,item_id,app) DO UPDATE SET uri=CASE WHEN excluded.uri<>'' THEN excluded.uri ELSE uri END,"
            " due=excluded.due, state=excluded.state, request_id=excluded.request_id, detail=excluded.detail, updated_at=excluded.updated_at,"
            " sent=excluded.sent",
            (sid, item_id, app, uri, request["payload"]["start"][:10], state, request["request_id"], detail[:300], time.time(), sent),
        )


def _changed_there(db, sid: str, item_id: str, app: str, day: str, request_id: str) -> None:
    """The app itself moved or closed its record: what Talos last sent no longer says what it holds."""
    with db.lock:
        db.conn.execute("UPDATE minutes_commitment_links SET due=?, state='done', sent='', request_id=?, detail='changed there', updated_at=?"
                        " WHERE session_id=? AND item_id=? AND app=?", (day, request_id, time.time(), sid, item_id, app))


def links(db, session_id: str) -> dict[str, dict[str, dict]]:
    """``{item_id: {app: {uri, due, state, detail}}}`` for the commitments of one session."""
    out: dict[str, dict[str, dict]] = {}
    with db.lock:
        rows = db.conn.execute("SELECT item_id, app, uri, due, state, detail FROM minutes_commitment_links WHERE session_id=?",
                               (session_id,)).fetchall()
    for row in rows:
        out.setdefault(row["item_id"], {})[row["app"]] = {"uri": row["uri"], "due": row["due"], "state": row["state"], "detail": row["detail"]}
    return out


def _deliver(svc, session: dict, item: dict, app: str, state: str, dossier: str = "") -> dict:
    """One commitment to one app; the answer is kept with the item."""
    sid = session["id"]
    request, sent = _request(app, session, item, state, _link(svc.db, sid, item["id"], app), dossier)
    response = family.call(app, TOOL, request, timeout=40)
    result = response.get("result") if response.get("ok") else None
    if isinstance(result, dict) and result.get("status") == "done":
        ref = result.get("result") or {}
        uri = str(ref.get("uri") or "") + (f"#{ref['locator']}" if ref.get("locator") else "")
        _save_link(svc.db, sid, item["id"], app, request, sent, "withdrawn" if item.get("withdrawn") else "done", uri)
        return {"state": "done", "uri": uri, "action": (result.get("details") or {}).get("action")}
    detail = str((result or {}).get("code") or response.get("error") or "no answer")
    _save_link(svc.db, sid, item["id"], app, request, sent, "failed", detail=detail)
    return {"state": "failed", "detail": detail, "retry": "send again: the same request is reused"}


def withdrawn(db, session_id: str, minutes: dict) -> list[dict]:
    """Commitments some app still holds although the minutes no longer have them (or they lost their owner or day)."""
    firm = {item["id"] for item in firm_commitments(minutes)}
    out = []
    for item_id, held in links(db, session_id).items():
        apps = [app for app, info in held.items() if info["uri"] and info["state"] != "withdrawn"]
        if item_id in firm or not apps:
            continue
        item = minutes_revisions.last_item(db, session_id, item_id)
        if item:
            day = item.get("due_date") or next(info["due"] for info in held.values() if info["due"])
            out.append({**item, "due_date": day, "owner": item.get("owner") or "", "apps": apps, "withdrawn": True})
    return out


def keep_in_step(svc, session_id: str) -> dict | None:
    """After new minutes: the commitments that were already sent follow their new date, owner or words. What is new in
    these minutes, or gone from them, waits for the person to send the commitments."""
    if any(held for held in links(svc.db, session_id).values()):
        minutes = svc.minutes.store.get(session_id)
        firm = {item["id"] for item in firm_commitments(minutes or {})}
        known = [item_id for item_id in links(svc.db, session_id) if item_id in firm]
        if known:
            return send(svc, session_id, item_ids=known)
    return None


def send(svc, session_id: str, *, item_ids=None, skip_app: str = "", targets=TARGETS) -> dict:
    """Deliver the firm commitments of the stored minutes (or only ``item_ids``) to every target but ``skip_app``, and
    cancel there the ones the minutes no longer have."""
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
                       for i in with_ids(minutes.get("action_items") or []) if not i["firm"]], "withdrawn": []}
    failures = 0
    dossier = (archive_of(svc.db, session_id) or {}).get("dossier") or ""
    for item in firm_commitments(minutes):
        if wanted is not None and item["id"] not in wanted:
            continue
        state = resolved.get(item["id"], "planned")
        entry = {"id": item["id"], "text": item["action"], "owner": item.get("owner"), "due": item["due_date"],
                 "address": f"{minutes_uri(session_id)}#{action_locator(item['id'])}", "delivered": {}}
        for app in targets:
            if app == skip_app:
                continue
            entry["delivered"][app] = _deliver(svc, session, item, app, state, dossier)
            failures += entry["delivered"][app]["state"] == "failed"
        out["commitments"].append(entry)
    for item in withdrawn(svc.db, session_id, minutes):
        if wanted is not None and item["id"] not in wanted:
            continue
        delivered = {app: _deliver(svc, session, item, app, "cancelled", dossier) for app in item["apps"] if app in targets and app != skip_app}
        failures += sum(1 for info in delivered.values() if info["state"] == "failed")
        out["withdrawn"].append({"id": item["id"], "text": item["action"], "delivered": delivered})
    if out["commitments"] or out["withdrawn"]:
        out["state"] = "partial" if failures else "sent"
    return out


def _find(minutes: dict, item_id: str) -> int:
    for index, item in enumerate(minutes.get("action_items") or []):
        if action_id(item) == item_id:
            return index
    raise LookupError(f"No action item {item_id} in these minutes.")


def by_hand(item: dict, name: str, value) -> None:
    """Change a field of an item and remember what it said before; going back to that leaves no mark of a correction."""
    marks = item.setdefault("corrected", {})
    mark = marks.pop(name, None) or {"from": item.get(name)}
    if name == "due_date":
        if item.get("due_text"):  # the words the day was said with
            mark["words"] = item["due_text"]
        item["due_text"] = ""
    item[name] = value
    if (mark["from"] or None) != (value or None):
        marks[name] = {**mark, "to": value}
    elif mark.get("words"):
        item["due_text"] = mark["words"]
    if not marks:
        del item["corrected"]


def correct(svc, session_id: str, item_id: str, fields: dict, *, skip_app: str = "") -> dict:
    """Correct an action item (``due``, ``owner``, ``counterpart``, ``action``) and pass it on to the apps that hold it.

    The item keeps its id and what it said before, so the same deadline and appointment change and a later rewrite of
    the minutes keeps the correction. An item left without owner or day is cancelled in both apps."""
    values = {}
    if fields.get("due") is not None:
        values["due_date"] = _local_day(fields["due"]) if fields["due"] else None
    for name in ("owner", "counterpart", "action"):
        if fields.get(name) is not None:
            values[name] = " ".join(str(fields[name]).split())[:300 if name == "action" else 80]
    if values.get("action") == "":
        raise ValueError("The agreement needs its words.")
    for name in ("owner", "counterpart"):
        if _is_me(values.get(name)):
            values[name] = "yo"
    with svc.db.lock:
        minutes = svc.minutes.store.get(session_id)
        if minutes is None:
            raise LookupError("This session has no minutes yet.")
        minutes["action_items"] = identified(minutes.get("action_items"))
        item = minutes["action_items"][_find(minutes, item_id)]
        changed = {name: value for name, value in values.items() if (item.get(name) or None) != (value or None)}
        for name, value in changed.items():
            by_hand(item, name, value)
        revision = svc.minutes.store.save(minutes, "corrected") if changed else (minutes_revisions.latest(svc.db, session_id) or {}).get("revision")
    # Nobody outside is told while a proposal only tries the change.
    sent = {"state": "rehearsed"} if rehearsing() else send(svc, session_id, item_ids=[item_id], skip_app=skip_app)
    return {"session_id": session_id, "item_id": item_id, "due": item.get("due_date"), "owner": item.get("owner") or "",
            "action": item.get("action"), "changed": bool(changed), "fields": sorted(changed), "revision": revision, "sent": sent}


def set_due(svc, session_id: str, item_id: str, due: str, *, skip_app: str = "") -> dict:
    """Correct the date of one action item and pass it on to the apps that hold it."""
    return correct(svc, session_id, item_id, {"due": due}, skip_app=skip_app)


def resolve(svc, session_id: str, item_id: str, resolved: bool, outcome: str = "done", *, skip_app: str = "") -> dict:
    """Close or reopen an item of the minutes; its deadline and appointment, if it has them, close or reopen too."""
    out = set_resolved(svc.db, session_id, item_id, resolved, outcome)
    if links(svc.db, session_id).get(item_id):
        out["sent"] = send(svc, session_id, item_ids=[item_id], skip_app=skip_app)
    return out


# ------------------------------------------------------------------ versions of the minutes filed in a dossier --
def archive_of(db, session_id: str) -> dict | None:
    """The dossier of this meeting and the last version filed in it."""
    with db.lock:
        row = db.conn.execute("SELECT * FROM minutes_archive WHERE session_id=? ORDER BY revision DESC LIMIT 1", (session_id,)).fetchone()
    return {"revision": row["revision"], "dossier": row["dossier_uri"], "document": row["document_uri"],
            "document_revision": row["document_revision"]} if row else None


def revision_text(svc, session_id: str, revision: int | None = None) -> dict:
    """One version of the minutes as Markdown, with the size and hash that identify the file."""
    from .minutes import render_minutes_md

    session = svc.sessions.get(session_id)
    if session is None:
        raise LookupError(f"Unknown session: {session_id}")
    current = svc.minutes.store.get(session_id)
    if current is not None:
        minutes_revisions.remember(svc.db, current, "previous")
    row = minutes_revisions.get(svc.db, session_id, revision)
    if row is None:
        raise LookupError(f"These minutes have no version {revision}." if revision else "This session has no minutes yet.")
    text = render_minutes_md(session, {**row["content"], "revision": row["revision"]})
    data = text.encode("utf-8")
    return {"session_id": session_id, "uri": minutes_uri(session_id), "revision": row["revision"], "reason": row["reason"],
            "filename": f"Acta {_safe_name(session['title'])} v{row['revision']}.md", "mime": "text/markdown",
            "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data), "text": text, "content": row["content"]}


def _safe_name(title: str) -> str:
    return " ".join("".join(c if c.isalnum() or c in " -_." else " " for c in str(title or "reunión")).split())[:80] or "reunión"


def archive(svc, session_id: str, dossier: str = "") -> dict:
    """File the current version of the minutes in Kafka, in the dossier of the meeting (created the first time), linked
    to the version filed before. Filing the same version again answers with the document it already has."""
    version = revision_text(svc, session_id)
    session = svc.sessions.get(session_id)
    previous = archive_of(svc.db, session_id)
    if previous and previous["revision"] == version["revision"] and (not dossier or _dossier_uri(dossier) == previous["dossier"]):
        return {"status": "done", "revision": version["revision"], "dossier": previous["dossier"], "document": previous["document"], "existing": True}
    stats = dict(session.get("stats") or {})
    target = _dossier_uri(dossier) if dossier else (previous or {}).get("dossier", "") or stats.get("kafka_dossier", "")
    if not target:
        prepared = family.call("kafka", "kafka_dossier_prepare", {"question": f"Reunión: {session['title']}"[:300]}, timeout=40)
        made = prepared.get("result") if prepared.get("ok") else None
        found = ((made or {}).get("reference") or {}).get("uri")
        if not found:
            raise RuntimeError(f"Kafka did not prepare the dossier: {prepared.get('error') or (made or {}).get('error') or 'no answer'}")
        target = found
        svc.sessions.update(session_id, stats={**stats, "kafka_dossier": target})  # an attempt that fails later reuses it
    uri = minutes_uri(session_id)
    origin = {"uri": uri, "revision": str(version["revision"])}
    citations = [{"source": {**origin, "locator": action_locator(item["id"])},
                  "excerpt": (item.get("evidence") or {}).get("quote") or item["action"]}
                 for item in with_ids(version["content"].get("action_items"))]
    request = {
        "v": 1, "flow_id": FLOW, "origin": origin, "project": {"uri": uri, "revision": "1"},
        "scope": {"sphere": session.get("sphere") or "personal", **({"project": session["project"]} if session.get("project") else {})},
        "payload": {"dossier": {"uri": target, "revision": "1"}, "citations": citations,
                    "rendered": {"file": dict(origin), "mime": version["mime"], "sha256": version["sha256"], "size_bytes": version["size_bytes"]}},
    }
    if previous and previous["dossier"] == target:
        request["payload"]["previous"] = {"uri": previous["document"], "revision": previous["document_revision"] or "1"}
    request["request_id"] = "talos-acta-" + hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
    answer = family.call("kafka", "archive_revision", request, timeout=90)
    result = answer.get("result") if answer.get("ok") else None
    if not isinstance(result, dict) or result.get("status") != "done":
        raise RuntimeError(f"Kafka did not file the minutes: {(result or {}).get('code') or answer.get('error') or 'no answer'}")
    document = result["result"]
    with svc.db.lock:
        svc.db.conn.execute(
            "INSERT OR REPLACE INTO minutes_archive(session_id,revision,dossier_uri,document_uri,document_revision,created_at) VALUES (?,?,?,?,?,?)",
            (session_id, version["revision"], target, document["uri"], str(document.get("revision") or ""), time.time()))
    return {"status": "done", "revision": version["revision"], "dossier": target, "document": document["uri"], "existing": False}


def _dossier_uri(value: str) -> str:
    return value if value.startswith("hoard://") else "hoard://kafka/dossier/" + quote(value, safe="")


def _fingerprint(request: dict) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def delivery_get(db, request_id: str) -> dict:
    with db.lock:
        row = db.conn.execute("SELECT response FROM family_receipts WHERE request_id=?", (request_id,)).fetchone()
    return json.loads(row["response"]) if row else {"status": "missing", "request_id": request_id}


def replay(db, request: dict) -> dict | None:
    """The saved answer of a request that already arrived; a different content under the same id is refused."""
    request_id = str(request.get("request_id") or "")
    with db.lock:
        saved = db.conn.execute("SELECT fingerprint, response FROM family_receipts WHERE request_id=?", (request_id,)).fetchone()
    if not saved:
        return None
    return json.loads(saved["response"]) if saved["fingerprint"] == _fingerprint(request) else \
        {"status": "failed", "request_id": request_id, "code": "request_mismatch", "retryable": False}


def keep_receipt(db, request: dict, session_id: str, response: dict) -> dict:
    with db.lock:
        db.conn.execute("INSERT OR IGNORE INTO family_receipts(request_id,session_id,fingerprint,response,created_at) VALUES (?,?,?,?,?)",
                        (request["request_id"], session_id, _fingerprint(request), json.dumps(response, ensure_ascii=False), time.time()))
    return response


def apply_change(svc, request: dict) -> dict:
    """A date or state corrected in another app (``agenda_apply_change``): store it in the minutes, tell the other app."""
    request_id = str(request.get("request_id") or "")
    saved = replay(svc.db, request)
    if saved:
        return saved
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
        if _resolved(svc.db, session_id).get(item_id, "planned") != state:
            set_resolved(svc.db, session_id, item_id, state != "planned", state)
        if start:
            _changed_there(svc.db, session_id, item_id, sender, _local_day(start), request_id)
            due_result = set_due(svc, session_id, item_id, start, skip_app=sender)
        else:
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
    return keep_receipt(svc.db, request, session_id, response)
