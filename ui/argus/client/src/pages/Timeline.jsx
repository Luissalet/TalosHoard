import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { fmtDay, fmtDuration, fmtTime, localDay } from "../format.js";
import { useCopilotRefresh, useCopilotView } from "../copilot-view.js";
import { T, useActions, useArrows } from "../say.js";

const seconds = (iso) => new Date(iso).getTime() / 1000;
const phone = () => window.matchMedia("(max-width:760px)").matches;

/** The day as a strip: each window where it was, as long as it lasted. */
function Strip({ sessions, current, onPick }) {
  const from = Math.min(...sessions.map((s) => seconds(s.start)));
  const to = Math.max(...sessions.map((s) => seconds(s.end)), from + 60);
  const span = to - from;
  const step = [60, 300, 600, 900, 1800, 3600, 7200, 10800].find((s) => span / s <= 12) || 14400;
  const marks = [];
  for (let at = Math.ceil(from / step) * step; at < to; at += step) marks.push(at);
  return (
    <div className="s-tira" data-look="data" aria-label={T("El día", "The day")}>
      <div>
        {sessions.map((s) => {
          const width = ((seconds(s.end) - seconds(s.start)) / span) * 100;
          return (
            <button key={s.first_id} type="button" tabIndex={-1} aria-current={s === current ? "true" : undefined} title={`${fmtTime(s.start).slice(0, 5)} ${s.window_title || s.app}, ${fmtDuration(s.duration_s)}`}
              style={{ left: `${((seconds(s.start) - from) / span) * 100}%`, width: `${width}%` }} onClick={() => onPick(s)}>
              {width > 2.5 && s.thumbs[0] && <img src={api.thumbUrl(s.thumbs[0])} alt="" loading="lazy" />}
              {width > 9 && <span>{s.window_title || s.app}</span>}
            </button>
          );
        })}
      </div>
      <div className="num">{marks.map((at) => <span key={at} style={{ left: `${((at - from) / span) * 100}%` }}>{new Date(at * 1000).toTimeString().slice(0, 5)}</span>)}</div>
    </div>
  );
}

/** One window: its captures, one after another, and the text of the one on view. */
function Watched({ session, openFrame, onSelect }) {
  const { act, status, findSimilar } = useApp();
  const [frames, setFrames] = useState(null);
  const [at, setAt] = useState(0);
  const [detail, setDetail] = useState(null);
  const frame = frames?.[at];
  useCopilotView("timeline-session", frame ? { session: session.first_id, frame_id: frame.id, index: at, total: frames.length } : null);
  useEffect(() => {
    let alive = true;
    setFrames(null); setAt(0);
    api.timeline({ from: session.start, to: session.end, app: session.app, title: session.window_title, order: "asc", limit: 500 })
      .then((r) => alive && setFrames(r.frames)).catch(() => alive && setFrames([]));
    return () => { alive = false; };
  }, [session.first_id, session.count]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    onSelect(frame ? frame.id : null);
    if (!frame) { setDetail(null); return undefined; }
    let alive = true;
    api.frame(frame.id).then((d) => alive && setDetail(d)).catch(() => alive && setDetail(null));
    return () => { alive = false; };
  }, [frame?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!frames) return <p className="h-vacio"><span className="h-carga">{T("Cargando", "Loading")}</span></p>;
  if (!frame) return <div className="h-vacio"><b>{T("Sin capturas", "No captures")}</b></div>;
  const pin = async () => { const result = await act(() => api.pinFrame(frame.id, !detail.pinned)); if (result) setDetail((d) => ({ ...d, pinned: result.pinned })); };
  return (
    <>
      <button type="button" className="s-imagen" onClick={() => openFrame(frame.id)} aria-label={T("Abrir la captura", "Open the capture")}><img src={api.imageUrl(frame.id)} alt={session.window_title} /></button>
      {frames.length > 1 && <input type="range" className="h-des s-recorre" min={0} max={frames.length - 1} value={at} onChange={(e) => setAt(Number(e.target.value))} aria-label={T("Recorrer las capturas de esta ventana", "Go through the captures of this window")} />}
      <div className="s-acciones">
        <span className="num h-crece">{fmtTime(frame.captured_at)}{frames.length > 1 ? `, ${at + 1} ${T("de", "of")} ${frames.length}` : ""}</span>
        <button type="button" className="h-btn h-btn-0 h-btn-s" disabled={!status?.visual?.active} title={status?.visual?.active ? undefined : T("Necesita la búsqueda visual, en Ajustes", "It needs visual search, in Settings")} onClick={() => findSimilar(frame.id)}>{T("Parecidas", "Similar")}</button>
        <button type="button" className="h-btn h-btn-0 h-btn-s" disabled={!detail} aria-pressed={!!detail?.pinned} onClick={pin} title={T("Lo fijado no se borra solo", "What is pinned is never cleaned up")}>{detail?.pinned ? T("Fijada", "Pinned") : T("Fijar", "Pin")}</button>
        <button type="button" className="h-btn h-btn-s" onClick={() => openFrame(frame.id)}>{T("Abrir", "Open")}</button>
      </div>
      <h2>{session.window_title || T("Sin título", "Untitled")}</h2>
      <p className="h-sub">{session.app || T("Aplicación desconocida", "Unknown application")}, {fmtDuration(session.duration_s)}{detail && detail.monitor > 1 ? `, monitor ${detail.monitor}` : ""}</p>
      {frames.length > 1 && <div className="s-fotos">{frames.slice(0, 60).map((f, i) => <button key={f.id} type="button" aria-current={i === at ? "true" : undefined} onClick={() => setAt(i)} aria-label={fmtTime(f.captured_at)}><img src={api.thumbUrl(f.id)} alt="" loading="lazy" /></button>)}</div>}
      {detail?.text ? <pre className="s-texto">{detail.text}</pre> : frame.ocr_status !== "done" && <p className="h-sub">{frame.ocr_status === "pending" ? T("El texto se está leyendo", "The text is being read") : T("Sin texto leído", "No text read")}</p>}
    </>
  );
}

