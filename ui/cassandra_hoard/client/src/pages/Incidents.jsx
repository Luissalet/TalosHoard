import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useCopilotRefresh, useCopilotView, useFiltersView } from "../copilot-view.js";
import { useApp } from "../App.jsx";
import { STATE_COLORS, clock, duration, gb } from "../format.js";
import { T, useActions, useArrows } from "../say.js";

const phone = () => window.matchMedia("(max-width:760px)").matches;
const KINDS = { opened: T("Empieza", "Starts"), closed: T("Vuelve", "Back"), correlated: T("A la vez", "Meanwhile"), gpu: T("Memoria de GPU", "GPU memory"), log: T("Registro", "Log"), action: T("Acción", "Action") };

/** Everything that happened around the failure, in order. */
function Timeline({ item, lang }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setError(false); setRows(null);
    api.incident(item.id).then((result) => { if (live) setRows(result.timeline || []); }).catch(() => { if (live) setError(true); });
    return () => { live = false; };
  }, [item.id, item.closed_at, attempt]);
  if (error) return <p role="status">{T("No se ha podido cargar.", "It could not be loaded.")} <button type="button" className="h-btn h-btn-s" onClick={() => setAttempt((value) => value + 1)}>{T("Reintentar", "Try again")}</button></p>;
  if (!rows) return <p role="status"><span className="h-carga">{T("Cargando", "Loading")}</span></p>;
  return (
    <ol className="c-crono">
      {rows.map((event, index) => (
        <li key={index} data-kind={event.kind}>
          <span className="num">{event.ts == null ? "" : clock(event.ts, lang)}</span>
          <div><b>{KINDS[event.kind] || event.kind}</b> {[event.name, event.from && event.to && `${event.from} → ${event.to}`, event.kind === "gpu" && `GPU ${event.gpu}, ${event.memory_pct} %`].filter(Boolean).join(", ")}
            {event.detail && <div className={event.kind === "log" ? "mono" : "h-sub"}>{event.detail}</div>}</div>
        </li>
      ))}
    </ol>
  );
}

function Context({ item, t, lang }) {
  const ctx = item.context || {};
  const proc = ctx.process;
  return (
    <div className="c-contexto">
      {(item.explanation || []).map((sentence, i) => <p key={i}>{sentence}</p>)}
      {!item.context_final && <p className="h-sub">{t("context_pending")}</p>}
      {!item.closed_at && ctx.house?.url && <p><a className="h-btn" href={ctx.house.url} target="_blank" rel="noreferrer">{T("Abrir la vigilancia", "Open the watch")}</a></p>}
      <h3>{T("Cronología", "Timeline")}</h3>
      <Timeline item={item} lang={lang} />
      {ctx.job && (
        <section><h3>{t("job_label")}</h3>
          <div className="num" data-testid="job-context">{[ctx.job.title, ctx.job.kind, ctx.job.error].filter(Boolean).join(", ")}{ctx.job.url ? <> <a href={ctx.job.url} target="_blank" rel="noreferrer">{ctx.job.url}</a></> : null}</div>
          {ctx.job_events?.length > 0 && <div className="h-sub num">{t("job_events")}: {ctx.job_events.map((e) => `${e.type.split(".").pop()}${typeof e.progress === "number" && e.type.endsWith("progress") ? ` ${Math.round(e.progress * 100)}%` : ""}`).join(" → ")}</div>}
        </section>
      )}
      {ctx.correlated?.length > 0 && (
        <section><h3>{t("what_else")}</h3>
          {ctx.correlated.map((c, i) => <div key={i} className="num"><i className="dot" style={{ background: STATE_COLORS[c.to] || "var(--never)" }} /> {clock(c.ts, lang)} ({c.delta_s > 0 ? "+" : ""}{Math.round(c.delta_s)} s) {c.name}: {c.from} → {c.to}{c.detail ? <span className="h-sub"> {c.detail}</span> : null}</div>)}
        </section>
      )}
      {ctx.gpu?.length > 0 && (
        <section><h3>{t("gpu_before")}</h3>
          {ctx.gpu.map((g) => <div key={g.gpu} className="num">GPU {g.gpu}: {g.last ? `${gb(g.last.mem_used_mb)} / ${gb(g.last.mem_total_mb)} (${g.last.mem_pct} %), ${t("util")} ${g.last.util_pct ?? "—"} %` : "—"}, {t("peak")} {g.peak_pct} % {clock(g.peak_ts, lang)}</div>)}
        </section>
      )}
      {proc && (
        <section><h3>{t("process")}</h3>
          <div className="mono">pid {proc.pid} {proc.name}, {proc.alive === true ? t("alive") : proc.alive === false ? t("gone") : "?"}{proc.cmdline ? <div className="h-sub">{proc.cmdline}</div> : null}</div>
        </section>
      )}
      {ctx.log_tail?.length > 0 && <section><h3>{t("log_tail")}</h3><pre className="mono">{ctx.log_tail.map((l) => l.line).join("\n")}</pre></section>}
      {item.actions?.length > 0 && (
        <section><h3>{t("actions")}</h3>
          {item.actions.map((a, i) => <div key={i} className="num">{clock(a.ts, lang)} {a.kind}{a.trigger ? ` (${a.trigger}${a.method ? `, ${a.method}` : ""})` : ""}{a.ok !== undefined ? (a.ok ? ", ok" : `, ${T("falló", "failed")}`) : ""}{a.detail ? `, ${a.detail}` : ""}</div>)}
        </section>
      )}
    </div>
  );
}

