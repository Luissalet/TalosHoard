"""Who says each line of a recording.

The channel only tells the user from everybody else. The family's voice engine (Boltagon) tells the voices apart and
remembers the people whose voice has been named once. Here its answer is put into the transcript: each line gets its
voice («Voz 1», «Voz 2»…), and a line where people change is cut there. Who it thinks a voice is stays beside it, with
how sure it is, until the person says yes: a name is never written by itself.

Nothing of this runs here and no voice is kept here: sound goes to Boltagon on the same family network and the prints of
the people are only there.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx

from .audio import TRACK_SYSTEM
from .minutes import AUTO_KINDS
from .store import VOICE_LABEL

log = logging.getLogger("scribe.voices")

DEFAULT_URL = "http://127.0.0.1:5253"
BEFORE = "voices-before.json"
_NOBODY = re.compile(r"(?:otros|S\d+|Voz \d+)$")     # labels that say nothing about who it is
LINES_AT_ONCE = 200


class VoicesError(RuntimeError):
    """Why the voices could not be told apart, in words for the person."""


def engine_url() -> str:
    """Where Boltagon answers: what the environment says, the address the hub has for it, or its own port."""
    given = os.environ.get("FUNES_VOICE_URL", "").strip()
    if given:
        return given.rstrip("/")
    from funes_hoard.hoard_link import fam_open

    return (fam_open.apps(1.0).get("boltagon") or {}).get("url") or DEFAULT_URL


class VoicesService:
    def __init__(self, sessions, settings, bus=None, *, url=engine_url, client: httpx.Client | None = None):
        self.sessions, self.settings, self.bus, self._url = sessions, settings, bus, url
        self._http = client or httpx.Client(timeout=httpx.Timeout(60, connect=2), trust_env=False)
        self._pool = ThreadPoolExecutor(1, thread_name_prefix="funes-voices")
        self._lock = threading.Lock()
        self._working: dict[str, dict] = {}

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._http.close()

    # ---------- the engine ----------
    def _ask(self, method: str, path: str, **options) -> dict:
        try:
            answer = self._http.request(method, f"{self._url()}/api/speech/speakers{path}", **options)
        except httpx.HTTPError as error:
            raise VoicesError("Boltagon no contesta: ábrelo para separar las voces.") from error
        try:
            data = answer.json()
        except ValueError:
            data = {}
        if answer.status_code >= 400:
            detail = data.get("detail") if isinstance(data.get("detail"), dict) else {}
            said = (detail.get("details") or {}).get("message_es") or detail.get("message")
            raise VoicesError(said or f"Boltagon contesta {answer.status_code}.")
        return data

    def ready(self) -> bool:
        """Whether the voices can be told apart now, without waiting for anybody."""
        try:
            return self._ask("GET", "/status", timeout=2).get("state") in ("ready", "loaded")
        except VoicesError:
            return False

    # ---------- what the page and the agents see ----------
    def view(self, session_id: str) -> dict:
        session = self.sessions.get(session_id) or {}
        kept = (session.get("stats") or {}).get("voices") or {}
        here = {line["speaker"] for line in self.sessions.segments(session_id)}
        voices = [v for v in kept.get("voices") or [] if v["label"] in here]
        with self._lock:
            job = dict(self._working.get(session_id) or {})
        return {"session_id": session_id, "state": job.get("state") or ("done" if kept else "none"), "progress": job.get("progress", 1.0 if kept else 0.0),
                "error": job.get("error", ""), "voices": voices, "undo": bool(kept) and (self.sessions.session_dir(session_id) / BEFORE).is_file(),
                "can": bool(self._lines(session_id)) and self._sound(session_id) is not None}

    def _sound(self, session_id: str):
        folder = self.sessions.session_dir(session_id)
        return next((folder / f"{name}.wav" for name in (TRACK_SYSTEM, "audio", "mic") if (folder / f"{name}.wav").is_file()), None)

    def _lines(self, session_id: str) -> list[dict]:
        """The lines of everybody but the user, whose channel already says who it is."""
        lines = self.sessions.segments(session_id)
        return [line for line in lines if line["speaker"] != "yo" and not line["live"]] if any(_NOBODY.match(line["speaker"]) for line in lines) else []

    # ---------- the work ----------
    def schedule(self, session_id: str) -> dict:
        with self._lock:
            if (self._working.get(session_id) or {}).get("state") == "working":
                return dict(self._working[session_id])
            self._working[session_id] = {"state": "working", "progress": 0.0}
        self._pool.submit(self._quietly, session_id)
        return self.view(session_id)

    def _quietly(self, session_id: str) -> None:
        try:
            self.separate(session_id)
        except VoicesError:
            pass
        except Exception:  # noqa: BLE001 - the transcript stays as it was
            log.exception("the voices of %s could not be told apart", session_id)

    def after_transcription(self, session_id: str) -> None:
        """A meeting has just been transcribed: its voices are told apart before the minutes are written."""
        session = self.sessions.get(session_id)
        before = self.sessions.session_dir(session_id) / BEFORE
        if session and before.is_file():        # transcribed again: undoing would bring back lines of the other transcript
            before.unlink()
            self._keep(session_id, None)
        if session and session["kind"] in AUTO_KINDS and self.settings.get().separate_voices and self._lines(session_id) and self._sound(session_id) and self.ready():
            self._quietly(session_id)

    def separate(self, session_id: str) -> dict:
        self._note(session_id, state="working", progress=0.0, error="")
        try:
            self._separate(session_id)
        except VoicesError as error:
            self._note(session_id, state="failed", error=str(error))
            raise
        except Exception:
            self._note(session_id, state="failed", error="No se han podido separar las voces.")
            raise
        with self._lock:
            self._working.pop(session_id, None)
        if self.bus is not None:
            self.bus.publish(session_id, "voices", {"status": "done"})
        return self.view(session_id)

    def _note(self, session_id: str, **what) -> None:
        with self._lock:
            self._working.setdefault(session_id, {}).update(what)

    def _separate(self, session_id: str) -> None:
        session, lines, sound = self.sessions.get(session_id), self._lines(session_id), self._sound(session_id)
        if session is None or not lines:
            raise VoicesError("En esta sesión ya se sabe quién dice cada línea.")
        if sound is None:
            raise VoicesError("Esta sesión no tiene sonido: no se pueden separar las voces.")
        with sound.open("rb") as stream:
            talk = self._ask("POST", "/file", content=stream, headers={"content-type": "audio/wav"}, timeout=httpx.Timeout(600, connect=2),
                             params={"title": session["title"][:200], "source": f"talos/{session_id}"})
        while talk["state"] == "reviewing":
            self._note(session_id, progress=round(0.9 * talk.get("progress", 0.0), 2))
            talk = self._ask("GET", f"/{talk['id']}", params={"wait_s": 5})
        if talk["state"] != "done":
            raise VoicesError(talk.get("error_es") or talk.get("error") or "No se han podido separar las voces.")
        said: dict[int, list[dict]] = {}
        for at in range(0, len(lines), LINES_AT_ONCE):
            answer = self._ask("POST", f"/{talk['id']}/lines", timeout=httpx.Timeout(900, connect=2), json={
                "language": session["language"], "lines": [self._line(line) for line in lines[at:at + LINES_AT_ONCE]]})
            said.update({row["id"]: [p for p in row["parts"] if p.get("text")] or row["parts"] for row in answer["lines"]})
        self._write(session_id, talk, lines, said)

    @staticmethod
    def _line(line: dict) -> dict:
        out = {"id": line["id"], "start_s": line["start_s"], "end_s": max(line["end_s"], line["start_s"] + 0.1), "text": line["text"]}
        words = line.get("words") or []
        if words and len(words) == len(line["text"].split()):
            out["words"] = [{"word": w["word"].strip(), "start_s": w["start"], "end_s": w["end"]} for w in words]
        return out

    def _write(self, session_id: str, talk: dict, lines: list[dict], said: dict[int, list[dict]]) -> None:
        with self.sessions.db.lock:         # nobody corrects a line between reading it and writing it
            told = self._put(session_id, talk, lines, said)
        for voice, names in told.items():       # the person had already said it here: it is remembered for the next time
            self._remember(talk["id"], voice, max(names, key=names.get), None)

    def _put(self, session_id: str, talk: dict, lines: list[dict], said: dict[int, list[dict]]) -> dict[str, dict[str, float]]:
        # The engine takes minutes: what the person corrected or took out meanwhile stays as they left it.
        now, asked = {line["id"]: line for line in self.sessions.segments(session_id)}, lines
        lines = [now[line["id"]] for line in asked if line["id"] in now]
        for line in asked:
            here, parts = now.get(line["id"]), said.get(line["id"]) or []
            if here is not None and parts and here["text"] != line["text"]:
                most = max(parts, key=lambda p: p["end_s"] - p["start_s"])
                said[line["id"]] = [{**most, "text": here["text"], "start_s": here["start_s"], "end_s": here["end_s"]}]
        # A line the person has already given a name tells whose voice it is.
        told: dict[str, dict[str, float]] = {}
        for line in lines:
            for part in said.get(line["id"], []) if not _NOBODY.match(line["speaker"]) else []:
                if part["voice"]:
                    names = told.setdefault(part["voice"], {})
                    names[line["speaker"]] = names.get(line["speaker"], 0.0) + part["end_s"] - part["start_s"]
        labels, rows = {}, []
        for voice in sorted((v for v in talk["voices"] if not v["own"]), key=lambda v: (v["first_s"] is None, v["first_s"] or 0)):
            names = told.get(voice["id"]) or {}
            labels[voice["id"]] = max(names, key=names.get) if names else f"Voz {1 + sum(VOICE_LABEL.match(x) is not None for x in labels.values())}"
            rows.append({"label": labels[voice["id"]], "voice": voice["id"], "seconds": voice["seconds"],
                         **({"maybe": {k: voice[k] for k in ("name", "uri", "confidence")}} if voice["name"] and not names else {})})
        labels.update({v["id"]: "yo" for v in talk["voices"] if v["own"]})
        pieces = {}
        for line in lines:
            parts = said.get(line["id"]) or []
            if _NOBODY.match(line["speaker"]) and parts and any(p["voice"] in labels for p in parts):
                pieces[line["id"]] = [{"speaker": labels.get(p["voice"], line["speaker"]), "text": p.get("text") or line["text"], "start_s": p["start_s"], "end_s": p["end_s"]} for p in parts]
        folder = self.sessions.session_dir(session_id)
        folder.mkdir(parents=True, exist_ok=True)
        before = self.sessions.segments(session_id)
        cut = self.sessions.divide_segments(session_id, pieces)
        voice_of = {label: voice for voice, label in labels.items()}
        made = {str(ident): [{"id": number, "voice": voice_of.get(part["speaker"]), "speaker": part["speaker"], "text": part["text"]} for number, part in zip(cut[ident], parts)]
                for ident, parts in pieces.items()}
        (folder / BEFORE).write_text(json.dumps({"lines": before, "made": made}, ensure_ascii=False), encoding="utf-8")
        self._keep(session_id, {"id": talk["id"], "voices": rows})
        return told

    def _keep(self, session_id: str, kept: dict | None) -> None:
        stats = {**((self.sessions.get(session_id) or {}).get("stats") or {})}
        stats.pop("voices", None)
        self.sessions.update(session_id, stats={**stats, **({"voices": kept} if kept else {})})

    # ---------- names ----------
    def name(self, session_id: str, speaker: str, name: str, *, uri: str | None = None, remember: bool = True) -> int:
        """Give a voice its name in the whole session. Its print is remembered with it, so the next recording knows it."""
        changed = self.sessions.rename_speaker(session_id, speaker, name)
        kept = ((self.sessions.get(session_id) or {}).get("stats") or {}).get("voices")
        row = next((v for v in (kept or {}).get("voices") or [] if v["label"] == speaker), None)
        if row is not None:
            maybe = row.pop("maybe", None) or {}
            row["label"] = " ".join(name.split())
            self._keep(session_id, kept)
            if remember and not VOICE_LABEL.match(row["label"]):
                self._pool.submit(self._remember, kept["id"], row["voice"], row["label"], uri or (maybe.get("uri") if maybe.get("name") == row["label"] else None))
        return changed

    def _remember(self, talk: str, voice: str, name: str, uri: str | None) -> None:
        try:
            self._ask("POST", f"/{talk}/voices/{voice}", json={"name": name, "remember": True, **({"uri": uri} if uri else {})})
        except VoicesError as error:            # hours later the sound is gone: the name is in the transcript all the same
            log.info("the voice of %s is not remembered: %s", talk, error)

    def refuse(self, session_id: str, speaker: str) -> dict:
        """«It is not her»: the proposed name goes away."""
        kept = ((self.sessions.get(session_id) or {}).get("stats") or {}).get("voices")
        row = next((v for v in (kept or {}).get("voices") or [] if v["label"] == speaker), None)
        if row is None or "maybe" not in row:
            raise LookupError(f"Nobody has been proposed for {speaker!r}.")
        row.pop("maybe")
        self._keep(session_id, kept)
        self._pool.submit(self._refused, kept["id"], row["voice"])
        return self.view(session_id)

    def _refused(self, talk: str, voice: str) -> None:
        try:
            self._ask("POST", f"/{talk}/voices/{voice}", json={"not_person": True})
        except VoicesError as error:
            log.info("%s: %s", talk, error)

    def undo(self, session_id: str) -> dict:
        """The lines as they were before their voices were told apart. What the person has corrected since then stays."""
        file = self.sessions.session_dir(session_id) / BEFORE
        if not file.is_file():
            raise LookupError("There is nothing to undo in this session.")
        kept = json.loads(file.read_text(encoding="utf-8"))
        with self.sessions.db.lock:
            self.sessions.put_back(session_id, self._as_before(session_id, kept["lines"], kept["made"]))
            self._keep(session_id, None)
        file.unlink()
        return self.view(session_id)

    def _as_before(self, session_id: str, before: list[dict], made: dict[str, list[dict]]) -> list[dict]:
        now = {line["id"]: line for line in self.sessions.segments(session_id)}
        voices = ((self.sessions.get(session_id) or {}).get("stats") or {}).get("voices") or {}
        called = {voice["voice"]: voice["label"] for voice in voices.get("voices") or []}      # a voice may have got its name since
        out, old = [], {line["id"]: line for line in before}
        for ident, line in old.items():
            parts = made.get(str(ident))
            if parts is None:               # the voices did not touch it: as it is now, or gone if the person took it out
                out += [now[ident]] if ident in now else []
                continue
            here = [(part, now[part["id"]]) for part in parts if part["id"] in now]
            if not here:
                continue
            row = dict(line)
            if len(here) < len(parts) or any(part["text"] != is_now["text"] for part, is_now in here):
                row.update(text=" ".join(is_now["text"] for _, is_now in here), start_s=here[0][1]["start_s"], end_s=here[-1][1]["end_s"], words=None)
            by_hand = {is_now["speaker"] for part, is_now in here if is_now["speaker"] != called.get(part["voice"], part["speaker"])}
            if len(here) == len(parts) and len(by_hand) == 1 and len({is_now["speaker"] for _, is_now in here}) == 1:
                row["speaker"] = by_hand.pop()
            out.append(row)
        ours = {part["id"] for parts in made.values() for part in parts} | set(old)
        return sorted([*out, *(line for ident, line in now.items() if ident not in ours)], key=lambda line: (line["start_s"], line["id"]))
