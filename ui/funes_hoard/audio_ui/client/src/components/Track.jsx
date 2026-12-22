import React, { useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { fmtClock, speakerName } from "../format.js";
import { T } from "../say.js";

const STEPS = [5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600];
const SPEEDS = [1, 1.25, 1.5, 2];
const ICON = {
  back: "M8 3.5V1L4.5 4 8 7V4.5a4.5 4.5 0 1 1-4.5 4.5", on: "M8 3.5V1l3.5 3L8 7V4.5a4.5 4.5 0 1 0 4.5 4.5",
  play: "M4.5 2.5v11l9-5.5z", pause: "M4 3h3v10H4zM9 3h3v10H9z", copy: "M5.5 5.5h7v8h-7zM3.5 10.5v-8h7", file: "M4 1.8h5l3 3v9.4H4zM9 1.8v3h3",
};
const Icon = ({ d, full }) => <svg className="h-ic" viewBox="0 0 16 16" aria-hidden="true"><path d={ICON[d]} {...(full ? { fill: "currentColor", stroke: "none" } : {})} /></svg>;

/** One voice: the sound where it speaks, a thin line where it is silent. Painted twice, the second over what was heard. */
function Lane({ peaks, lines, total, height }) {
  const box = useRef(null);
  useEffect(() => {
    const paint = () => {
      const width = box.current?.clientWidth;
      if (!width || !total) return;
      const css = getComputedStyle(box.current);
      const scale = window.devicePixelRatio || 1;
      const count = Math.floor(width / 3);
      const speaks = new Uint8Array(count);
      for (const line of lines) {
        const from = Math.floor((line.start_s / total) * count);
        const to = Math.max(from, Math.ceil((line.end_s / total) * count) - 1);
        for (let i = from; i <= to && i < count; i += 1) speaks[i] = 1;
      }
      [...box.current.querySelectorAll("canvas")].forEach((canvas, layer) => {
        canvas.width = width * scale;
        canvas.height = height * scale;
        const pen = canvas.getContext("2d");
        pen.scale(scale, scale);
        for (let i = 0; i < count; i += 1) {
          const peak = peaks.length ? peaks[Math.min(peaks.length - 1, Math.floor((i / count) * peaks.length))] : 0.45;
          const tall = speaks[i] ? Math.max(3, Math.min(1, peak) * (height - 6)) : 1;
          pen.fillStyle = css.getPropertyValue(speaks[i] ? (layer ? "--hoard-acento" : "--hoard-tinta-3") : "--hoard-tinta-off");
          pen.globalAlpha = speaks[i] ? (layer ? 1 : 0.75) : 0.4;
          pen.fillRect(i * 3, (height - tall) / 2, 2, tall);
        }
      });
    };
    paint();
    const watch = new ResizeObserver(paint);
    watch.observe(box.current);
    window.addEventListener("talos-theme", paint);
    return () => { watch.disconnect(); window.removeEventListener("talos-theme", paint); };
  }, [peaks, lines, total, height]);
  return <div ref={box} className="a-onda" style={{ height }}><canvas /><canvas className="a-oido" /></div>;
}

/** The name of a voice; pressing it gives it another one in the whole meeting. */
function VoiceName({ voice, onRename }) {
  const [draft, setDraft] = useState(null);
  if (draft !== null) {
    const done = (save) => {
      if (save && draft.trim() && draft.trim() !== speakerName(voice.name)) onRename(voice.name, draft.trim());
      setDraft(null);
    };
    return (
      <input className="h-campo" autoFocus value={draft} maxLength={60} aria-label={T("Nombre de la voz", "Name of the voice")} onChange={(e) => setDraft(e.target.value)} onFocus={(e) => e.target.select()}
        onBlur={() => done(true)} onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); }} />
    );
  }
  return (
    <button type="button" data-voice={voice.name} data-proposal-path={`voices/${voice.id}/name`} title={T("Cambiar el nombre", "Change the name")} onClick={() => setDraft(speakerName(voice.name))}>
      {speakerName(voice.name)}
    </button>
  );
}

function Ruler({ total }) {
  const step = STEPS.find((s) => total / s <= 10) || 3600;
  const marks = [];
  for (let at = 0; at <= total - step * 0.4; at += step) marks.push(at);
  return <div className="a-regla num" aria-hidden="true">{marks.map((at) => <span key={at} style={{ left: `${(at / total) * 100}%` }}>{fmtClock(at)}</span>)}</div>;
}

