"""Versions of the minutes of a session, and the identity of each agreement across them.

Minutes change: the model writes them again, somebody imports a corrected copy, or a date or an owner is fixed by hand.
Every saved version is kept with its number and reason, and an agreement that is still the same keeps its id, so the
deadline and the appointment made from it follow the correction instead of being created twice.

``reconcile`` pairs the action items of the new version with those of the last one: the same id, the same words and
owner, the same quote, the same moment of the recording or a close enough wording. A correction made by hand survives
a rewrite of the minutes unless the new version itself says something different from what the person corrected.
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from difflib import SequenceMatcher

from .follow_up import with_ids

CORRECTABLE = ("owner", "counterpart", "action", "due_date")
CONTENT = ("summary", "decisions", "action_items", "open_questions", "participants")
REASONS = ("generated", "imported", "corrected", "restored", "previous")


def _fold(text) -> str:
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    return re.sub(r"[^\w]+", " ", "".join(c for c in plain if not unicodedata.combining(c))).strip()


def _score(old: dict, new: dict) -> float:
    """How surely two action items are the same agreement; 0 when they are not."""
    if new.get("id") and new["id"] == old.get("id"):
        return 10.0
    a, b = _fold(old.get("action")), _fold(new.get("action"))
    words = SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0
    corrected = old.get("corrected") or {}
    if "action" in corrected:  # the new version may still carry the words from before the correction
        before = _fold(corrected["action"].get("from"))
        words = max(words, SequenceMatcher(None, before, b, autojunk=False).ratio() if before and b else 0.0)
    owners = {_fold(old.get("owner")), _fold((corrected.get("owner") or {}).get("from"))} - {""}
    same_owner = _fold(new.get("owner")) in owners
    ev_old, ev_new = old.get("evidence") or {}, new.get("evidence") or {}
    quote_old, quote_new = _fold(ev_old.get("quote")), _fold(ev_new.get("quote"))
    same_quote = bool(quote_old) and quote_old == quote_new
    at_old, at_new = float(ev_old.get("start_s") or 0), float(ev_new.get("start_s") or 0)
    near = at_old > 0 and at_new > 0 and abs(at_old - at_new) <= 4
    if (same_quote and words >= 0.3) or (near and words >= 0.45) or words >= 0.82 or (same_owner and words >= 0.65):
        return words * 2 + (1.0 if same_quote else 0) + (0.8 if near else 0) + (0.5 if same_owner else 0)
    return 0.0


def reconcile(old_items: list[dict], new_items: list[dict]) -> list[dict]:
    """The new action items with the ids (and the corrections made by hand) of the agreements they continue."""
    old_items, new_items = with_ids(old_items), [dict(item) for item in new_items or []]
    ranked = sorted(((_score(old, new), i, j) for i, old in enumerate(old_items) for j, new in enumerate(new_items)),
                    key=lambda found: (-found[0], found[1], found[2]))
    taken_old, taken_new = set(), set()
    for score, i, j in ranked:
        if score <= 0 or i in taken_old or j in taken_new:
            continue
        taken_old.add(i)
        taken_new.add(j)
        old, new = old_items[i], new_items[j]
        by_hand = new.get("id") == old["id"]  # an edit of the stored item already carries its own corrections
        new["id"] = old["id"]
        if by_hand or not old.get("corrected"):
            continue
        kept = {field: change for field, change in old["corrected"].items() if new.get(field) in (change.get("from"), change.get("to"))}
        for field, change in kept.items():
            new[field] = change["to"]
            if field == "due_date":
                new["due_text"] = ""
        if kept:
            new["corrected"] = kept
    reused = {new_items[j]["id"] for j in taken_new}
    for j, new in enumerate(new_items):
        if j not in taken_new and new.get("id") in reused:
            new.pop("id")
    return with_ids(new_items)


def content_of(minutes: dict) -> dict:
    out = {key: minutes.get(key) or ("" if key == "summary" else []) for key in CONTENT}
    extra = (minutes.get("stats") or {}).get("acta")
    if extra:
        out["acta"] = extra
    out["model"] = minutes.get("model") or ""
    return out


def latest(db, session_id: str) -> dict | None:
    with db.lock:
        row = db.conn.execute("SELECT * FROM minutes_revisions WHERE session_id=? ORDER BY revision DESC LIMIT 1", (session_id,)).fetchone()
    return _row(row) if row else None


def _row(row) -> dict:
    return {"session_id": row["session_id"], "revision": row["revision"], "reason": row["reason"], "created_at": row["created_at"],
            "content": json.loads(row["content"])}


def remember(db, minutes: dict, reason: str) -> int:
    """Keep this version when it differs from the last one; returns its number."""
    content = content_of(minutes)
    content["action_items"] = with_ids(content["action_items"])
    with db.lock:
        last = latest(db, minutes["session_id"])
        if last and {**last["content"], "model": ""} == {**content, "model": ""}:
            return last["revision"]
        number = (last["revision"] if last else 0) + 1
        db.conn.execute("INSERT INTO minutes_revisions(session_id, revision, reason, content, created_at) VALUES (?,?,?,?,?)",
                        (minutes["session_id"], number, reason, json.dumps(content, ensure_ascii=False),
                         minutes.get("created_at") if reason == "previous" else time.time()))
    return number


def get(db, session_id: str, revision: int | None = None) -> dict | None:
    if revision is None:
        return latest(db, session_id)
    with db.lock:
        row = db.conn.execute("SELECT * FROM minutes_revisions WHERE session_id=? AND revision=?", (session_id, int(revision))).fetchone()
    return _row(row) if row else None


def last_item(db, session_id: str, item_id: str) -> dict | None:
    """An action item as it was in the last version that had it."""
    with db.lock:
        rows = db.conn.execute("SELECT content FROM minutes_revisions WHERE session_id=? ORDER BY revision DESC", (session_id,)).fetchall()
    for row in rows:
        for item in with_ids(json.loads(row["content"]).get("action_items") or []):
            if item["id"] == item_id:
                return item
    return None


def changes(before: dict | None, after: dict) -> list[dict]:
    """What one version changed over the one before it, agreement by agreement."""
    if not before:
        return []
    old = {item["id"]: item for item in with_ids(before.get("action_items") or [])}
    new = {item["id"]: item for item in with_ids(after.get("action_items") or [])}
    out = []
    for item_id, item in new.items():
        if item_id not in old:
            out.append({"kind": "added", "id": item_id, "text": item.get("action") or ""})
            continue
        for field in CORRECTABLE:
            if (old[item_id].get(field) or "") != (item.get(field) or ""):
                out.append({"kind": "changed", "id": item_id, "text": item.get("action") or "", "field": field,
                            "from": old[item_id].get(field) or "", "to": item.get(field) or ""})
    out += [{"kind": "removed", "id": item_id, "text": item.get("action") or ""} for item_id, item in old.items() if item_id not in new]
    for field in ("summary", "decisions", "open_questions"):
        if (before.get(field) or "") != (after.get(field) or ""):
            out.append({"kind": "section", "field": field})
    return out


def listing(db, session_id: str) -> list[dict]:
    """Every version, newest first, with its changes and where it was filed."""
    with db.lock:
        rows = [_row(row) for row in db.conn.execute("SELECT * FROM minutes_revisions WHERE session_id=? ORDER BY revision", (session_id,))]
        filed = {row["revision"]: {"dossier": row["dossier_uri"], "document": row["document_uri"], "created_at": row["created_at"]}
                 for row in db.conn.execute("SELECT * FROM minutes_archive WHERE session_id=?", (session_id,))}
    out, before = [], None
    for row in rows:
        out.append({"revision": row["revision"], "reason": row["reason"], "created_at": row["created_at"],
                    "action_items": len(row["content"].get("action_items") or []), "changes": changes(before, row["content"]),
                    "archived": filed.get(row["revision"])})
        before = row["content"]
    return out[::-1]