export default function Incidents({ param }) {
  const { t, lang } = useApp();
  const [services, setServices] = useState([]);
  const [filters, setFilters] = useState({ service: "", open_only: false, since: "7d", at: "" });
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(param ? Number(param) : null);
  const [alone, setAlone] = useState(null); // an incident opened by its address that is not in the list on view
  const [error, setError] = useState(null);
  const [applied, setApplied] = useState(filters);
  const appliedRef = useRef(filters); // the filters whose results are on screen (the form may hold something newer)

  const load = useCallback(async (f) => {
    appliedRef.current = f;
    setApplied(f);
    try {
      const params = { service: f.service, open_only: f.open_only || undefined, since: f.at ? undefined : f.since, at: f.at || undefined, window_min: f.at ? 30 : undefined };
      setData(await api.incidents(params));
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    api.services().then((d) => setServices(d.services)).catch(() => {});
    load(filters);
    const timer = setInterval(() => load(appliedRef.current), 20000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (!param) return;
    setOpen(Number(param));
    api.incident(param).then((r) => setAlone(r.incident || r)).catch(() => {});
  }, [param]);

  const apply = (patch) => { const next = { ...filters, ...patch }; setFilters(next); load(next); };
  const submit = (e) => { e.preventDefault(); load(filters); };
  useCopilotView("incidents", { open });
  useFiltersView(applied, filters);
  // The assistant finished a turn: run the same search again (what is typed in the form is left alone).
  useCopilotRefresh(() => load(appliedRef.current));

  const now = Date.now() / 1000;
  const listed = data?.incidents || [];
  const rows = alone && alone.id && alone.opened_at && !listed.some((i) => i.id === alone.id) ? [alone, ...listed] : listed;
  const current = rows.find((i) => i.id === open) || (phone() ? null : rows[0]) || null;
  const kindOf = (item) => (item.kind === "restart" ? T("reinicio", "restart") : item.kind === "job" ? t("job_failed_chip") : item.kind === "house" ? (item.closed_at ? T("se arregló solo", "put itself right") : T("te necesita", "needs you")) : item.from_state && item.to_state ? `${item.from_state} → ${item.to_state}` : "");
  const lasted = (item) => duration((item.closed_at || now) - item.opened_at);
  const arrows = useArrows(rows, current, (i) => setOpen(i.id));
  useActions([{ id: "open-only", title: T("Ver solo los abiertos", "See only the open ones"), keywords: "abiertos open", when: !filters.open_only, run: () => apply({ open_only: true }) }]);

  return (
    <div className="c-incidentes" data-ve={open && current ? "uno" : undefined}>
      <form className="h-herr" onSubmit={submit}>
        <select className="h-sel" value={filters.service} onChange={(e) => apply({ service: e.target.value })} aria-label={t("filter_service")}>
          <option value="">{t("all_services")}</option>
          {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <label className="c-campo">{t("since_label")}<input className="h-campo" value={filters.since} onChange={(e) => setFilters({ ...filters, since: e.target.value })} title={t("since_hint")} /></label>
        <label className="c-campo">{t("around")}<input className="h-campo" value={filters.at} onChange={(e) => setFilters({ ...filters, at: e.target.value })} placeholder={t("around_hint")} /></label>
        <label className="c-campo"><input type="checkbox" role="switch" className="h-int" checked={filters.open_only} onChange={(e) => apply({ open_only: e.target.checked })} />{t("open_only")}</label>
        <button type="submit" className="h-btn">{t("search")}</button>
        <span className="h-crece" />
        <span className="h-sub num">{rows.length || ""}</span>
      </form>
      {error && <p className="h-aviso" role="alert"><span className="h-crece">{error}</span></p>}
      <div className="c-dos">
        <div className="h-rueda" tabIndex={0} onKeyDown={arrows} aria-label={t("nav_incidents")}>
          {data && !rows.length ? <div className="h-vacio"><b>{t("no_incidents")}</b></div> : data && (
            <table className="h-tabla">
              <thead><tr><th>{t("filter_service")}</th><th className="c-c2">{T("Qué", "What")}</th><th>{T("Cuándo", "When")}</th><th className="h-num">{T("Duración", "Length")}</th></tr></thead>
              <tbody>
                {rows.map((item) => (
                  <tr key={item.id} aria-selected={item === current} data-elegida={item === current ? "" : undefined} onClick={() => setOpen(item.id)} data-hoard-thing={`hoard://talos/incident/${item.id}`} data-hoard-type="incident" data-hoard-title={item.name}>
                    <td><i className="dot" style={{ background: item.open ? "var(--danger)" : item.kind === "restart" ? "var(--warn)" : "var(--ok)" }} /> <b>{item.name}</b>{item.kind === "job" && <span className="h-ins h-ins-on" data-testid="job-chip">{t("job_chip")}</span>} <span className="h-sub">{(item.kind === "house" && item.context?.house?.[lang === "es" ? "es" : "en"]) || item.probable_cause}</span></td>
                    <td className="c-c2">{kindOf(item)}</td>
                    <td className="num">{clock(item.opened_at, lang)}</td>
                    <td className={`h-num num ${item.closed_at ? "" : "c-mal"}`}>{lasted(item)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        {current && (
          <aside className="c-lado h-rueda">
            <button type="button" className="h-btn c-vuelve" onClick={() => setOpen(null)}>{T("Volver", "Back")}</button>
            <h2>{current.name}</h2>
            <p className={current.closed_at ? "" : "c-mal"}>{clock(current.opened_at, lang)}, {current.closed_at ? `${t("lasted")} ${lasted(current)}` : `${t("still_open")} (${lasted(current)})`}</p>
            {current.probable_cause && current.kind !== "house" && <div className="c-dato"><span>{t("probable_cause")}</span><span>{current.probable_cause}</span></div>}
            <Context key={current.id} item={current} t={t} lang={lang} />
          </aside>
        )}
      </div>
    </div>
  );
}
