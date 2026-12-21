import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { KIND_LABEL } from "../format.js";
import { LOCALE, T } from "../say.js";
import ClipComparison from "./ClipComparison.jsx";

export default function ClipBundle({ ids, onChange, refreshRevision, openId = null }) {
  const { notify } = useApp();
  const [bundle, setBundle] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [origins, setOrigins] = useState(true);
  const [separator, setSeparator] = useState("\n\n");
  const [saved, setSaved] = useState([]);
  const [pick, setPick] = useState("");
  const [activeId, setActiveId] = useState(null);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const active = saved.find((row) => row.id === activeId);
  const dirty = active && (name !== active.name || separator !== active.separator || origins !== active.include_origins || JSON.stringify(ids) !== JSON.stringify(active.ids));
  const current = useRef(ids);
  current.current = ids;
  useEffect(() => {
    if (!ids.length) return;
    const provide = (event) => event.detail?.provide?.({ kind: "clip-bundle", object_id: activeId ? String(activeId) : "selection", dirty: true, fields: { name, ids, include_origins: origins, separator } });
    window.addEventListener("echo:context-request", provide);
    return () => window.removeEventListener("echo:context-request", provide);
  }, [ids, origins, separator, name, activeId]);
  async function refreshSelections() {
    setError("");
    try { const { selections } = await api.selections(); setSaved(selections); return selections; }
    catch (failure) { setError(failure.message); }
  }
  // The address of a selection (#/historial?reunidas=<id>) opens it.
  useEffect(() => { refreshSelections().then((rows) => { if (openId && rows) { setPick(String(openId)); openSelection(openId, rows); } }); }, [openId]); // eslint-disable-line react-hooks/exhaustive-deps
  // The texts are read as soon as the set changes, and again when the list does.
  useEffect(() => { if (ids.length) load(); else setBundle(null); }, [JSON.stringify([...ids].sort()), refreshRevision]); // eslint-disable-line react-hooks/exhaustive-deps
  function openSelection(id, rows = saved) {
    const row = rows.find((value) => String(value.id) === String(id));
    if (!row) { setActiveId(null); return; }
    setActiveId(row.id); setName(row.name); onChange([...row.ids]);
    setOrigins(row.include_origins); setSeparator(row.separator); setBundle(null); setError("");
  }
  async function saveSelection(asNew = false) {
    setSaving(true); setError("");
    try {
      const { selection } = await api.saveSelection({ ...(activeId && !asNew ? { id: activeId } : {}), name, ids, separator, include_origins: origins });
      setSaved((rows) => [selection, ...rows.filter((row) => row.id !== selection.id)]);
      setActiveId(selection.id); setPick(String(selection.id)); setName(selection.name);
      notify(T("Selección guardada.", "Selection saved."));
    } catch (failure) { setError(failure.message); }
    finally { setSaving(false); }
  }
  async function deleteSelection() {
    if (!activeId) return;
    setSaving(true); setError("");
    try {
      await api.deleteSelection(activeId);
      setSaved((rows) => rows.filter((row) => row.id !== activeId));
      setActiveId(null); setPick("");
      notify(T("Selección borrada; las copias siguen ahí.", "Selection deleted; the copies are still there."));
    } catch (failure) { setError(failure.message); }
    finally { setSaving(false); }
  }
  const byId = new Map((bundle || []).map((clip) => [clip.id, clip]));
  const ready = ids.length > 0 && ids.every((id) => byId.has(id));
  const clips = ready ? ids.map((id) => byId.get(id)) : [];
  const stamp = (clip) => new Date(clip.last_seen_at * 1000).toLocaleString(LOCALE);
  const text = clips.map((clip, index) => {
    const content = clip.text || (clip.kind === "image" ? T("[Imagen sin texto]", "[Image without text]") : T("[Copia sin texto]", "[Copy without text]"));
    const note = clip.truncated ? `\n[Texto parcial: ${Array.from(clip.text).length} de ${clip.chars} caracteres]` : "";
    const source = [clip.source_app, clip.source_title, stamp(clip)].filter(Boolean).join(", ");
    return (origins ? `${index + 1}. ${clip.label || KIND_LABEL[clip.kind] || clip.kind} · #${clip.id}\n${source}\n\n` : "") + content + note;
  }).join(separator);

  async function load() {
    const requested = [...ids];
    setBusy(true);
    setError("");
    try {
      const response = await api.bundle(requested);
      if (requested.length === current.current.length && requested.every((id) => current.current.includes(id))) setBundle(response.clips);
    } catch (failure) {
      setBundle(null);
      setError(T(`No se pudo leer; si una copia ya no está, quítala. ${failure.message}`, `It could not be read; if a copy is gone, remove it. ${failure.message}`));
    } finally { setBusy(false); }
  }
  function move(index, offset) {
    const next = [...ids];
    [next[index], next[index + offset]] = [next[index + offset], next[index]];
    onChange(next);
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      notify(T("Copiado.", "Copied."));
    } catch { notify(T("No se pudo copiar; elige el texto a mano.", "It could not be copied; select the text by hand.")); }
  }
  function download() {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "portapapeles.txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <section className="e-reune" aria-label={T("Reunir copias", "Gather copies")}>
      <fieldset disabled={saving}>
        <div className="e-fila">
          <select className="h-sel" value={pick} aria-label={T("Selecciones guardadas", "Saved selections")} onFocus={refreshSelections} onChange={(event) => { setPick(event.target.value); openSelection(event.target.value); }}>
            <option value="">{saved.length ? T("Abrir una selección", "Open a selection") : T("Sin selecciones guardadas", "No saved selections")}</option>
            {saved.map((row) => <option key={row.id} value={row.id}>{row.name} ({row.ids.length})</option>)}
          </select>
          {!!ids.length && <button type="button" className="h-btn h-btn-0" onClick={() => { onChange([]); setBundle(null); setError(""); setActiveId(null); setPick(""); setName(""); }}>{T("Vaciar", "Empty")}</button>}
        </div>
        {!ids.length ? <p className="h-sub">{T("Marca copias en la lista", "Tick copies in the list")}</p> : (
          <>
            <ol className="e-orden" aria-label={T("Orden", "Order")}>
              {ids.map((id, index) => {
                const clip = byId.get(id);
                return (
                  <li key={id}>
                    <span className="num">{index + 1}</span>
                    <span className="h-crece h-corta" title={clip?.text}>{clip ? clip.label || clip.text || KIND_LABEL[clip.kind] : `#${id}`}{clip?.truncated ? ` (${T("texto parcial", "partial text")})` : ""}</span>
                    <button type="button" className="h-btn h-btn-0 h-btn-i h-btn-s" disabled={index === 0} onClick={() => move(index, -1)} aria-label={T(`Subir la copia ${id}`, `Move copy ${id} up`)}><svg className="h-ic" viewBox="0 0 16 16"><path d="M8 12V4M4.5 7.5L8 4l3.5 3.5" /></svg></button>
                    <button type="button" className="h-btn h-btn-0 h-btn-i h-btn-s" disabled={index === ids.length - 1} onClick={() => move(index, 1)} aria-label={T(`Bajar la copia ${id}`, `Move copy ${id} down`)}><svg className="h-ic" viewBox="0 0 16 16"><path d="M8 4v8M4.5 8.5L8 12l3.5-3.5" /></svg></button>
                    <button type="button" className="h-btn h-btn-0 h-btn-i h-btn-s" onClick={() => onChange(ids.filter((value) => value !== id))} aria-label={T(`Quitar la copia ${id}`, `Remove copy ${id}`)}><svg className="h-ic" viewBox="0 0 16 16"><path d="M4 4l8 8M12 4l-8 8" /></svg></button>
                  </li>
                );
              })}
            </ol>
            {ids.length === 20 && <p className="h-sub">{T("Caben 20 copias", "20 copies at most")}</p>}
            {busy && !ready && <p><span className="h-carga">{T("Leyendo", "Reading")}</span></p>}
            {ready && <textarea className="h-campo" readOnly value={text} rows={9} aria-label={T("Texto reunido", "Gathered text")} />}
            <div className="e-fila">
              <button type="button" className="h-btn h-btn-1" disabled={!ready} onClick={copy}>{T("Copiar todo", "Copy all")}</button>
              <button type="button" className="h-btn" disabled={!ready} onClick={download}>TXT</button>
              <span className="h-crece" /><span className="h-sub num">{ready ? T(`${Array.from(text).length.toLocaleString(LOCALE)} letras`, `${Array.from(text).length.toLocaleString(LOCALE)} characters`) : ""}</span>
            </div>
            <label className="h-dato"><span>{T("Separar con", "Separate with")}</span><select className="h-sel" value={separator} onChange={(event) => setSeparator(event.target.value)}><option value={"\n\n"}>{T("Línea en blanco", "Blank line")}</option><option value={"\n"}>{T("Salto de línea", "New line")}</option><option value={", "}>{T("Coma", "Comma")}</option></select></label>
            <label className="h-dato"><span>{T("Origen y fecha", "Origin and date")}</span><input type="checkbox" className="h-int" role="switch" checked={origins} onChange={(event) => setOrigins(event.target.checked)} /></label>
            <label className="h-dato"><span>{T("Nombre", "Name")}</span><input className="h-campo" maxLength={200} value={name} onChange={(event) => setName(event.target.value)} placeholder={T("Para guardarla", "To save it")} /></label>
            <div className="e-fila">
              <button type="button" className="h-btn" disabled={!name.trim() || (activeId && !dirty)} onClick={() => saveSelection()}>{activeId && !dirty ? T("Guardada", "Saved") : T("Guardar", "Save")}</button>
              {activeId && <button type="button" className="h-btn h-btn-0" disabled={!name.trim()} onClick={() => saveSelection(true)}>{T("Guardar como otra", "Save as another")}</button>}
              <span className="h-crece" />
              {activeId && <button type="button" className="h-btn h-btn-0 h-btn-x" onClick={deleteSelection}>{T("Borrarla", "Delete it")}</button>}
            </div>
          </>
        )}
        {error && <p role="alert" className="h-error">{error} <button type="button" className="h-btn h-btn-s" onClick={load}>{T("Reintentar", "Try again")}</button></p>}
        <ClipComparison ids={ids} onChange={onChange} refreshRevision={refreshRevision} />
      </fieldset>
    </section>
  );
}