export default function Timeline({ param }) {
  const { status, openFrame, act, refresh } = useApp();
  const [days, setDays] = useState([]);
  const [day, setDay] = useState(localDay());
  const [app, setApp] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [open, setOpen] = useState(null); // first_id of the window on view (stable while today grows)
  const [frame, setFrame] = useState(null);

  // #/linea/<capture>: the day it was taken, with that capture open.
  useEffect(() => {
    if (!param) return;
    api.frame(param).then((f) => { setDay(localDay(new Date(f.captured_at))); openFrame(Number(param)); }).catch((e) => setError(e.message));
  }, [param]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    api.days().then((d) => {
      setDays(d.days);
      if (!param && d.days.length && !d.days.some((x) => x.day === localDay())) setDay((current) => (current === localDay() ? d.days[0].day : current));
    }).catch(() => {});
  }, [status?.frames_total]); // eslint-disable-line react-hooks/exhaustive-deps

  const load = useCallback(async () => {
    try {
      setData(await api.sessions({ day })); // the app filter is applied client-side so the dropdown keeps every app
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, [day]);
  useEffect(() => { setOpen(null); load(); }, [load]);
  useEffect(() => {
    if (day !== localDay() || status?.state !== "watching") return undefined;
    const timer = setInterval(load, 15000); // today keeps growing
    return () => clearInterval(timer);
  }, [day, status?.state, load]);

  const sessions = useMemo(() => (data?.sessions || []).filter((s) => !app || s.app === app).reverse(), [data, app]); // newest first
  const current = sessions.find((s) => s.first_id === open) || sessions[0] || null;
  useCopilotView("timeline", {
    day,
    app: app || null,
    open_session: current ? { first_id: current.first_id, app: current.app, window_title: current.window_title, start: current.start, end: current.end, count: current.count, duration_s: Math.round(current.duration_s) } : null,
  });
  // The assistant finished a turn (it may have deleted a range or captured more): reload the day and the open session in place.
  useCopilotRefresh(() => { load(); api.days().then((d) => setDays(d.days)).catch(() => {}); });

  const info = useMemo(() => days.find((d) => d.day === day), [days, day]);
  const apps = useMemo(() => {
    const totals = new Map();
    for (const s of data?.sessions || []) totals.set(s.app, (totals.get(s.app) || 0) + s.duration_s);
    return [...totals.entries()].sort((a, b) => b[1] - a[1]);
  }, [data]);
  const total = (key) => sessions.reduce((n, s) => n + s[key], 0);
  const known = days.map((d) => d.day).sort();
  const before = known.filter((d) => d < day).at(-1);
  const after = known.find((d) => d > day);

  const deleteDay = async () => {
    if (!window.confirm(T(`¿Borrar para siempre todas las capturas del ${fmtDay(day)}?`, `Delete every capture of ${fmtDay(day)} for good?`))) return;
    await act(() => api.deleteRange(day, day), T("Capturas borradas.", "Captures deleted."));
    load();
    refresh();
  };
  const pick = (s) => { setOpen(s.first_id); if (phone()) openFrame(s.first_id); };
  const arrows = useArrows(sessions, current, (s) => setOpen(s.first_id), () => frame && openFrame(frame));
  useActions([
    { id: "today", title: T("Ver hoy", "See today"), keywords: "hoy today", when: day !== localDay(), run: () => setDay(localDay()) },
    { id: "delete-day", title: T("Borrar las capturas de este día", "Delete the captures of this day"), keywords: "borrar delete", when: sessions.length > 0, run: deleteDay },
  ]);

  return (
    <div className="s-dia">
      <header className="h-herr">
        <button type="button" className="h-btn h-btn-0 h-btn-i" disabled={!before} onClick={() => setDay(before)} aria-label={T("Día anterior", "Previous day")}><svg className="h-ic" viewBox="0 0 16 16"><path d="M10 3L5 8l5 5" /></svg></button>
        <input type="date" className="h-campo" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} list="days-with-data" aria-label={T("Día", "Day")} />
        <datalist id="days-with-data">{days.map((d) => <option key={d.day} value={d.day} />)}</datalist>
        <button type="button" className="h-btn h-btn-0 h-btn-i" disabled={!after} onClick={() => setDay(after)} aria-label={T("Día siguiente", "Next day")}><svg className="h-ic" viewBox="0 0 16 16"><path d="M6 3l5 5-5 5" /></svg></button>
        {days.length > 1 && <select className="h-sel" value={info ? day : ""} onChange={(e) => e.target.value && setDay(e.target.value)} aria-label={T("Días con capturas", "Days with captures")}>{!info && <option value="">{T("Días con capturas", "Days with captures")}</option>}{days.map((d) => <option key={d.day} value={d.day}>{fmtDay(d.day)} ({d.frames})</option>)}</select>}
        <select className="h-sel" value={app} onChange={(e) => setApp(e.target.value)} aria-label={T("Aplicación", "Application")}>
          <option value="">{T("Todas las aplicaciones", "All applications")}</option>
          {apps.map(([name, time]) => <option key={name} value={name}>{name || T("Desconocida", "Unknown")} ({fmtDuration(time)})</option>)}
        </select>
        <span className="h-crece" />
        {sessions.length > 0 && <span className="h-sub num">{T(`${total("count")} capturas, ${fmtDuration(total("duration_s"))}`, `${total("count")} captures, ${fmtDuration(total("duration_s"))}`)}{info?.hidden ? T(`, ${info.hidden} ocultas`, `, ${info.hidden} hidden`) : ""}</span>}
        <button type="button" className="h-btn h-btn-0 h-btn-x" disabled={!sessions.length} onClick={deleteDay}>{T("Borrar el día", "Delete the day")}</button>
      </header>
      {error && <p className="h-aviso" role="alert"><span className="h-crece">{error}</span></p>}
      {data && !sessions.length ? (
        <div className="h-vacio"><b>{days.length ? T("Sin capturas este día", "No captures this day") : T("Todavía no hay capturas", "No captures yet")}</b>
          {!days.length && status?.state === "disabled" && <a className="h-btn" href="#/ajustes">{T("Activar la captura", "Turn capture on")}</a>}
          {!days.length && status?.state === "watching" && <span className="h-carga">{T("Mirando", "Watching")}</span>}
        </div>
      ) : data && (
        <>
          <Strip sessions={sessions} current={current} onPick={pick} />
          <div className="s-dos">
            <div className="h-rueda" tabIndex={0} onKeyDown={arrows} aria-label={T("Ventanas", "Windows")}>
              <table className="h-tabla">
                <thead><tr><th>{T("Hora", "Time")}</th><th>{T("Ventana", "Window")}</th><th className="s-c3">{T("Aplicación", "Application")}</th><th className="h-num">{T("Tiempo", "Length")}</th><th className="h-num s-c5">{T("Capturas", "Captures")}</th></tr></thead>
                <tbody>
                  {sessions.map((s) => (
                    <tr key={s.first_id} aria-selected={s === current} data-elegida={s === current ? "" : undefined} onClick={() => pick(s)} onDoubleClick={() => openFrame(frame && s === current ? frame : s.first_id)}
                      data-hoard-thing={`hoard://talos/capture/${s === current && frame ? frame : s.first_id}`} data-hoard-type="image" data-hoard-title={s.window_title || s.app}>
                      <td className="num">{fmtTime(s.start).slice(0, 5)}</td>
                      <td><span>{s.thumbs[0] && <img src={api.thumbUrl(s.thumbs[0])} alt="" loading="lazy" />}<b>{s.window_title || T("Sin título", "Untitled")}</b></span></td>
                      <td className="s-c3">{s.app}</td>
                      <td className="h-num num">{fmtDuration(s.duration_s)}</td>
                      <td className="h-num num s-c5">{s.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {current && !phone() && <aside className="s-lado h-rueda"><Watched session={current} openFrame={openFrame} onSelect={setFrame} /></aside>}
          </div>
        </>
      )}
    </div>
  );
}
