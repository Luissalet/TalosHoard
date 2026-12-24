import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useCopilotRefresh, useCopilotView, useFiltersView } from "../copilot-view.js";
import { useApp } from "../App.jsx";
import { Empty } from "../components/ui.jsx";
import { STATE_COLORS, clock, duration, gb } from "../format.js";

const TIMELINE = {
  es: { title: "Cronología", loading: "Cargando cronología…", retry: "Reintentar", error: "No se ha podido cargar la cronología.",
    opened: "Inicio", closed: "Cierre", correlated: "Servicio relacionado", gpu: "Memoria de GPU", log: "Registro",
    action: "Acción", noTime: "Sin hora", source: "Ver origen" },
  en: { title: "Timeline", loading: "Loading timeline…", retry: "Retry", error: "Could not load the timeline.",
    opened: "Opened", closed: "Closed", correlated: "Related service", gpu: "GPU memory", log: "Log",
    action: "Action", noTime: "No timestamp", source: "View source" },
};

function IncidentTimeline({ item, lang }) {
  const copy = TIMELINE[lang] || TIMELINE.en;
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(false);
  const [shown, setShown] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!shown) return;
    let live = true;
    setError(false);
    api.incident(item.id).then(result => { if (live) setRows(result.timeline || []); })
      .catch(() => { if (live) setError(true); });
    return () => { live = false; };
  }, [shown, item.id, attempt]);

  return <details onToggle={event => setShown(event.currentTarget.open)}>
    <summary className="font-semibold">{copy.title}</summary>
    {error ? <div role="status">{copy.error} <button type="button" className="btn" onClick={() => setAttempt(value => value + 1)}>{copy.retry}</button></div> :
      !rows ? <p role="status">{copy.loading}</p> :
      <ol className="mt-2 space-y-2 border-l pl-3">
        {rows.map((event, index) => {
          const destination = ["log", "gpu", "correlated", "action"].includes(event.kind) ? "incident-" + item.id + "-" + event.kind : null;
          return <li key={index} className="break-words">
            <span className="help num">{event.ts == null ? copy.noTime : clock(event.ts, lang)}</span>{" · "}
            <strong>{copy[event.kind]}</strong>
            {event.name && " · " + event.name}
            {event.from && event.to && " · " + event.from + " → " + event.to}
            {event.kind === "gpu" && " · GPU " + event.gpu + " · " + event.memory_pct + "%"}
            {event.detail && <div className="mono" style={{ overflowWrap: "anywhere" }}>{event.detail}</div>}
            {destination && <button type="button" className="btn" onClick={() => document.getElementById(destination)?.focus()}>{copy.source}</button>}
          </li>;
        })}
      </ol>}
  </details>;
}

