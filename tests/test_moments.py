"""What was on the computer during a meeting, on the meeting's own clock, read from the other modules' databases."""
import sqlite3
from pathlib import Path

from test_materials import meeting, talos  # noqa: F401 - fixture
from test_modules import quiet_engines  # noqa: F401 - fixture


def kept(c, sid):
    """A meeting of 100 s with three windows, two copies (one sensitive) and one file."""
    c.svc.db.conn.execute("UPDATE sessions SET duration_s = 100, origin = 'recording' WHERE id = ?", (sid,))
    c.svc.db.conn.commit()
    start = c.svc.sessions.get(sid)["started_at"]
    folder = lambda key: Path(c.app.state.modules[key].data_dir)  # noqa: E731
    for key in ("screen", "clipboard", "activity"):
        folder(key).mkdir(parents=True, exist_ok=True)
    screen = sqlite3.connect(folder("screen") / "argus-hoard.db")
    screen.execute("CREATE TABLE IF NOT EXISTS frames (id INTEGER PRIMARY KEY, captured_at REAL, until_at REAL, day TEXT, monitor INTEGER, app TEXT, window_title TEXT, image_path TEXT, "
                   "thumb_path TEXT, width INTEGER, height INTEGER, phash TEXT, bytes INTEGER, ocr_status TEXT, pinned INTEGER DEFAULT 0, origin TEXT)")
    rows = [(0, 20, "Llamada"), (20, 40, "Plano"), (40, 41, "Avisos"), (41, 70, "Plano"), (70, 100, "Hoja"), (300, 320, "Después")]
    for i, (a, b, title) in enumerate(rows, 1):
        screen.execute("INSERT INTO frames (id, captured_at, until_at, day, monitor, app, window_title, image_path, thumb_path, width, height, phash, bytes, ocr_status, origin) "
                       "VALUES (?, ?, ?, '', 1, 'app', ?, ?, ?, 10, 10, '', 1, 'done', 'capture')", (i, start + a, start + b, title, f"{i}.webp", f"{i}.t.webp"))
        (folder("screen") / "frames").mkdir(exist_ok=True)
        (folder("screen") / "frames" / f"{i}.webp").write_bytes(b"full")
        (folder("screen") / "frames" / f"{i}.t.webp").write_bytes(b"small")
    screen.commit()
    clips = sqlite3.connect(folder("clipboard") / "echo-hoard.db")
    clips.executemany("INSERT INTO clips (id, kind, text, sha256, sensitive, first_seen_at, last_seen_at) VALUES (?, 'text', ?, ?, ?, ?, ?)",
                      [(i, text, str(i), hidden, at, at) for i, text, hidden, at in ((1, "7,20 × 5,40 m", 0, start + 30), (2, "una clave", 1, start + 31), (3, "otra cosa", 0, start + 900))])
    clips.commit()
    activity = sqlite3.connect(folder("activity") / "funes.sqlite3")
    activity.execute("CREATE TABLE IF NOT EXISTS file_events (id INTEGER PRIMARY KEY, ts REAL, path TEXT)")
    activity.execute("INSERT INTO file_events (ts, path) VALUES (?, 'C:\\planos\\sala.pdf')", (start + 25,))
    activity.commit()


def test_the_screen_and_the_copies_are_laid_over_the_meeting(talos):  # noqa: F811
    sid = meeting(talos)
    kept(talos, sid)
    found = talos.get(f"/api/meetings/{sid}/moments").json()
    assert [(w["at"], w["to"], w["title"]) for w in found["windows"]] == [(0, 20, "Llamada"), (20, 40, "Plano"), (41, 70, "Plano"), (70, 100, "Hoja")]  # a glance at the notices is not a window
    assert [(c["at"], c["text"]) for c in found["copies"]] == [(30, "7,20 × 5,40 m")] and found["files"][0]["name"] == "sala.pdf"
    out = talos.post("/api/agent/call", json={"name": "meeting_moments", "arguments": {"session_id": sid, "at": 85, "seconds": 10}}, headers={"Authorization": "Bearer " + talos.app.state.token}).json()
    assert [w["title"] for w in out["windows"]] == ["Hoja"] and not out["copies"]
    assert "meeting_moments" in [t["name"] for t in talos.get("/api/agent/tools").json()["tools"]]
    assert talos.get(f"/api/meetings/{sid}/screen/2").content == b"full" and talos.get(f"/api/meetings/{sid}/screen/2?small=1").content == b"small"
    assert talos.get(f"/api/meetings/{sid}/screen/6").status_code == 404  # taken after the meeting
    assert talos.get("/api/meetings/nope/moments").status_code == 404


def test_the_preview_of_the_recording_shows_the_screen(talos):  # noqa: F811
    sid = meeting(talos)
    kept(talos, sid)
    blocks = talos.get("/api/family/things/preview", params={"uri": f"hoard://talos/recording/{sid}"}).json()["blocks"]
    gallery = next(b for b in blocks if b["as"] == "gallery")
    assert gallery["images"] and "Plano" in " ".join(i["alt"] for i in gallery["images"])


def test_imported_sound_has_no_screen(talos):  # noqa: F811
    sid = meeting(talos)
    kept(talos, sid)
    talos.svc.db.conn.execute("UPDATE sessions SET origin = 'import' WHERE id = ?", (sid,))
    talos.svc.db.conn.commit()
    found = talos.get(f"/api/meetings/{sid}/moments").json()
    assert not found["windows"] and not found["copies"]
