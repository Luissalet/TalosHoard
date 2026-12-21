import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useEditorSnapshot, useTurnRefresh } from "../copilot.js";
import { changedFields } from "../copilot-context.js";
import { useApp } from "../App.jsx";
import { fmtClock, fmtDateTime, KIND_LABEL, speakerName } from "../format.js";
import { T } from "../say.js";

export default function Buscar() {
  const { route } = useApp();
  const sessionId = route.query.get("session_id") || "";
  const sessionTitle = route.query.get("session_title") || "";
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const queryKey = JSON.stringify({ q: q.trim(), kind, from, to, session_id: sessionId });
  const currentResult = result?.key === queryKey ? result.data : null;
  const currentError = error?.key === queryKey ? error.message : null;

  const [tick, setTick] = useState(0);

  useEffect(() => {
    let current = true;
    setResult(null); setError(null); setLoading(q.trim().length >= 2);
    if (q.trim().length < 2) return undefined;
    const timer = setTimeout(() => {
      api.search({ q: q.trim(), kind, from, to, session_id: sessionId }).then((r) => {
        if (current) setResult({ key: queryKey, data: r });
      }).catch((e) => { if (current) setError({ key: queryKey, message: e.message }); })
        .finally(() => { if (current) setLoading(false); });
    }, 250);
    return () => { current = false; clearTimeout(timer); };
  }, [queryKey, tick]); // eslint-disable-line react-hooks/exhaustive-deps

  // After an assistant turn the same search runs again in place (the typed filters are untouched).
  useTurnRefresh(() => setTick((n) => n + 1));
  useEditorSnapshot(() => {
    const fields = changedFields({ q: "", kind: "", from: "", to: "" }, { q, kind, from, to });
    return { kind: "search-form", object_id: null, dirty: Object.keys(fields).length > 0, fields,
      scope: { session_id: sessionId || null }, applied_query: currentResult ? JSON.parse(queryKey) : null };
  });
  const clearScope = () => {
    const params = new URLSearchParams(route.query);
    params.delete("session_id"); params.delete("session_title");
    window.location.hash = `#/buscar${params.size ? `?${params}` : ""}`;
  };

  const many = currentResult && T(`${currentResult.total} ${currentResult.total === 1 ? "coincidencia" : "coincidencias"} en ${currentResult.sessions.length} ${currentResult.sessions.length === 1 ? "sesión" : "sesiones"}`,
    `${currentResult.total} ${currentResult.total === 1 ? "match" : "matches"} in ${currentResult.sessions.length} ${currentResult.sessions.length === 1 ? "session" : "sessions"}`);
  return (
    <div className="a-lista">
      <header className="h-herr">
        <input type="search" className="h-campo a-busca" autoFocus placeholder={T("Palabras de una reunión", "Words from a meeting")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={T("Palabras", "Words")} />
        <select className="h-sel" value={kind} onChange={(e) => setKind(e.target.value)} aria-label={T("Tipo", "Kind")}>
          <option value="">{T("Todos los tipos", "All kinds")}</option>
          {Object.entries(KIND_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <label className="a-dia">{T("Desde", "From")}<input className="h-campo" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="a-dia">{T("Hasta", "To")}<input className="h-campo" type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        <span className="h-crece" />
        <span className="h-sub num" role="status">{loading ? <span className="h-carga">{T("Buscando", "Searching")}</span> : many || ""}</span>
      </header>
      {sessionId && (
        <div className="h-aviso" aria-label={T("Ámbito de búsqueda", "Search scope")}>
          <span className="h-crece h-corta" title={sessionId}>{T("Solo en", "Only in")} {sessionTitle || sessionId}</span>
          <button type="button" className="h-btn h-btn-s" onClick={clearScope}>{T("Buscar en todas las sesiones", "Search in every session")}</button>
        </div>
      )}
      <div className="h-rueda">
        {currentError && <div className="h-aviso" role="alert"><span className="h-crece">{currentError}</span><button type="button" className="h-btn h-btn-s" onClick={() => setTick((n) => n + 1)}>{T("Reintentar", "Try again")}</button></div>}
        {currentResult && !currentResult.sessions.length && <div className="h-vacio"><b>{T("Nada con esas palabras", "Nothing with those words")}</b></div>}
        {(currentResult ? currentResult.sessions : []).map(({ session, hits }) => (
          <section key={session.id}>
            <div className="a-grupo" data-hoard-thing={`hoard://talos/recording/${session.id}`} data-hoard-type="audio" data-hoard-title={session.title}>
              <a href={`#/sesiones/${session.id}`} className="h-corta">{session.title}</a>
              <span className="h-sub num">{fmtDateTime(session.started_at)}</span>
              {session.kind !== "meeting" && <span className="h-ins">{KIND_LABEL[session.kind]}</span>}
            </div>
            {hits.map((h) => (
              <a key={h.segment_id} href={`#/sesiones/${session.id}?t=${h.start_s}`} className="a-hallado">
                <span className="num">{fmtClock(h.start_s)}</span>
                <span className="h-corta">{speakerName(h.speaker)}</span>
                <span dangerouslySetInnerHTML={{ __html: escapeButMark(h.snippet) }} />
              </a>
            ))}
          </section>
        ))}
      </div>
    </div>
  );
}

// The snippet comes from SQLite with <mark> markers around matches; everything else is escaped.
function escapeButMark(snippet) {
  const escaped = snippet.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return escaped.replace(/&lt;mark&gt;/g, "<mark>").replace(/&lt;\/mark&gt;/g, "</mark>");
}
