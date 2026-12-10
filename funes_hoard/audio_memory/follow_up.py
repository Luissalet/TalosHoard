"""Follow-up state for actions and open questions in saved meeting minutes."""
from __future__ import annotations

import hashlib
import json
import time


def item_key(kind, text, owner):
    """Identity of a minutes item: its kind, words and owner. A corrected date keeps the same identity."""
    key = json.dumps([kind, text, owner], ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(key).hexdigest()[:24]


def _items(row, resolved):
    common = {"session_id": row["id"], "title": row["title"], "project": row["project"], "started_at": row["started_at"]}
    for kind, raw in (("action", row["action_items"]), ("question", row["open_questions"])):
        for entry in json.loads(raw):
            text, owner, due, at = (entry, None, None, None) if kind == "question" else (
                entry["action"], entry.get("owner"), entry.get("due_date"), (entry.get("evidence") or {}).get("start_s"),
            )
            item_id = item_key(kind, text, owner)
            yield {**common, "id": item_id, "kind": kind, "text": text, "owner": owner,
                   "due_date": due, "start_s": at, "resolved_at": resolved.get((row["id"], item_id))}


def follow_up(db, *, project=None, state="open", session_id=None):
    query = """SELECT s.id, s.title, s.project, s.started_at, m.action_items, m.open_questions
               FROM minutes m JOIN sessions s ON s.id=m.session_id WHERE s.status='done'"""
    with db.lock:
        projects = [row[0] for row in db.conn.execute(
            "SELECT DISTINCT s.project FROM sessions s JOIN minutes m ON s.id=m.session_id "
            "WHERE s.status='done' AND s.project<>'' ORDER BY s.project COLLATE NOCASE"
        )]
        rows = db.conn.execute(query + " AND (? IS NULL OR s.project=?) AND (? IS NULL OR s.id=?)",
                               (project, project, session_id, session_id)).fetchall()
        resolved = {(row["session_id"], row["item_id"]): row["resolved_at"] for row in db.conn.execute(
            "SELECT session_id, item_id, resolved_at FROM minutes_follow_up WHERE (? IS NULL OR session_id=?)",
            (session_id, session_id),
        )}
    items = [item for row in rows for item in _items(row, resolved)
             if state == "all" or (item["resolved_at"] is not None) == (state == "resolved")]
    items.sort(key=lambda item: (item["resolved_at"] is not None, item["due_date"] or "9999-12-31", -item["started_at"], item["id"]))
    return {"items": items, "projects": projects}


def set_resolved(db, session_id, item_id, resolved):
    if not any(item["id"] == item_id for item in follow_up(db, state="all", session_id=session_id)["items"]):
        raise LookupError("Unknown meeting follow-up item")
    with db.lock:
        if resolved:
            db.conn.execute(
                "INSERT INTO minutes_follow_up(session_id,item_id,resolved_at) VALUES (?,?,?) ON CONFLICT DO NOTHING",
                (session_id, item_id, time.time()),
            )
        else:
            db.conn.execute("DELETE FROM minutes_follow_up WHERE session_id=? AND item_id=?", (session_id, item_id))
    return {"session_id": session_id, "item_id": item_id, "resolved": resolved}
