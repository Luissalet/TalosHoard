"""Incidents of the Sparks, told by the app that looks after them.

Prometheus restarts, reloads and brings back what lives on the Sparks, also with this machine off. When the Hub is there it
puts on the bus one ``prometheus.house.happened`` for each thing that needs a person and another when it is over, with the
same ``id``. Each becomes one incident of kind ``house`` with the times it really had, so the page tells what happened
while nobody was around. They are never announced again: whoever had to know was told by Prometheus.

If the poller already has the fall of that app open or closed at that time, the account goes into that incident instead.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from .incidents import Incidents

log = logging.getLogger("cassandra.house")

EVENT = "prometheus.house.happened"
SAME_FALL_S = 300.0


def _text(value: Any, n: int) -> str:
    return " ".join(str(value if value is not None else "").split())[:n]


class HouseIncidents:
    def __init__(self, db: Any, incidents: Incidents):
        self.db, self.incidents = db, incidents

    def process(self, events: list[dict[str, Any]]) -> dict[str, int]:
        """Newly stored bus events, oldest first. Returns ``{opened, closed, joined}`` for tests and logs."""
        counts = {"opened": 0, "closed": 0, "joined": 0}
        for event in events:
            if event.get("type") != EVENT or not isinstance(event.get("data"), dict):
                continue
            try:
                self._one(event["data"], counts)
            except Exception:  # noqa: BLE001 - the mirror must keep going
                log.exception("an incident of the Sparks could not be kept")
        return counts

    def _one(self, data: dict[str, Any], counts: dict[str, int]) -> None:
        ref, at = _text(data.get("id"), 40), float(data.get("t") or 0)
        if not ref or not at:
            return
        ended = float(data["ended"]) if data.get("ended") else None
        story = {"id": ref, "kind": _text(data.get("kind"), 40), "name": _text(data.get("name"), 80), "es": _text(data.get("es"), 300), "en": _text(data.get("en"), 300),
                 "detail": _text(data.get("detail"), 300), "tries": int(data.get("tries") or 0), "url": _text(data.get("url"), 300)}
        mine = self.db.one("SELECT id, closed_at FROM incidents WHERE kind = 'house' AND json_extract(context, '$.house.id') = ?", (ref,))
        service = _text(data.get("app"), 80) or "prometheus"
        if mine is None:
            seen = self._seen(service, at, ended) if data.get("app") else None
            if seen is not None:
                self._join(seen, story, ended, counts)
                return
            context = {"correlated": [], "gpu": [], "log_tail": [], "process": None, "system": None, "port": None, "house": story, "causes": []}
            cur = self.db.execute(
                "INSERT INTO incidents(service, kind, opened_at, from_state, to_state, detail, probable_cause, context, context_final) VALUES (?, 'house', ?, 'up', 'down', ?, ?, ?, 1)",
                (service, at, story["detail"], story["en"], json.dumps(context, ensure_ascii=False)))
            mine = {"id": int(cur.lastrowid), "closed_at": None}
            counts["opened"] += 1
        else:
            item = self.incidents.get(int(mine["id"]))
            self.db.execute("UPDATE incidents SET detail = ?, probable_cause = ?, context = ? WHERE id = ?",
                            (story["detail"], story["en"], json.dumps({**item["context"], "house": story}, ensure_ascii=False), mine["id"]))
        if ended and mine["closed_at"] is None:
            self.incidents.close(service, max(ended, at), "up", incident_id=int(mine["id"]))
            counts["closed"] += 1

    def _seen(self, service: str, at: float, ended: Optional[float]) -> Optional[dict[str, Any]]:
        """The incident the poller has of the same fall: one that was open at that time, give or take five minutes."""
        until = (ended or at) + SAME_FALL_S
        return self.db.one("SELECT id FROM incidents WHERE service = ? AND kind NOT IN ('job', 'house') AND opened_at BETWEEN ? AND ? ORDER BY opened_at LIMIT 1", (service, at - SAME_FALL_S, until))

    def _join(self, seen: dict[str, Any], story: dict[str, Any], ended: Optional[float], counts: dict[str, int]) -> None:
        item = self.incidents.get(int(seen["id"]))
        context = {**item["context"], "house": story}
        self.db.execute("UPDATE incidents SET context = ? WHERE id = ?", (json.dumps(context, ensure_ascii=False), item["id"]))
        if ended and not any(a.get("kind") == "house" and a.get("ref") == story["id"] for a in item["actions"]):
            self.incidents.add_action(item["id"], {"ts": ended, "kind": "house", "ref": story["id"], "detail": story["en"]})
        counts["joined"] += 1