function Context({ item, t, lang }) {
  const ctx = item.context || {};
  const proc = ctx.process;
  return (
    <div className="mt-3 space-y-3 text-[12px]">
      <ul className="list-disc space-y-1 pl-5">
        {(item.explanation || []).map((sentence, i) => (
          <li key={i}>{sentence}</li>
        ))}
      </ul>
      <IncidentTimeline item={item} lang={lang} />
      {!item.closed_at && item.context?.house?.url && <a className="btn btn-sm" href={item.context.house.url} target="_blank" rel="noreferrer">{lang === "es" ? "Abrir la vigilancia" : "Open the watch"}</a>}
      {!item.context_final && <div className="help">{t("context_pending")}</div>}
      {ctx.job && (
        <div>
          <div className="label">{t("job_label")}</div>
          <div className="num" data-testid="job-context">
            {ctx.job.title}{ctx.job.kind ? ` · ${ctx.job.kind}` : ""}{ctx.job.error ? ` · ${ctx.job.error}` : ""}
            {ctx.job.url ? <> · <a href={ctx.job.url} target="_blank" rel="noreferrer">{ctx.job.url}</a></> : null}
          </div>
          {ctx.job_events?.length > 0 && (
            <div className="help num">
              {t("job_events")}: {ctx.job_events.map((e) => `${e.type.split(".").pop()}${typeof e.progress === "number" && e.type.endsWith("progress") ? ` ${Math.round(e.progress * 100)}%` : ""}`).join(" → ")}
            </div>
          )}
        </div>
      )}
      {ctx.correlated?.length > 0 && (
        <div id={"incident-" + item.id + "-correlated"} tabIndex={-1}>
          <div className="label">{t("what_else")}</div>
          {ctx.correlated.map((c, i) => (
            <div key={i} className="num">
              <span className="dot mr-2" style={{ background: STATE_COLORS[c.to] || "var(--never)" }} />
              {clock(c.ts, lang)} ({c.delta_s > 0 ? "+" : ""}{Math.round(c.delta_s)} s) · {c.name}: {c.from} → {c.to}
              {c.detail ? <span className="help"> · {c.detail}</span> : null}
            </div>
          ))}
        </div>
      )}
      {ctx.gpu?.length > 0 && (
        <div id={"incident-" + item.id + "-gpu"} tabIndex={-1}>
          <div className="label">{t("gpu_before")}</div>
          {ctx.gpu.map((g) => (
            <div key={g.gpu} className="num">
              GPU {g.gpu}: {g.last ? `${gb(g.last.mem_used_mb)} / ${gb(g.last.mem_total_mb)} (${g.last.mem_pct}%) · ${t("util")} ${g.last.util_pct ?? "—"}%` : "—"} · {t("peak")} {g.peak_pct}% {clock(g.peak_ts, lang)}
            </div>
          ))}
        </div>
      )}
      {proc && (
        <div>
          <div className="label">{t("process")}</div>
          <div className="mono">
            pid {proc.pid} {proc.name} · {proc.alive === true ? t("alive") : proc.alive === false ? t("gone") : "?"}
            {proc.cmdline ? <div className="help break-all">{proc.cmdline}</div> : null}
          </div>
        </div>
      )}
      {ctx.log_tail?.length > 0 && (
        <div id={"incident-" + item.id + "-log"} tabIndex={-1}>
          <div className="label">{t("log_tail")}</div>
          <pre className="mono overflow-x-auto rounded-md p-2" style={{ background: "var(--field)", whiteSpace: "pre-wrap" }}>
            {ctx.log_tail.map((l) => l.line).join("\n")}
          </pre>
        </div>
      )}
      {item.actions?.length > 0 && (
        <div id={"incident-" + item.id + "-action"} tabIndex={-1}>
          <div className="label">{t("actions")}</div>
          {item.actions.map((a, i) => (
            <div key={i} className="num">
              {clock(a.ts, lang)} · {a.kind}
              {a.trigger ? ` (${a.trigger}${a.method ? `, ${a.method}` : ""})` : ""}
              {a.ok !== undefined ? ` · ${a.ok ? "ok" : "✗"}` : ""} {a.detail ? `· ${a.detail}` : ""}
            </div>
          ))}
        </div>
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
    if (param) setOpen(Number(param));
  }, [param]);

  const submit = (e) => {
    e.preventDefault();
    load(filters);
  };
  useCopilotView("incidents", { open });
  useFiltersView(applied, filters);
  // The assistant finished a turn: run the same search again (what is typed in the form is left alone).
  useCopilotRefresh(() => load(appliedRef.current));

  const set = (key) => (e) => setFilters({ ...filters, [key]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const now = Date.now() / 1000;

  return (
    <div className="space-y-4">
      <h1 className="text-[22px] font-semibold">{t("nav_incidents")}</h1>
      <form className="panel grid gap-3 md:grid-cols-[1fr_1fr_1fr_auto_auto] md:items-end" onSubmit={submit}>
        <label>
          <span className="label">{t("filter_service")}</span>
          <select className="field" value={filters.service} onChange={set("service")}>
            <option value="">{t("all_services")}</option>
            {services.map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
        </label>
        <label>
          <span className="label">{t("since_label")}</span>
          <input className="field" value={filters.since} onChange={set("since")} placeholder={t("since_hint")} />
        </label>
        <label>
          <span className="label">{t("around")}</span>
          <input className="field" value={filters.at} onChange={set("at")} placeholder={t("around_hint")} />
        </label>
        <label className="flex items-center gap-2 text-[13px]">
          <input type="checkbox" checked={filters.open_only} onChange={set("open_only")} /> {t("open_only")}
        </label>
        <button type="submit" className="btn btn-primary">{t("search")}</button>
      </form>
      {error && <div className="help" style={{ color: "var(--danger)" }}>{error}</div>}
      {data && data.incidents.length === 0 && <Empty>{t("no_incidents")}</Empty>}
      <div className="space-y-2">
        {(data?.incidents || []).map((item) => {
          const expanded = open === item.id;
          const end = item.closed_at;
          return (
            <article data-hoard-thing={`hoard://talos/incident/${item.id}`} data-hoard-type="text" data-hoard-title={item.name} key={item.id} className="panel" style={{ borderColor: item.open ? "#e5534b88" : "var(--line)" }}>
              <button type="button" className="w-full cursor-pointer text-left" style={{ background: "none", border: 0, color: "inherit", font: "inherit", padding: 0 }}
                onClick={() => setOpen(expanded ? null : item.id)} aria-expanded={expanded}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="dot" style={{ background: item.open ? "var(--danger)" : item.kind === "restart" ? "var(--warn)" : "var(--ok)" }} />
                  <span className="font-semibold">{item.name}</span>
                  {item.kind === "job" && <span className="chip chip-job" data-testid="job-chip" style={{ color: "var(--warn)" }}>{t("job_chip")}</span>}
                  <span className="chip">{item.kind === "restart" ? "restart" : item.kind === "job" ? t("job_failed_chip") : `${item.from_state} → ${item.to_state}`}</span>
                  <span className="help num">{clock(item.opened_at, lang)}</span>
                  <span className="help">· {end ? `${t("lasted")} ${duration(end - item.opened_at)}` : `${t("still_open")} (${duration(now - item.opened_at)})`}</span>
                  <span className="help ml-auto">#{item.id}</span>
                </div>
                {item.probable_cause && (
                  <div className="mt-2 text-[13px]">
                    <span className="help">{t("probable_cause")}: </span>
                    {item.probable_cause}
                  </div>
                )}
              </button>
              {expanded && <Context item={item} t={t} lang={lang} />}
            </article>
          );
        })}
      </div>
    </div>
  );
}