/** The meeting on its clock: chapters, a lane for each voice, what was on the screen and what was copied; and the player. */
export default function Track({ ref, sessionId, session, segments, chapters, chaptersBar, voicesBar, asked, moments, sound, onTime, onPlaying, onRename }) {
  const audio = useRef(null);
  const box = useRef(null);
  const clock = useRef(null);
  const [peaks, setPeaks] = useState([]);
  const [playing, setPlaying] = useState(false);
  const [now, setNow] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [volume, setVolume] = useState(1);
  const total = Math.max(session.duration_s || 0, segments.length ? segments[segments.length - 1].end_s : 0);

  useEffect(() => {
    if (!sound) return undefined;
    let alive = true;
    api.peaks(sessionId, 800).then((r) => alive && setPeaks(r.peaks)).catch(() => {});
    return () => { alive = false; };
  }, [sessionId, sound]);

  const place = (t) => {
    box.current?.style.setProperty("--x", total ? Math.min(1, t / total) : 0);
    if (clock.current) clock.current.textContent = fmtClock(t);
  };
  const say = (t) => { place(t); setNow(t); onTime(t); };
  useEffect(() => {
    if (!playing) return undefined;
    let frame = 0;
    const tick = () => { if (audio.current) place(audio.current.currentTime); frame = requestAnimationFrame(tick); };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, total]); // eslint-disable-line react-hooks/exhaustive-deps

  const seek = (t, play = false) => {
    const at = Math.max(0, Math.min(total, t));
    say(at);
    if (!audio.current) return;
    audio.current.currentTime = at;
    if (play) audio.current.play().catch(() => {});
  };
  const toggle = () => {
    if (!audio.current) return;
    if (audio.current.paused) audio.current.play().catch(() => {}); else audio.current.pause();
  };
  const playback = (on) => { setPlaying(on); onPlaying?.(on); };
  useImperativeHandle(ref, () => ({ seek, toggle }));

  // J, K and L outside a field: back, play or pause, forward. With proposed changes on the page J and K go through them.
  useEffect(() => {
    const press = (e) => {
      if (!audio.current || e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("input,textarea,select,[contenteditable=true],dialog") || document.querySelector(".h-velo")) return;
      const key = e.key.toLowerCase();
      if (!"jkl".includes(key) || (key !== "l" && document.querySelector("[data-proposal-mark]"))) return;
      if (key === "k") toggle(); else seek(audio.current.currentTime + (key === "j" ? -10 : 10));
      e.preventDefault();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  });

  const voices = useMemo(() => {
    const found = new Map();
    for (const line of segments) {
      if (!found.has(line.speaker)) found.set(line.speaker, { id: line.id, name: line.speaker, lines: [] });
      found.get(line.speaker).lines.push(line);
    }
    return [...found.values()];
  }, [segments]);
  const height = voices.length > 3 ? 24 : 34;

  const drag = (e) => {
    if (e.button || e.target.closest("button,a,input")) return;
    const area = box.current.querySelector(".a-pistas").getBoundingClientRect();
    if (e.clientX < area.left || e.clientX > area.right) return;
    const go = (event) => seek(((event.clientX - area.left) / area.width) * total);
    go(e);
    const stop = () => { window.removeEventListener("pointermove", go); window.removeEventListener("pointerup", stop); };
    window.addEventListener("pointermove", go);
    window.addEventListener("pointerup", stop);
  };

  const windows = moments?.windows || [];
  const marks = [...(moments?.copies || []).map((c) => ({ ...c, what: "copy" })), ...(moments?.files || []).map((f) => ({ ...f, what: "file" }))].sort((a, b) => a.at - b.at);
  const front = windows.find((w) => now >= w.at && now < w.to) || null;
  const shot = front && (((front.shots || []).filter((s) => s[0] <= now + 0.5).at(-1) || [])[1] || front.frame);
  const width = (from, to) => ({ left: `${(from / total) * 100}%`, width: `${((Math.min(to, total) - from) / total) * 100}%` });
  const look = (w, frame) => window.hoardGestures?.preview?.({ title: w.title || w.app, type: "image", blocks: [{ as: "image", src: api.screenUrl(sessionId, frame || w.frame), alt: w.title }] });
  const show = (mark) => { seek(mark.at); if (mark.uri) window.hoardGestures?.preview?.(mark.uri); };
  if (!total) return null;

  return (
    <section className={`a-pista ${windows.length ? "con-pantalla" : ""}`} aria-label={T("Reproductor", "Player")}>
      <div className="a-mandos">
        {sound && (
          <>
            <button type="button" className="h-btn h-btn-0 h-btn-i" onClick={() => seek(now - 10)} aria-label={T("Atrás 10 segundos", "Back 10 seconds")} title="J"><Icon d="back" /></button>
            <button type="button" className="h-btn h-btn-1 a-toca" onClick={toggle} aria-label={playing ? T("Pausa", "Pause") : T("Escuchar", "Play")} title="K"><Icon d={playing ? "pause" : "play"} full /></button>
            <button type="button" className="h-btn h-btn-0 h-btn-i" onClick={() => seek(now + 10)} aria-label={T("Adelante 10 segundos", "Forward 10 seconds")} title="L"><Icon d="on" /></button>
          </>
        )}
        <span className="a-reloj num"><b ref={clock}>{fmtClock(now)}</b> / {fmtClock(total)}</span>
        {sound && (
          <>
            <div className="h-seg num" role="group" aria-label={T("Velocidad", "Speed")}>
              {SPEEDS.map((v) => <button key={v} type="button" aria-pressed={speed === v} onClick={() => { setSpeed(v); audio.current.playbackRate = v; }}>{String(v).replace(".", T(",", "."))}×</button>)}
            </div>
            <input type="range" className="h-des a-volumen" min="0" max="1" step="0.05" value={volume} aria-label={T("Volumen", "Volume")} onChange={(e) => { const v = Number(e.target.value); setVolume(v); audio.current.volume = v; }} />
          </>
        )}
        <span className="h-crece" />
        {voicesBar}
        {chaptersBar}
        {sound && <a className="h-btn h-btn-0 h-btn-s" href={api.audioUrl(sessionId)} download>{T("Descargar audio", "Download audio")}</a>}
      </div>
      {asked}
      <div className="a-mesa" ref={box} onPointerDown={drag}>
        <div className="a-nombres">
          {chapters?.length > 0 && <div style={{ height: 22 }} />}
          {voices.map((v) => <div key={v.id} style={{ height }}><VoiceName voice={v} onRename={onRename} /></div>)}
          {windows.length > 0 && <div style={{ height: 36 }}>{T("Pantalla", "Screen")}</div>}
          {marks.length > 0 && <div style={{ height: 24 }}>{T("Copias", "Copies")}</div>}
        </div>
        <div className="a-pistas" role="slider" tabIndex={0} aria-label={T("Posición", "Position")} aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(now)} aria-valuetext={fmtClock(now)}
          onKeyDown={(e) => { const by = { ArrowLeft: -5, ArrowRight: 5 }[e.key]; if (by) { e.preventDefault(); seek(now + by); } }}>
          {chapters?.length > 0 && (
            <div className="a-capitulos" data-look="data">
              {chapters.map((c, i) => {
                const from = i ? c.start_s : 0;
                const to = chapters[i + 1]?.start_s ?? total;
                return <button key={c.start_s} type="button" style={width(from, to)} title={`${fmtClock(c.start_s)} ${c.title}`} aria-current={now >= from && now < to ? "true" : undefined} onClick={() => seek(c.start_s, true)}>{c.title}</button>;
              })}
            </div>
          )}
          {voices.map((v) => <Lane key={v.id} peaks={peaks} lines={v.lines} total={total} height={height} />)}
          {windows.length > 0 && (
            <div className="a-tira" data-look="data">
              {windows.map((w) => (
                <button key={w.at} type="button" style={width(w.at, w.to)} title={`${fmtClock(w.at)} ${w.title || w.app}`} aria-current={w === front ? "true" : undefined} onClick={() => seek(w.at)} onDoubleClick={() => w.frame && look(w)}>
                  {w.frame && <img src={api.screenUrl(sessionId, w.frame, true)} alt="" loading="lazy" />}<span>{w.title || w.app}</span>
                </button>
              ))}
            </div>
          )}
          {marks.length > 0 && (
            <div className="a-marcas" data-look="data">
              {marks.map((m, i) => (
                <button key={`${m.what}${m.at}${m.id || m.name}`} type="button" style={{ left: `${(m.at / total) * 100}%`, maxWidth: `${(((marks[i + 1]?.at ?? total) - m.at) / total) * 100}%` }} title={`${fmtClock(m.at)} ${m.text || m.path}`} onClick={() => show(m)}
                  {...(m.uri ? { "data-hoard-thing": m.uri, "data-hoard-type": m.kind === "image" ? "image" : "text", "data-hoard-title": m.text } : {})}>
                  <Icon d={m.what} /><span>{m.text || m.name}</span>
                </button>
              ))}
            </div>
          )}
          <Ruler total={total} />
          <i className="a-aguja" />
        </div>
        {windows.length > 0 && (
          <button type="button" className="a-ahora" onClick={() => shot && look(front, shot)} disabled={!shot} aria-label={T("Lo que había en pantalla", "What was on the screen")}>
            {shot ? <img src={api.screenUrl(sessionId, shot)} alt={front.title} /> : <span />}
            <small>{front ? front.title || front.app : T("Sin captura", "No capture")}</small>
          </button>
        )}
      </div>
      {sound && <audio ref={audio} preload="metadata" src={api.audioUrl(sessionId)} onPlay={() => playback(true)} onPause={() => playback(false)} onEnded={() => playback(false)} onTimeUpdate={() => say(audio.current.currentTime)} />}
    </section>
  );
}
