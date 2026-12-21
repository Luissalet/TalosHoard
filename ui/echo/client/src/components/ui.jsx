import React, { useEffect } from "react";

export function Toast({ message, onClose }) {
  useEffect(() => {
    if (!message) return undefined;
    const timer = setTimeout(onClose, 4000);
    return () => clearTimeout(timer);
  }, [message, onClose]);
  if (!message) return null;
  return (
    <div className="toast" role="status">
      {message} <button type="button" className="ml-3 underline" onClick={onClose}>Cerrar</button>
    </div>
  );
}

export function Switch({ checked, onChange, label }) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} className="switch" onClick={() => onChange(!checked)} />;
}

export function Empty({ title, children, action }) {
  return (
    <div className="t-vacio">
      <b>{title}</b>
      {children && <p className="help mt-1">{children}</p>}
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

export function Chip({ className, children }) {
  return <span className={`chip ${className || ""}`}>{children}</span>;
}

export function StatTile({ label, value, hint }) {
  return (
    <div className="stat-tile">
      <div className="help">{label}</div>
      <div className="stat-number num">{value}</div>
      {hint && <div className="help mt-1">{hint}</div>}
    </div>
  );
}
