import React, { useEffect } from "react";
import { fmtDuration, STATE_LABEL } from "../format.js";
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

export function Banner({ status, onPause, onResume, onPrivate }) {
  if (!status) return null;
  const { state } = status;
  const idle = state === "watching" && status.idle_s >= 60 ? T(`sin cambios desde hace ${fmtDuration(status.idle_s)}`, `no changes for ${fmtDuration(status.idle_s)}`) : "";
  const detail = state === "watching"
    ? [T(`cada ${status.interval_s} s`, `every ${status.interval_s} s`), status.ocr_backend !== "none" && status.ocr_backend, status.queue_depth && T(`${status.queue_depth} por leer`, `${status.queue_depth} to read`), idle].filter(Boolean).join(", ")
    : state === "paused" ? T("no se guarda nada hasta que reanudes", "nothing is kept until you resume") : "";
  return (
    <div className={`banner banner-${state}`} role="status" aria-live="polite">
      <span className="dot" aria-hidden="true" />
      <span>{STATE_LABEL[state]}</span>
      <span className="h-sub h-crece h-corta" title={detail}>{detail}</span>
      {state === "watching" && <button type="button" className="h-btn h-btn-0 h-btn-s" onClick={() => onPrivate(true)}>{T("Modo privado", "Private mode")}</button>}
      {state === "watching" && <button type="button" className="h-btn h-btn-s" onClick={onPause}>{T("Pausar", "Pause")}</button>}
      {state === "paused" && <button type="button" className="h-btn h-btn-1 h-btn-s" onClick={onResume}>{T("Reanudar", "Resume")}</button>}
      {state === "private" && <button type="button" className="h-btn h-btn-s" onClick={() => onPrivate(false)}>{T("Salir del modo privado", "Leave private mode")}</button>}
      {state === "disabled" && <a className="h-btn h-btn-s" href="#/ajustes">{T("Activar", "Turn on")}</a>}
    </div>
  );
}

export function Switch({ checked, onChange, label, big = false }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      className={`switch ${big ? "switch-big" : ""}`}
      onClick={() => onChange(!checked)}
    />
  );
}

export function Empty({ title, children }) {
  return (
    <div className="t-vacio">
      <b>{title}</b>
      <p className="help mt-1">{children}</p>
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
