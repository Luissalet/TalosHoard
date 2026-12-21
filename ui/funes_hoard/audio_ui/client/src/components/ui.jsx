import React, { useEffect } from "react";
import { fmtClock, STATUS_LABEL } from "../format.js";
import { T } from "../say.js";

export function Toast({ message, onClose }) {
  useEffect(() => {
    if (!message) return undefined;
    const timer = setTimeout(onClose, 4000);
    return () => clearTimeout(timer);
  }, [message, onClose]);
  if (!message) return null;
  return (
    <div className="toast" role="status">
      {message} <button type="button" className="ml-3 underline" onClick={onClose}>{T("Cerrar", "Close")}</button>
    </div>
  );
}

export function Banner({ status, onStop }) {
  if (!status) return null;
  const rec = status.recording;
  if (rec) {
    return (
      <div className="banner banner-recording" role="status" aria-live="polite">
        <span className="dot" aria-hidden="true" />
        <span className="num">{fmtClock(rec.elapsed_s)}</span>
        <span className="h-crece h-corta">{rec.title}</span>
        <a href={`#/sesiones/${rec.session_id}`} className="h-btn h-btn-0 h-btn-s">{T("Ver", "See")}</a>
        <button type="button" className="h-btn h-btn-s" onClick={onStop}>{T("Parar", "Stop")}</button>
      </div>
    );
  }
  if (status.queue_depth > 0) return <div className="banner" role="status" aria-live="polite"><span className="h-carga">{T("Transcribiendo", "Transcribing")} {status.worker_busy || ""}</span>{status.queue_depth > 1 && <span className="h-sub">{T(`${status.queue_depth} en cola`, `${status.queue_depth} queued`)}</span>}</div>;
  return null;
}

export function Switch({ checked, onChange, label }) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} className="switch" onClick={() => onChange(!checked)} />;
}

export function Empty({ title, children, action }) {
  return (
    <div className="t-vacio">
      <b>{title}</b>
      <p className="help mt-1">{children}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function PageHeader({ title, children }) {
  return (
    <header className="t-cab">
      <h1>{title}</h1>
      {children}
    </header>
  );
}

export function StatusChip({ status }) {
  const cls = { recording: "h-ins-x", processing: "h-ins-on", failed: "h-ins-x" }[status] || "";
  return <span className={`h-ins ${cls}`}>{STATUS_LABEL[status] || status}</span>;
}

export function Confirm({ open, title, children, confirmLabel = "Borrar", onConfirm, onCancel }) {
  const ref = React.useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onCancel} aria-labelledby="confirm-title">
      <h2 id="confirm-title" className="text-[18px] font-semibold">{title}</h2>
      <p className="help mt-2">{children}</p>
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" className="btn" onClick={onCancel}>{T("Cancelar", "Cancel")}</button>
        <button type="button" className="btn btn-danger" onClick={onConfirm}>{confirmLabel}</button>
      </div>
    </dialog>
  );
}
