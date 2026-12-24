import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { fmtClock } from "../format.js";

const SPEEDS = [1, 1.25, 1.5, 1.75, 2];

/** Native audio element plus a waveform-lite bar (peaks) that seeks on click. */
export default function Player({ sessionId, duration, seekTo, onTime, chapters }) {
  const audio = useRef(null);
  const [peaks, setPeaks] = useState([]);
  const [time, setTime] = useState(0);
  const [speed, setSpeed] = useState(1);
  const total = (audio.current && audio.current.duration) || duration || 0;

  useEffect(() => {
    let alive = true;
    api.peaks(sessionId, 240).then((r) => alive && setPeaks(r.peaks)).catch(() => {});
    return () => { alive = false; };
  }, [sessionId]);

  useEffect(() => {
    if (seekTo == null || !audio.current) return;
    audio.current.currentTime = seekTo.t;
    if (seekTo.play !== false) audio.current.play().catch(() => {});
  }, [seekTo]);

  const onUpdate = () => {
    const t = audio.current ? audio.current.currentTime : 0;
    setTime(t);
    if (onTime) onTime(t);
  };
  const clickWave = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    if (audio.current && total) audio.current.currentTime = ratio * total;
  };
  const played = total ? time / total : 0;
  const jump = (t) => { if (audio.current && total) audio.current.currentTime = Math.max(0, Math.min(total, t)); };

  // J, K and L outside a field or dialog: ten seconds back, play or pause, ten seconds forward.
  useEffect(() => {
    const press = (e) => {
      if (!audio.current || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("input, textarea, select, [contenteditable=true], [role=dialog], dialog") || document.querySelector("[role=dialog], dialog[open]")) return;
      const key = e.key.toLowerCase();
      if (key === "k") { if (audio.current.paused) audio.current.play().catch(() => {}); else audio.current.pause(); }
      else if (key === "j" || key === "l") jump(audio.current.currentTime + (key === "j" ? -10 : 10));
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });

  return (
    <div>
      <div className="wave" onClick={clickWave} role="slider" tabIndex={0} onKeyDown={(e) => { const by = { ArrowLeft: -5, ArrowRight: 5 }[e.key]; if (by && audio.current) { e.preventDefault(); jump(audio.current.currentTime + by); } }} aria-label="Posición" aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(time)}>
        {peaks.map((p, index) => (
          <i key={index} className={index / peaks.length <= played ? "played" : ""} style={{ height: `${Math.max(4, p * 100)}%` }} />
        ))}
        {total > 0 && (chapters || []).map((c) => (
          <span key={c.start_s} className="chapter-tick" style={{ left: `${Math.min(100, (c.start_s / total) * 100)}%` }} title={`${fmtClock(c.start_s)} · ${c.title}`} />
        ))}
        <span className="cursor" style={{ left: `${played * 100}%` }} />
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <audio ref={audio} controls preload="metadata" src={api.audioUrl(sessionId)} onTimeUpdate={onUpdate} onSeeked={onUpdate} className="min-w-0 flex-1" style={{ height: 36 }} />
        <select className="field field-sm w-auto num" value={speed} aria-label="Velocidad" onChange={(e) => { const next = Number(e.target.value); setSpeed(next); audio.current.playbackRate = next; }}>
          {SPEEDS.map((v) => <option key={v} value={v}>{String(v).replace(".", ",")}×</option>)}
        </select>
        <span className="help num">{fmtClock(time)} / {fmtClock(total)}</span>
      </div>
    </div>
  );
}
