"""What was on the computer while a meeting was being recorded: the window in front, the copies and the files, second by second.

The screen, the clipboard and the activity are kept by three modules that never knew about the recording; here they are
laid over its clock. It is read from their databases, so it works with those modules off, and only holds what they had
already decided to keep: nothing hidden by an exclusion, nothing marked as sensitive.
"""
from __future__ import annotations

from pathlib import Path

MIN_GAP_S = 6.0      # two looks at the same window closer than this are one
SHORT_S = 3.0        # a window seen for less, between two looks at another, is a glance
TOOL = {
    "name": "meeting_moments",
    "description": "What was on the computer during one recorded meeting, on the meeting's own clock (seconds from its start): `windows` (from, to, app, "
                   "title, `frame` and `shots` [second, frame] when captures were kept), `copies` (clipboard texts, never sensitive ones) and `files` touched. Use it to know what people "
                   "were looking at when something was said. `at` and `seconds` narrow it to one moment. Reads what the Screen, Clipboard and Activity "
                   "modules kept; they may be off.",
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    "inputSchema": {"type": "object", "required": ["session_id"], "additionalProperties": False, "properties": {
        "session_id": {"type": "string", "description": "The session (scribe_list)."},
        "at": {"type": "number", "description": "Second of the meeting to look at; without it, the whole meeting."},
        "seconds": {"type": "number", "minimum": 1, "description": "How much around `at` (default 30)."}}},
}


def _merged(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    for row in rows:
        last = out[-1] if out else None
        if last and (last["app"], last["title"]) == (row["app"], row["title"]) and row["at"] - last["to"] <= MIN_GAP_S:
            last["to"] = max(last["to"], row["to"])
            last["frames"] += row["frames"]
        else:
            if last:
                last["to"] = min(last["to"], row["at"]) if last["to"] > row["at"] else last["to"]
            out.append(row)
    return out


def _windows(materials, start: float, end: float) -> list[dict]:
    rows = materials._rows("screen", "SELECT id, captured_at, until_at, app, window_title FROM frames WHERE origin = 'capture' AND until_at > ? AND captured_at < ? "
                                     "ORDER BY captured_at, id LIMIT 4000", (start, end))
    seen = [{"at": max(0.0, r["captured_at"] - start), "to": min(end, r["until_at"]) - start, "app": r["app"], "title": r["window_title"], "frames": [[round(max(0.0, r["captured_at"] - start), 1), r["id"]]]} for r in rows]
    if not seen:  # no captures: the activity log still knows which window was in front
        rows = materials._rows("activity", "SELECT start_ts, end_ts, app, title FROM spans WHERE kind = 'active' AND end_ts > ? AND start_ts < ? ORDER BY start_ts LIMIT 4000", (start, end))
        seen = [{"at": max(0.0, r["start_ts"] - start), "to": min(end, r["end_ts"]) - start, "app": r["app"], "title": r["title"], "frames": []} for r in rows]
    merged = _merged(seen)
    return [w for i, w in enumerate(merged) if w["to"] - w["at"] >= SHORT_S or not (0 < i < len(merged) - 1 and merged[i - 1]["title"] == merged[i + 1]["title"])]


def moments(materials, session_id: str, at: float | None = None, seconds: float = 30) -> dict | None:
    session = materials._one("audio", "SELECT id, title, started_at, ended_at, duration_s, origin FROM sessions WHERE id = ?", (session_id,))
    if session is None:
        return None
    start = session["started_at"]
    length = session["duration_s"] or max(0.0, (session["ended_at"] or start) - start)
    out = {"session_id": session_id, "title": session["title"], "seconds": length, "windows": [], "copies": [], "files": []}
    if session["origin"] != "recording" or not length:  # imported sound: its clock is not the one of this computer
        return out
    since, until = (0.0, length) if at is None else (max(0.0, at - seconds / 2), min(length, at + seconds / 2))
    end = start + length
    out["windows"] = [{"at": round(w["at"], 1), "to": round(w["to"], 1), "app": w["app"], "title": w["title"], "frame": w["frames"][len(w["frames"]) // 2][1] if w["frames"] else None,
                       "shots": w["frames"][:: max(1, len(w["frames"]) // 40)]}
                      for w in _windows(materials, start, end) if w["to"] > since and w["at"] < until]
    out["copies"] = [{"at": round(r["last_seen_at"] - start, 1), "id": r["id"], "kind": r["kind"], "text": " ".join((r["text"] or "").split())[:300], "uri": f"hoard://talos/clip/{r['id']}"}
                     for r in materials._rows("clipboard", "SELECT id, kind, text, last_seen_at FROM clips WHERE sensitive = 0 AND deleted_at IS NULL AND last_seen_at BETWEEN ? AND ? "
                                                           "ORDER BY last_seen_at LIMIT 400", (start + since, start + until))]
    files: dict[str, dict] = {}
    for r in materials._rows("activity", "SELECT ts, path FROM file_events WHERE ts BETWEEN ? AND ? ORDER BY ts LIMIT 2000", (start + since, start + until)):
        files.setdefault(r["path"], {"at": round(r["ts"] - start, 1), "path": r["path"], "name": r["path"].replace("\\", "/").rsplit("/", 1)[-1]})
    out["files"] = list(files.values())[:200]
    return out


def picture(materials, session_id: str, frame: int, small: bool) -> Path | None:
    """A capture shown beside its meeting: only the ones taken while it was being recorded."""
    row = materials._one("audio", "SELECT started_at, duration_s FROM sessions WHERE id = ? AND origin = 'recording'", (session_id,))
    shot = materials._one("screen", "SELECT image_path, thumb_path, captured_at, until_at FROM frames WHERE id = ?", (frame,))
    if row is None or shot is None or shot["until_at"] < row["started_at"] or shot["captured_at"] > row["started_at"] + (row["duration_s"] or 0):
        return None
    path = Path(materials.folders("screen")) / "frames" / (shot["thumb_path"] if small else shot["image_path"])
    return path if path.is_file() else None


def by_chapter(found: dict, chapters: list[dict]) -> list[tuple[dict, dict]]:
    """For each chapter, the window that was in front the longest and has a picture: ``[(chapter, window)]``."""
    out = []
    marks = chapters or [{"start_s": 0.0, "title": found["title"]}]
    for i, chapter in enumerate(marks):
        end = marks[i + 1]["start_s"] if i + 1 < len(marks) else found["seconds"]
        times: dict[tuple, float] = {}
        best: dict[tuple, dict] = {}
        for w in found["windows"]:
            shared = min(w["to"], end) - max(w["at"], chapter["start_s"])
            if w["frame"] and shared > 0:
                key = (w["app"], w["title"])
                times[key] = times.get(key, 0.0) + shared
                best.setdefault(key, w)
        if times:
            out.append((chapter, best[max(times, key=times.get)]))
    return out


def install(app, materials) -> None:
    from fastapi import HTTPException, Query
    from fastapi.responses import FileResponse

    @app.get("/api/meetings/{session_id}/moments")
    def read(session_id: str, at: float | None = None, seconds: float = Query(30, ge=1)):
        found = moments(materials, session_id, at, seconds)
        if found is None:
            raise HTTPException(404, "Unknown session")
        return found

    @app.get("/api/meetings/{session_id}/screen/{frame}")
    def screen(session_id: str, frame: int, small: bool = False):
        path = picture(materials, session_id, frame, small)
        if path is None:
            raise HTTPException(404, "That capture is not part of this meeting")
        return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})
