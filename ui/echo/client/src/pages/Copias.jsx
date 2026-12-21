import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { changedFields, clipPatch, rebaseForm, setRefreshHandler, setViewState } from "../copilot-context.js";
import { useApp } from "../App.jsx";
import { KIND_LABEL, clockOf, dayKey, when } from "../format.js";
import ClipBundle from "../components/ClipBundle.jsx";
import ClipImage from "../components/ClipImage.jsx";
import ClipReader from "../components/ClipReader.jsx";
import { T, useActions, useArrows } from "../say.js";

const KINDS = ["", "text", "url", "email", "path", "code", "number", "image"];
const phone = () => window.matchMedia("(max-width:760px)").matches;
const LOCK = "M4.5 7.5h7v6h-7zM5.8 7.5V5.2a2.2 2.2 0 0 1 4.4 0v2.3";
const PIN = "M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.6l-3.8 2 .7-4.3-3.1-3 4.3-.6z";

/** The label of a copy. What the assistant changes meanwhile is kept unless the person has typed over it. */
function Label({ clip, onSave }) {
  const [label, setLabel] = useState(clip.label || "");
  const base = useRef({ label: clip.label || "" });
  const typed = useRef(label);
  typed.current = label;
  useEffect(() => {
    const next = { label: clip.label || "" };
    const merged = rebaseForm(base.current, next, { label: typed.current });
    base.current = next;
    if (merged.label !== typed.current) setLabel(merged.label);
  }, [clip.label]);
  useEffect(() => {
    const provide = (e) => e.detail?.provide?.({ kind: "clip-label", object_id: String(clip.id), dirty: typed.current !== base.current.label, fields: { label: typed.current } });
    window.addEventListener("echo:context-request", provide);
    return () => window.removeEventListener("echo:context-request", provide);
  }, [clip.id]);
  // Saving sends only what changed from the loaded label, so an assistant edit made meanwhile is not overwritten.
  const save = () => { const patch = clipPatch(changedFields(base.current, { label: typed.current })); if ("label" in patch) onSave(patch.label); };
  return <input className="h-campo" value={label} placeholder={T("Sin etiqueta", "No label")} aria-label={T("Etiqueta", "Label")} onChange={(e) => setLabel(e.target.value)} onBlur={save} onKeyDown={(e) => { if (e.key === "Enter") e.target.blur(); }} />;
}

