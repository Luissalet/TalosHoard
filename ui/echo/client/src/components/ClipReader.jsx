import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { LOCALE, T } from "../say.js";

const PAGE_SIZE = 4000;

export default function ClipReader({ id, refreshRevision }) {
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [loaded, setLoaded] = useState(null);
  const page = loaded?.offset === offset && loaded?.retry === retry && loaded?.revision === refreshRevision ? loaded.result : null;
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(true);

  useEffect(() => {
    let current = true;
    setLoaded(null);
    setError("");
    setBusy(true);
    api.readClip(id, offset).then((result) => {
      if (current) setLoaded({ result, offset, retry, revision: refreshRevision });
    }).catch((reason) => {
      if (current) setError(reason.message);
    }).finally(() => { if (current) setBusy(false); });
    return () => { current = false; };
  }, [id, offset, retry, refreshRevision]);

  useEffect(() => {
    const provide = (event) => event.detail?.provide?.({
      kind: "clip-reader", object_id: String(id), dirty: false,
      fields: { offset, max_chars: PAGE_SIZE, state: busy ? "loading" : error ? "error" : "ready" },
    });
    window.addEventListener("echo:context-request", provide);
    return () => window.removeEventListener("echo:context-request", provide);
  }, [id, offset, busy, error]);

  // Native offsets count Python characters, including an emoji as one character.
  const end = page ? offset + Math.min(PAGE_SIZE, Math.max(0, page.chars - offset)) : offset;
  const many = (n) => n.toLocaleString(LOCALE);
  return (
    <section className="e-lee" aria-label={T(`Texto de la copia ${id}`, `Text of copy ${id}`)}>
      {busy && <p role="status"><span className="h-carga">{T("Leyendo", "Reading")}</span></p>}
      {error && <div role="alert"><p className="h-error">{error}</p><button type="button" className="h-btn h-btn-s" onClick={() => setRetry((value) => value + 1)}>{T("Reintentar", "Try again")}</button></div>}
      {page && <pre className={page.kind === "code" ? "e-codigo" : ""}>{page.text || T("Sin texto", "No text")}</pre>}
      {page && (offset > 0 || page.truncated) && (
        <div className="e-paginas">
          <button type="button" className="h-btn h-btn-0 h-btn-s" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>{T("Anterior", "Previous")}</button>
          <span role="status" className="h-sub num">{T(`${many(offset + 1)} a ${many(end)} de ${many(page.chars)}`, `${many(offset + 1)} to ${many(end)} of ${many(page.chars)}`)}</span>
          <button type="button" className="h-btn h-btn-0 h-btn-s" disabled={!page.truncated} onClick={() => setOffset(end)}>{T("Siguiente", "Next")}</button>
        </div>
      )}
    </section>
  );
}
