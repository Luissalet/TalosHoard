import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { SPEAKER_LABEL } from "../format.js";

const percent = (value) => `${Math.round(value * 100)} %`;
const nameOf = (speaker) => SPEAKER_LABEL[speaker] || speaker;

/** Who speaks in a finished session: the name of each voice (the same in every line), telling «otros» apart into
 * voices, the guesses to confirm and the way back. */
export default function Voices({ sessionId, segments, act, onChanged, onUndo }) {
  const [state, setState] = useState(null);
  const [naming, setNaming] = useState(null);
  const [draft, setDraft] = useState("");
  const before = useRef(null);
  const load = useCallback(() => api.voices(sessionId).then(setState).catch(() => setState(null)), [sessionId]);
  useEffect(() => { load(); }, [load]);
  const now = state && state.state;
  useEffect(() => {
    if (before.current === "working" && now !== "working") onChanged();
    before.current = now;
    if (now !== "working") return undefined;
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
  }, [now, load]); // eslint-disable-line react-hooks/exhaustive-deps

  const speakers = [...new Set(segments.map((s) => s.speaker))];
  const asked = ((state && state.voices) || []).filter((voice) => voice.maybe);
  const take = (result) => {
    if (!result) return null;
    onChanged(result.segments);
    setState(result.voices);
    return result;
  };
  const rename = async (from, to, uri) => {
    // Lines that already had that name stay as they are when this is undone.
    const ids = segments.filter((s) => s.speaker === from).map((s) => s.id);
    const merged = speakers.includes(to);
    if (!take(await act(() => api.renameVoice(sessionId, from, to, uri)))) return;
    onUndo(`«${nameOf(from)}» ahora es «${to}».`, async () => {
      if (!merged) take(await act(() => api.renameVoice(sessionId, to, from)));
      else {
        const back = await act(() => api.correctLines(sessionId, ids.map((id) => ({ id, speaker: from }))));
        if (back) { onChanged(back.segments); load(); }
      }
    });
  };
  const submit = (e) => {
    e.preventDefault();
    const to = draft.trim();
    const from = naming;
    setNaming(null);
    if (to && to !== nameOf(from)) rename(from, to);
  };
  const separate = async () => { const view = await act(() => api.separateVoices(sessionId)); if (view) setState(view); };
  const join = async () => { if (take(await act(() => api.joinVoices(sessionId), "Voces como antes de separarlas."))) onUndo(null); };
  const refuse = async (speaker) => { const view = await act(() => api.refuseVoice(sessionId, speaker)); if (view) setState(view); };

  if (!speakers.length) return null;
  return (
    <div className="mb-3 grid gap-2" data-voices="">
      <div className="flex flex-wrap items-center gap-2">
        <span className="label mb-0">Voces</span>
        {speakers.map((speaker) => (naming === speaker ? (
          <form key={speaker} className="flex flex-wrap items-center gap-2" onSubmit={submit}>
            <input className="field field-sm" style={{ width: 170 }} maxLength={60} autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} onFocus={(e) => e.target.select()}
              onKeyDown={(e) => e.key === "Escape" && setNaming(null)} aria-label={`Nombre de ${nameOf(speaker)}`} />
            <button type="submit" className="btn btn-sm btn-primary">Guardar</button>
            <button type="button" className="btn btn-sm" onClick={() => setNaming(null)}>Cancelar</button>
          </form>
        ) : (
          <button key={speaker} type="button" className="btn btn-sm" title="Poner nombre a esta voz" aria-label={`Poner nombre a ${nameOf(speaker)}`} onClick={() => { setNaming(speaker); setDraft(nameOf(speaker)); }}>
            {nameOf(speaker)} <span aria-hidden="true">✎</span>
          </button>
        )))}
        {state && state.state === "working" && <span className="help num" role="status">Separando voces, {percent(state.progress)}</span>}
        {state && state.state !== "working" && state.can && !state.voices.length && <button type="button" className="btn-link text-[13px]" onClick={separate}>Separar voces</button>}
        {state && state.state !== "working" && state.undo && <button type="button" className="btn-link text-[13px]" onClick={join}>Deshacer separación</button>}
      </div>
      {state && state.state === "failed" && <p className="help" role="alert" style={{ color: "var(--danger-ink)" }}>{state.error}</p>}
      {asked.map(({ label, maybe }) => (
        <div key={label} className="flex flex-wrap items-center gap-2 text-[13px]" role="group" aria-label={label}>
          <span>¿{label} es <strong>{maybe.name}</strong>? <span className="help num">{percent(maybe.confidence)}</span></span>
          <button type="button" className="btn btn-sm" onClick={() => rename(label, maybe.name, maybe.uri)}>Sí</button>
          <button type="button" className="btn btn-sm" onClick={() => refuse(label)}>No</button>
        </div>
      ))}
    </div>
  );
}