export default function Copias({ param, query, pinned = false }) {
  const { act, notify, refreshStatus } = useApp();
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [app, setApp] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const filterKey = JSON.stringify([pinned, kind, q.trim(), app]);
  const currentFilter = useRef(filterKey);
  currentFilter.current = filterKey;
  const request = useRef(0);
  const inFlight = useRef(null);
  const [picked, setPicked] = useState(param ? Number(param) : null);
  const [extra, setExtra] = useState(null); // a copy opened by its address that is not in the list on view
  const [selected, setSelected] = useState([]);
  const [tab, setTab] = useState(query?.get("reunidas") ? "bundle" : "copy");
  const [revision, setRevision] = useState(0);
  const [reading, setReading] = useState(false);
  const found = result?.key === filterKey ? result.clips : [];
  const loadError = result?.key === filterKey ? result.error : null;
  const clips = useMemo(() => {
    const rows = extra && !found.some((c) => c.id === extra.id) ? [extra, ...found] : found;
    return pinned ? [...rows].sort((a, b) => (a.label || "\uffff").localeCompare(b.label || "\uffff", "es")) : rows;
  }, [found, extra, pinned]);
  const current = clips.find((c) => c.id === picked) || clips.find((c) => !c.sensitive) || null;

  const refresh = useCallback(async (poll = false) => {
    if (poll && inFlight.current?.key === filterKey) return;
    const ticket = ++request.current;
    inFlight.current = { key: filterKey, ticket };
    setLoading(true);
    try {
      const params = { kind: kind || undefined, app: app || undefined };
      const response = q.trim() ? await api.search({ ...params, q, limit: 100 }) : await api.clips({ ...params, ...(pinned ? { pinned: 1, limit: 500 } : { limit: 200 }) });
      if (ticket === request.current && currentFilter.current === filterKey) setResult({ key: filterKey, clips: (q.trim() ? response.hits : response.clips).filter((c) => !pinned || c.pinned), error: null });
    } catch (error) {
      if (ticket === request.current && currentFilter.current === filterKey) setResult({ key: filterKey, clips: [], error: error.message });
    } finally {
      if (inFlight.current?.ticket === ticket) inFlight.current = null;
      if (ticket === request.current && currentFilter.current === filterKey) setLoading(false);
    }
  }, [kind, q, app, pinned, filterKey]);
  useEffect(() => {
    refresh();
    const timer = setInterval(() => refresh(true), 4000);
    return () => { clearInterval(timer); request.current += 1; };
  }, [refresh]);
  useEffect(() => setRefreshHandler(async () => { setRevision((value) => value + 1); await refresh(); await refreshStatus(); }), [refresh, refreshStatus]);
  useEffect(() => setViewState({
    page: pinned ? "pinned" : "history",
    filters: { ...(kind ? { kind } : {}), ...(q.trim() ? { q: q.trim() } : {}), ...(app ? { app } : {}) },
    ids: clips.filter((c) => !c.sensitive).map((c) => c.id),
  }), [pinned, kind, q, app, clips]);
  useEffect(() => {
    if (!param) return;
    setPicked(Number(param));
    api.clip(param).then((clip) => { setExtra(clip); if (phone()) setReading(true); }).catch((e) => notify(e.message));
  }, [param]); // eslint-disable-line react-hooks/exhaustive-deps

  const select = (id) => { setSelected((ids) => (ids.includes(id) ? ids.filter((value) => value !== id) : [...ids, id])); setTab("bundle"); };
  const run = async (work, message) => { try { await act(work, message); } catch { /* act already said it */ } refresh(); };
  const copy = (clip) => run(() => api.copyClip(clip.id), T("Copiado.", "Copied."));
  const pin = (clip) => { setExtra((e) => (e && e.id === clip.id ? { ...e, pinned: !clip.pinned } : e)); return run(() => api.updateClip(clip.id, { pinned: !clip.pinned })); };
  const remove = async (clip) => {
    await run(() => api.removeClip(clip.id));
    setSelected((ids) => ids.filter((value) => value !== clip.id));
    setExtra(null);
    notify(T("Copia eliminada.", "Copy deleted."), [{ title: T("Deshacer", "Undo"), run: () => run(() => api.restoreClip(clip.id)) }]);
  };
  const pick = (clip) => { if (clip.sensitive) return; setPicked(clip.id); setTab("copy"); if (phone()) setReading(true); };
  const visible = clips.filter((c) => !c.sensitive);
  const arrows = useArrows(visible, current, (c) => { setPicked(c.id); setTab("copy"); }, copy);
  useActions([
    { id: "copy", title: T("Copiar otra vez", "Copy again"), keywords: "copiar portapapeles", when: !!current, run: () => copy(current) },
    { id: "pin", title: current?.pinned ? T("Quitar de fijados", "Unpin") : T("Fijar", "Pin"), keywords: "fijar pin", when: !!current, run: () => pin(current) },
    { id: "gather", title: T("Reunir copias", "Gather copies"), keywords: "reunir comparar unir", run: () => setTab("bundle") },
  ]);
  const apps = [...new Set(found.map((c) => c.source_app).filter(Boolean))].sort();
  const filtered = app || kind || q.trim();
  let day = "";

  return (
    <div className="e-copias" data-lee={reading || undefined}>
      <header className="h-herr">
        <input type="search" className="h-campo e-busca" placeholder={T("Buscar en lo copiado", "Search what was copied")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={T("Buscar", "Search")} />
        <div className="h-seg" role="group" aria-label={T("Tipo", "Kind")}>{KINDS.map((k) => <button key={k || "all"} type="button" aria-pressed={kind === k} onClick={() => setKind(k)}>{k ? KIND_LABEL[k] : T("Todo", "All")}</button>)}</div>
        <input className="h-campo e-app" list="e-apps" value={app} maxLength={200} placeholder={T("Aplicación", "Application")} aria-label={T("Aplicación de origen, nombre exacto", "Application it came from, exact name")} onChange={(e) => setApp(e.target.value)} />
        <datalist id="e-apps">{apps.map((name) => <option key={name} value={name} />)}</datalist>
        <span className="h-crece" />
        <span className="h-sub num" role="status" aria-live="polite">{loading && !result ? <span className="h-carga">{T("Cargando", "Loading")}</span> : T(`${clips.length} ${clips.length === 1 ? "copia" : "copias"}`, `${clips.length} ${clips.length === 1 ? "copy" : "copies"}`)}</span>
      </header>
      <div className="e-dos">
        <div className="h-rueda" tabIndex={0} onKeyDown={arrows} aria-label={T("Copias", "Copies")}>
          {loadError ? (
            <div className="h-vacio" role="alert"><b>{T("No se pudo cargar", "It could not be loaded")}</b><span>{loadError}</span><button type="button" className="h-btn" disabled={loading} onClick={() => refresh()}>{T("Reintentar", "Try again")}</button></div>
          ) : !clips.length ? (
            !loading && <div className="h-vacio"><b>{filtered ? T("Nada con estos filtros", "Nothing with these filters") : pinned ? T("Nada fijado", "Nothing pinned") : T("Nada copiado todavía", "Nothing copied yet")}</b>
              {filtered && <button type="button" className="h-btn" onClick={() => { setKind(""); setQ(""); setApp(""); }}>{T("Quitar los filtros", "Clear the filters")}</button>}</div>
          ) : (
            <table className="h-tabla">
              <colgroup><col className="e-k1" /><col /><col className="e-k3" /><col className="e-k4" /><col className="e-k5" /></colgroup>
              <tbody>
                {clips.map((clip) => {
                  const own = dayKey(clip.last_seen_at);
                  const head = !pinned && !q.trim() && own !== day;
                  day = own;
                  return (
                    <React.Fragment key={clip.id}>
                      {head && <tr className="e-dia"><th colSpan={5}>{own}</th></tr>}
                      {clip.sensitive ? (
                        <tr className="e-oculta"><td /><td><svg className="h-ic" viewBox="0 0 16 16"><path d={LOCK} /></svg> {T("Contenido oculto", "Hidden content")}</td><td className="e-c3" /><td className="num">{clockOf(clip.last_seen_at)}</td>
                          <td><button type="button" className="h-btn h-btn-0 h-btn-s h-btn-x" onClick={() => remove(clip)}>{T("Eliminar", "Delete")}</button></td></tr>
                      ) : (
                        <tr aria-selected={clip === current} data-elegida={clip === current ? "" : undefined} onClick={() => pick(clip)} onDoubleClick={() => copy(clip)} title={T(`${clip.source_app || "Origen desconocido"}, ${when(clip.last_seen_at)}, copiado ${clip.times} ${clip.times === 1 ? "vez" : "veces"}`, `${clip.source_app || "Unknown origin"}, ${when(clip.last_seen_at)}, copied ${clip.times} ${clip.times === 1 ? "time" : "times"}`)}
                          data-hoard-thing={`hoard://talos/clip/${clip.id}`} data-hoard-type={clip.kind === "image" ? "image" : "text"} data-hoard-title={clip.label || clip.preview}>
                          <td><input type="checkbox" className="h-cas" checked={selected.includes(clip.id)} disabled={!selected.includes(clip.id) && selected.length >= 20} onClick={(e) => e.stopPropagation()} onChange={() => select(clip.id)} aria-label={T(`Reunir la copia ${clip.id}`, `Gather copy ${clip.id}`)} /></td>
                          <td><span>{clip.kind === "image" && <img src={api.imageUrl(clip.id)} alt="" />}{clip.label && <span className="h-ins">{clip.label}</span>}<b className={clip.kind === "code" ? "e-codigo" : ""}>{clip.preview || (clip.kind === "image" ? T("Imagen", "Image") : T("Vacío", "Empty"))}</b></span></td>
                          <td className="e-c3">{clip.source_app}</td>
                          <td className="num">{pinned || q.trim() ? when(clip.last_seen_at) : clockOf(clip.last_seen_at)}</td>
                          <td><button type="button" className="h-btn h-btn-0 h-btn-i h-btn-s" aria-pressed={!!clip.pinned} aria-label={clip.pinned ? T("Quitar de fijados", "Unpin") : T("Fijar", "Pin")} onClick={(e) => { e.stopPropagation(); pin(clip); }}><svg className="h-ic" viewBox="0 0 16 16"><path d={PIN} fill={clip.pinned ? "currentColor" : "none"} /></svg></button>
                            <button type="button" className="h-btn h-btn-0 h-btn-s e-copia" onClick={(e) => { e.stopPropagation(); copy(clip); }}>{T("Copiar", "Copy")}</button></td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
        <aside className="e-lado">
          <nav className="h-tabs" role="tablist">
            <button type="button" role="tab" aria-selected={tab === "copy"} onClick={() => setTab("copy")}>{T("Copia", "Copy")}</button>
            <button type="button" role="tab" aria-selected={tab === "bundle"} onClick={() => setTab("bundle")}>{T("Reunir", "Gather")}{selected.length ? ` ${selected.length}` : ""}</button>
            <span className="h-crece" />
            <button type="button" className="e-cierra" onClick={() => setReading(false)}>{T("Cerrar", "Close")}</button>
          </nav>
          <div className="h-rueda" hidden={tab !== "copy"}>
            {current ? (
              <div className="e-ficha">
                <div className="e-acciones">
                  <button type="button" className="h-btn h-btn-1" onClick={() => copy(current)}>{T("Copiar", "Copy")}</button>
                  <button type="button" className="h-btn" aria-pressed={!!current.pinned} onClick={() => pin(current)}>{current.pinned ? T("Fijada", "Pinned") : T("Fijar", "Pin")}</button>
                  <span className="h-crece" />
                  <button type="button" className="h-btn h-btn-0 h-btn-x" onClick={() => remove(current)}>{T("Eliminar", "Delete")}</button>
                </div>
                {current.kind === "image" ? <ClipImage key={`i${current.id}`} id={current.id} refreshRevision={revision} /> : <ClipReader key={`t${current.id}`} id={current.id} refreshRevision={revision} />}
                <label className="h-dato"><span>{T("Etiqueta", "Label")}</span><Label key={current.id} clip={current} onSave={(label) => run(() => api.updateClip(current.id, { label }))} /></label>
                {[[T("Tipo", "Kind"), KIND_LABEL[current.kind]], [T("Aplicación", "Application"), current.source_app], [T("Ventana", "Window"), current.source_title], [T("Copiado", "Copied"), when(current.last_seen_at)], [T("Veces", "Times"), current.times]]
                  .filter(([, value]) => value).map(([name, value]) => <div key={name} className="e-dato"><span>{name}</span><span>{value}</span></div>)}
              </div>
            ) : <div className="h-vacio">{T("Elige una copia", "Choose a copy")}</div>}
          </div>
          <div className="h-rueda" hidden={tab !== "bundle"}><ClipBundle ids={selected} onChange={setSelected} refreshRevision={revision} openId={query?.get("reunidas")} /></div>
        </aside>
      </div>
    </div>
  );
}
