import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useTurnRefresh } from "../copilot.js";
import { T } from "../say.js";

/** Chapters of a finished session: loaded once, written in the background after the transcription, re-read while being written. */
export function useChapters(sessionId, sessionDone) {
  const [state, setState] = useState(null);
  const timer = useRef(null);
  const load = useCallback(() => api.chapters(sessionId).then(setState).catch(() => setState(null)), [sessionId]);

  useEffect(() => {
    if (!sessionDone) return undefined;
    load();
    // The chapters of a meeting that just finished are written in the background: look again shortly.
    const later = [2000, 6000].map((ms) => setTimeout(load, ms));
    return () => later.forEach(clearTimeout);
  }, [sessionDone, load]);
  useTurnRefresh(() => { if (sessionDone) load(); });
  useEffect(() => {
    clearInterval(timer.current);
    if (state && state.generating) timer.current = setInterval(load, 2000);
    return () => clearInterval(timer.current);
  }, [state && state.generating, load]); // eslint-disable-line react-hooks/exhaustive-deps
  return [state, setState, load];
}

/** Write the chapters, or write them again. They are read on the track itself; nothing here when the session cannot have them. */
export default function ChaptersBar({ sessionId, state, setState, notify }) {
  const [busy, setBusy] = useState(false);
  if (!state) return null;
  const { chapters, generating, last, llm } = state;
  const generate = async () => {
    setBusy(true);
    try { setState(await api.makeChapters(sessionId, { regenerate: !!chapters })); } catch (error) { notify(error.message); }
    setBusy(false);
  };
  if (generating) return <span className="h-carga h-sub">{T("Escribiendo los capítulos", "Writing the chapters")}</span>;
  const noModel = llm && !llm.available;
  const failure = last && ["error", "no_model", "too_short"].includes(last.status) ? last : null;
  const why = noModel ? llm.detail || T("No hay modelo de lenguaje disponible", "No language model is available") : failure ? failure.detail : undefined;
  return (
    <button type="button" className={`h-btn h-btn-0 h-btn-s ${failure && failure.status === "error" ? "h-btn-x" : ""}`} disabled={busy || noModel} title={why} onClick={generate}>
      {chapters ? T("Rehacer capítulos", "Redo chapters") : T("Escribir capítulos", "Write chapters")}
    </button>
  );
}
