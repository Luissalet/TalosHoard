"""Order the existing evidence attached to a service incident."""
from __future__ import annotations


def incident_timeline(incident):
    context = incident.get("context") or {}
    events = [{
        "ts": incident["opened_at"], "kind": "opened", "from": incident["from_state"],
        "to": incident["to_state"], "detail": incident.get("detail"),
    }]
    if incident.get("closed_at") is not None:
        events.append({"ts": incident["closed_at"], "kind": "closed"})
    for event in context.get("correlated", []):
        events.append({"ts": event["ts"], "kind": "correlated", "name": event["name"], "from": event.get("from"),
                       "to": event.get("to"), "detail": event.get("detail")})
    for sample in context.get("gpu", []):
        last = sample.get("last") or {}
        events.append({"ts": sample.get("peak_ts"), "kind": "gpu", "gpu": sample["gpu"], "memory_pct": sample.get("peak_pct")})
        if last.get("ts") != sample.get("peak_ts") and last.get("ts") is not None:
            events.append({"ts": last["ts"], "kind": "gpu", "gpu": sample["gpu"], "memory_pct": last.get("mem_pct")})
    for log in context.get("log_tail", []):
        events.append({"ts": log.get("ts"), "kind": "log", "detail": log.get("line"), "level": log.get("level")})
    for action in incident.get("actions", []):
        if action.get("kind") in {"recovered", "closed"} and action.get("ts") == incident.get("closed_at"):
            continue
        events.append({"ts": action.get("ts"), "kind": "action", "name": action.get("kind"), "detail": action.get("detail"),
                       "ok": action.get("ok")})
    return sorted(events, key=lambda event: (event["ts"] is None, event["ts"] or 0))
