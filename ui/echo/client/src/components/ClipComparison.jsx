import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { LOCALE, T } from "../say.js";

const labels = { equal: T("Igual", "Same"), delete: T("Quitada", "Removed"), insert: T("Añadida", "Added") };
const signs = { equal: " ", delete: "−", insert: "+" };
const ending = (value) => value === "none" ? T("sin salto final", "no final newline") : value;
const stamp = (clip) => new Date(clip.last_seen_at * 1000).toLocaleString(LOCALE);

export default function ClipComparison({ ids, onChange, refreshRevision }) {
  const { notify } = useApp();
  const [snapshot, setSnapshot] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [onlyChanges, setOnlyChanges] = useState(false);
  const signature = `${ids.join(",")}|${refreshRevision}`;
  const current = useRef(signature);
  current.current = signature;
  const generation = useRef(0);
  const result = snapshot?.signature === signature ? snapshot.result : null;
  useEffect(() => {
    generation.current++; setSnapshot(null); setError(""); setBusy(false);
    return () => { generation.current++; };
  }, [signature]);
  useEffect(() => {
    if (ids.length !== 2) return;
    const provide = (event) => event.detail?.provide?.({ kind: "clip-comparison", object_id: "selection", fields: {
      left_id: ids[0], right_id: ids[1], busy, error, result: result ? { left: result.left, right: result.right,
        text_scope: result.text_scope, identical_read_text: result.identical_read_text, summary: result.summary, total_rows: result.total_rows } : null,
    } });
    window.addEventListener("echo:context-request", provide);
    return () => window.removeEventListener("echo:context-request", provide);
  }, [ids, busy, error, result]);

  async function compare() {
    const requested = signature, request = ++generation.current;
    setBusy(true); setError(""); setSnapshot(null);
    try {
      const next = await api.compare([...ids]);
      if (current.current === requested && generation.current === request) setSnapshot({ signature: requested, result: next });
    } catch (failure) {
      if (current.current === requested && generation.current === request) setError(failure.message);
    } finally { if (current.current === requested && generation.current === request) setBusy(false); }
  }
  async function copy() {
    const requested = signature;
    const source = (name, clip) => `${name} #${clip.id} · ${clip.source_app || "Origen desconocido"} · ${clip.source_title || ""} · ${stamp(clip)} · ${clip.chars_read}/${clip.chars} caracteres${clip.truncated ? " · texto parcial" : ""}`;
    const text = ["Comparación literal A → B", source("A", result.left), source("B", result.right),
      result.text_scope === "extracts" ? "Sólo extractos leídos; no establece igualdad de los clips completos." : "Textos guardados completos, no imágenes.",
      `${result.summary.added} líneas añadidas; ${result.summary.removed} eliminadas; ${result.summary.equal} iguales.`,
      ...(result.truncated ? ["Respuesta recortada: sólo se copian las filas recibidas."] : []),
      "Texto entre comillas JSON para conservar espacios y tabulaciones; terminador indicado por separado. No es un parche aplicable.",
      ...result.rows.map(row => `${signs[row.tag]} A${row.a ?? "—"}/B${row.b ?? "—"} ${labels[row.tag]} ${JSON.stringify(row.text)} [${ending(row.ending)}]`)].join("\n");
    try { await navigator.clipboard.writeText(text); if (current.current === requested) notify(T("Copiado.", "Copied.")); }
    catch { if (current.current === requested) notify(T("No se pudo copiar.", "It could not be copied.")); }
  }

  const emptyText = result && (!result.left.has_text || !result.right.has_text);
  const rows = result?.rows.filter(row => !onlyChanges || row.tag !== "equal") || [];
  if (ids.length !== 2) return null;
  const count = (n, one, many, enOne, enMany) => T(`${n} ${n === 1 ? one : many}`, `${n} ${n === 1 ? enOne : enMany}`);
  return (
    <section className="e-compara" aria-label={T("Comparar dos copias", "Compare two copies")}>
      <div className="e-fila">
        <button type="button" className="h-btn" disabled={busy} onClick={compare}>{busy ? <span className="h-carga">{T("Comparando", "Comparing")}</span> : T("Comparar 1 con 2", "Compare 1 with 2")}</button>
        <button type="button" className="h-btn h-btn-0" onClick={() => onChange([...ids].reverse())}>{T("Intercambiar", "Swap")}</button>
      </div>
      {error && <p role="alert" className="h-error">{error}</p>}
      {result && (
        <div aria-label={T("Diferencias", "Differences")}>
          <p role="status">{emptyText ? T("Una de las dos no tiene texto.", "One of the two has no text.") : result.identical_read_text ? T("Dicen lo mismo.", "They say the same.")
            : [count(result.summary.added, "línea añadida", "líneas añadidas", "line added", "lines added"), count(result.summary.removed, "quitada", "quitadas", "removed", "removed"), count(result.summary.equal, "igual", "iguales", "the same", "the same")].join(", ")}
            {result.text_scope === "extracts" && ` ${T("Solo se han leído las primeras 20.000 letras de cada una.", "Only the first 20,000 characters of each were read.")}`}</p>
          {result.truncated && <p role="alert" className="h-error">{T("Hay más filas de las que se muestran.", "There are more rows than the ones shown.")}</p>}
          <div className="e-fila">
            <label className="h-dato"><span>{T("Solo cambios", "Only changes")}</span><input type="checkbox" className="h-int" role="switch" checked={onlyChanges} onChange={(event) => setOnlyChanges(event.target.checked)} /></label>
            <button type="button" className="h-btn h-btn-0 h-btn-s" onClick={copy}>{T("Copiar la comparación", "Copy the comparison")}</button>
          </div>
          <ol className="e-difs">{rows.map((row, index) => (
            <li key={index} data-kind={row.tag}><span className="num">{row.a ?? ""}</span><span className="num">{row.b ?? ""}</span><b>{signs[row.tag]}</b><code title={ending(row.ending)}>{row.text.replace(/\t/g, "⇥ ") || " "}{row.tag !== "equal" && row.ending !== "LF" ? <i> {ending(row.ending)}</i> : null}</code></li>
          ))}</ol>
        </div>
      )}
    </section>
  );
}
