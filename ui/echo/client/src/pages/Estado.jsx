import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { setRefreshHandler } from "../copilot-context.js";
import { useApp } from "../App.jsx";
import { PageHeader } from "../components/ui.jsx";
import { bytes, when } from "../format.js";
import { T } from "../say.js";
import { captureState } from "../components/capture-state.js";

export default function Estado() {
  const { act, notify } = useApp();
  const [status, setStatus] = useState(null);
  const [before, setBefore] = useState("");

  const refresh = useCallback(async () => {
    setStatus(await api.status());
  }, []);
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [refresh]);
  useEffect(() => setRefreshHandler(refresh), [refresh]);

  async function togglePause() {
    const next = await act(() => (status.paused ? api.resume() : api.pause()));
    notify(captureState(next).message);
    refresh();
  }

  async function purge() {
    if (!before) return;
    if (!window.confirm(T(`¿Borrar para siempre todo lo no fijado anterior al ${new Date(before).toLocaleString()}?`, `Delete for good everything not pinned before ${new Date(before).toLocaleString()}?`))) return;
    const iso = new Date(before).toISOString();
    const result = await act(() => api.purgeBefore(iso));
    notify(T(`${result.deleted} copias borradas.`, `${result.deleted} copies deleted.`));
    setBefore("");
  }

  if (!status) return null;

  const row = (name, value) => <div className="e-dato"><span>{name}</span><span className="num">{value}</span></div>;
  return (
    <div className="e-estado">
      <PageHeader title={T("Estado", "Status")} />
      <label className="e-dato"><span>{T("Captura", "Capture")}</span><span><b>{captureState(status).label}</b> <input type="checkbox" role="switch" className="h-int" checked={!status.paused} onChange={togglePause} aria-label={T("Guardar lo que se copia", "Keep what is copied")} /></span></label>
      {row(T("Última copia", "Last copy"), when(status.last_capture_at))}
      {row(T("Copias", "Copies"), status.clips_count)}
      {row(T("Fijadas", "Pinned"), status.pinned_count)}
      {row(T("Ocultas", "Hidden"), status.sensitive_count)}
      {row(T("Imágenes", "Images"), bytes(status.images_bytes))}
      {row(T("Se guarda", "Kept for"), T(`${status.retention_days} días, ${status.max_clips} copias y ${status.max_image_mb} MB de imágenes como mucho; lo fijado, siempre`, `${status.retention_days} days, ${status.max_clips} copies and ${status.max_image_mb} MB of images at most; what is pinned, always`))}
      {row(T("Aplicaciones excluidas", "Excluded applications"), status.exclude_apps.length ? status.exclude_apps.join(", ") : T("Ninguna", "None"))}
      {row(T("Lectura", "Read with"), status.backend)}
      <div className="e-dato"><span>{T("Borrar lo anterior a", "Delete everything before")}</span>
        <span><input type="datetime-local" className="h-campo" value={before} onChange={(e) => setBefore(e.target.value)} aria-label={T("Fecha", "Date")} /> <button type="button" className="h-btn h-btn-x" onClick={purge} disabled={!before}>{T("Borrar", "Delete")}</button></span></div>
    </div>
  );
}
