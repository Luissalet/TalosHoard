import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { speakerName } from "../format.js";
import { T } from "../say.js";

const percent = (value) => `${Math.round(value * 100)} %`;

/** The voices of a finished recording: who each one may be, and the work of telling them apart while it lasts. */
export function useVoices(sessionId, sessionDone, onEnd) {
  const [state, setState] = useState(null);
  const before = useRef(null);
  const end = useRef(onEnd);
  end.current = onEnd;
  const load = useCallback(() => api.voices(sessionId).then(setState).catch(() => setState(null)), [sessionId]);
  useEffect(() => { if (sessionDone) load(); }, [sessionDone, load]);
  const now = state && state.state;
  useEffect(() => {
    if (before.current === "working" && now !== "working") end.current(state);
    before.current = now;
    if (now !== "working") return undefined;
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
  }, [now, load]); // eslint-disable-line react-hooks/exhaustive-deps
  return [state, setState];
}

/** «Separar voces», while there is something to tell apart. */
export default function VoicesBar({ state, onSeparate }) {
  if (!state) return null;
  if (state.state === "working") return <span className="h-carga h-sub num" role="status">{T(`Separando voces, ${percent(state.progress)}`, `Telling voices apart, ${percent(state.progress)}`)}</span>;
  if (!state.can || state.voices.length) return null;
  return <button type="button" className="h-btn h-btn-0 h-btn-s" title={state.error || undefined} onClick={onSeparate}>{T("Separar voces", "Tell voices apart")}</button>;
}

/** A voice that sounds like somebody known: it is asked, with how sure it is, and only written with a yes. */
export function VoicesAsk({ state, onName, onRefuse }) {
  const asked = ((state && state.voices) || []).filter((voice) => voice.maybe);
  if (!asked.length) return null;
  return (
    <div className="a-voces">
      {asked.map(({ label, maybe }) => (
        <span key={label} role="group" aria-label={speakerName(label)}>
          <span>{T(`¿${speakerName(label)} es `, `Is ${speakerName(label)} `)}<b>{maybe.name}</b>? <i className="num">{percent(maybe.confidence)}</i></span>
          <button type="button" className="h-btn h-btn-s" onClick={() => onName(label, maybe.name, maybe.uri)}>{T("Sí", "Yes")}</button>
          <button type="button" className="h-btn h-btn-0 h-btn-s" onClick={() => onRefuse(label)}>{T("No", "No")}</button>
        </span>
      ))}
    </div>
  );
}
