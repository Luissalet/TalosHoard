import React from "react";
import { api } from "../api.js";
import { fmtClock } from "../format.js";

/** What was on the computer while the meeting was recorded: the screen at the moment being heard, each window that was
 * in front with its second, what was copied and the files touched. */
export default function Screen({ sessionId, moments, time, onSeek }) {
  if (!moments) return null;
  const { windows = [], copies = [], files = [] } = moments;
  if (!windows.length && !copies.length && !files.length) return null;
  const front = windows.find((w) => time >= w.at && time < w.to) || windows[0];
  const shot = front && (((front.shots || []).filter((s) => s[0] <= time + 0.5).at(-1) || [])[1] || front.frame);
  const marks = [...copies.map((c) => ({ at: c.at, key: `c${c.id}`, what: "Copiado", text: c.text, uri: c.uri })),
    ...files.map((f) => ({ at: f.at, key: `f${f.path}`, what: "Archivo", text: f.name, title: f.path }))].sort((a, b) => a.at - b.at);
  return (
    <section className="panel-white" aria-labelledby="screen-title" data-screen="">
      <h2 id="screen-title" className="mb-3 text-[17px] font-semibold">En pantalla</h2>
      {windows.length > 0 && (
        <div className="grid gap-3 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          {shot ? (
            <figure className="m-0">
              <a href={api.screenUrl(sessionId, shot)} target="_blank" rel="noreferrer" aria-label={`Abrir la captura: ${front.title || front.app}`}>
                <img src={api.screenUrl(sessionId, shot)} alt={front.title || front.app} className="block w-full rounded-md border" style={{ borderColor: "var(--line)" }} />
              </a>
              <figcaption className="help mt-1">{fmtClock(front.at)} · {front.title || front.app}</figcaption>
            </figure>
          ) : <p className="help">Sin captura de este momento.</p>}
          <div className="grid content-start gap-1 overflow-y-auto" style={{ maxHeight: 300 }}>
            {windows.map((w) => (
              <button key={w.at} type="button" className={`chapter-row ${w === front ? "current" : ""}`} onClick={() => onSeek(w.at)} aria-label={`Ir a ${w.title || w.app}, ${fmtClock(w.at)}`}>
                <span className="flex items-center gap-2">
                  {w.frame && <img src={api.screenUrl(sessionId, w.frame, true)} alt="" loading="lazy" className="rounded border" style={{ width: 64, borderColor: "var(--line)" }} />}
                  <span className="num text-[12px] font-semibold" style={{ color: "var(--accent)" }}>{fmtClock(w.at)}</span>
                  <span className="min-w-0 truncate text-[13px]" style={{ color: "var(--ink)" }}>{w.title || w.app}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
      {marks.length > 0 && (
        <div className="mt-3">
          <h3 className="label">Copias y archivos de esos momentos</h3>
          <ul className="grid gap-1 overflow-y-auto pl-0" style={{ maxHeight: 180, listStyle: "none" }}>
            {marks.map((m) => (
              <li key={m.key} className="flex flex-wrap items-center gap-2 text-[13px]">
                <button type="button" className="btn-link num" onClick={() => onSeek(m.at)} aria-label={`Ir al ${fmtClock(m.at)}`}>{fmtClock(m.at)} ▸</button>
                <span className="chip">{m.what}</span>
                {m.uri ? <a href={m.uri} className="btn-link min-w-0 break-all" data-hoard-uri={m.uri}>{m.text}</a> : <span className="min-w-0 break-all" title={m.title}>{m.text}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
