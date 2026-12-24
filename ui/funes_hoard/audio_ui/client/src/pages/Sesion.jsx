import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useEditorSnapshot, useTurnRefresh } from "../copilot.js";
import { changedFields } from "../copilot-context.js";
import { useApp } from "../App.jsx";
import Chapters, { useChapters } from "../components/Chapters.jsx";
import MinutesRelated, { isPrivateSession } from "../components/FamilyRelated.jsx";
import { FamilyLinksOf } from "../components/FamilyLinks.jsx";
import Lanes from "../components/Lanes.jsx";
import Minutes, { SPHERE_LABEL } from "../components/Minutes.jsx";
import Player from "../components/Player.jsx";
import Screen from "../components/Screen.jsx";
import Transcript from "../components/Transcript.jsx";
import Voices from "../components/Voices.jsx";
import { Confirm, PageHeader, StatusChip } from "../components/ui.jsx";
import { fmtDateTime, fmtDuration, KIND_LABEL } from "../format.js";
import { useLive } from "../live.js";

function Editable({ value, onCommit, draftRef, className = "field", as = "input", ...props }) {
  const [draft, setDraft] = useState(value || "");
  const loaded = useRef(value || "");
  // A reload (also after an assistant turn) only replaces the text if the user has not typed over it.
  useEffect(() => {
    const next = value || "";
    const previous = loaded.current;
    loaded.current = next;
    setDraft((current) => (current === previous ? next : current));
  }, [value]);
  if (draftRef) draftRef.current = draft;
  const commit = () => { if (draft !== (value || "")) onCommit(draft); };
  const Tag = as;
  return <Tag className={className} value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => as === "input" && e.key === "Enter" && commit()} {...props} />;
}

export default function Sesion() {
  const { route, act, status, stopRecording, notify } = useApp();
  const id = route.id;
  const [session, setSession] = useState(null);
  const [missing, setMissing] = useState(false);
  const [seek, setSeek] = useState(null);
  const [time, setTime] = useState(0);
  const [confirm, setConfirm] = useState(false);
  const [tagDraft, setTagDraft] = useState("");
  const [chaptersState, setChaptersState] = useChapters(id, !!session && session.status === "done");
  const [minutesState, setMinutesState] = useState(null);
  useEffect(() => setMinutesState(null), [id]);
  const [moments, setMoments] = useState(null);
  const [undo, setUndo] = useState(null);

  const load = useCallback(() => api.session(id).then(setSession).catch(() => setMissing(true)), [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    document.addEventListener("hoard-proposal-applied", load);
    return () => document.removeEventListener("hoard-proposal-applied", load);
  }, [load]);
  const finished = !!session && session.status === "done";
  useEffect(() => { if (finished) api.moments(id).then(setMoments).catch(() => setMoments(null)); }, [id, finished]);
  const active = !!session && (session.status === "recording" || session.status === "processing");
  const { segments: liveSegments } = useLive(id, active, () => load());
  // After an assistant turn the session is read again in place; the title/notes being typed keep their text.
  useTurnRefresh(() => { load(); });
  const titleDraft = useRef(null);
  const notesDraft = useRef(null);
  const projectDraft = useRef(null);
  useEditorSnapshot(() => {
    if (!session) return null;
    const fields = changedFields(
      { title: session.title || "", notes: session.notes || "", new_tag: "" },
      { title: titleDraft.current ?? session.title ?? "", notes: notesDraft.current ?? session.notes ?? "", new_tag: tagDraft },
    );
    return { kind: "session-form", object_id: id, dirty: Object.keys(fields).length > 0, fields };
  });
  useEffect(() => {
    const t = Number(route.query.get("t"));
    if (session && session.status === "done" && Number.isFinite(t) && t > 0) goTo(t);
  }, [session && session.status, route.query]); // eslint-disable-line react-hooks/exhaustive-deps
  // A meeting imported with its transcript has no audio: the moment is shown in the text.
  const silent = !!session && ["baird", "transcript"].includes(session.origin) && !session.audio_path;
  const goTo = (t, play = true) => { if (silent) setTime(t + 0.01); else setSeek({ t, play }); };

  if (missing) return <p className="help">Esta sesión no existe (puede que se haya borrado). <a href="#/sesiones" className="btn-link">Volver</a></p>;
  if (!session) return <p className="help">Cargando…</p>;

  const save = async (patch, message) => {
    const updated = await act(() => api.patchSession(id, patch), message);
    if (updated) setSession((s) => ({ ...s, ...updated }));
  };
  const addTag = (e) => {
    e.preventDefault();
    if (!tagDraft.trim()) return;
    save({ add_tags: [tagDraft.trim()] }, "Etiqueta añadida.");
    setTagDraft("");
  };
  const remove = async () => {
    setConfirm(false);
    if (await act(() => api.deleteSession(id), "Sesión borrada.")) window.location.hash = "#/sesiones";
  };
  const segments = active ? [...session.segments.filter((s) => !liveSegments.some((l) => l.id === s.id)), ...liveSegments].sort((a, b) => a.start_s - b.start_s || a.id - b.id) : session.segments;
  const isRecordingThis = status.recording && status.recording.session_id === id;
  const takeLines = (lines) => { if (lines) setSession((s) => ({ ...s, segments: lines })); else load(); };
  const offerUndo = (message, run) => setUndo(message ? { message, run } : null);
  const correct = async (change) => {
    const result = await act(() => api.correctLines(id, [change]));
    if (!result) return;
    takeLines(result.segments);
    const before = result.before[0];
    if (!before) return;
    const gone = change.text === "";
    offerUndo(gone ? "Línea quitada." : "Línea corregida.", async () => {
      const back = await act(() => (gone ? api.restoreLine(id, before) : api.correctLines(id, [{ id: change.id, text: before.text, speaker: before.speaker }])), gone ? "Línea restaurada." : "Corrección deshecha.");
      if (back) takeLines(back.segments);
    });
  };

  return (
    <div>
      <a href="#/sesiones" className="btn-link text-[13px]">← Sesiones</a>
      <PageHeader title={<Editable value={session.title} draftRef={titleDraft} onCommit={(v) => save({ title: v }, "Título guardado.")} className="field text-[22px] font-semibold" aria-label="Título" maxLength={200} />}>
        <div className="flex flex-wrap gap-2">
          <a className="btn" href={`#/buscar?session_id=${encodeURIComponent(id)}&session_title=${encodeURIComponent(session.title)}`}>Buscar en esta sesión</a>
          {isRecordingThis && <button type="button" className="btn btn-primary" onClick={stopRecording}>Parar grabación</button>}
          {session.status === "done" && ["txt", "srt", "md"].map((f) => <a key={f} className="btn" href={api.exportUrl(id, f)} download>{f.toUpperCase()}</a>)}
          {session.status === "failed" && <button type="button" className="btn" onClick={() => act(() => api.retranscribe(id), "Transcripción en cola.")}>Reintentar</button>}
          <button type="button" className="btn btn-danger" onClick={() => setConfirm(true)} disabled={isRecordingThis}>Borrar</button>
        </div>
      </PageHeader>
      <div className="mb-4 flex flex-wrap items-center gap-2 help">
        <StatusChip status={session.status} />
        <select className="field field-sm w-auto" value={session.kind} onChange={(e) => save({ kind: e.target.value }, "Tipo guardado.")} aria-label="Tipo">
          {Object.entries(KIND_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <span>{fmtDateTime(session.started_at)}</span>
        <span>· {fmtDuration(session.duration_s)}</span>
        <span>· {session.origin === "transcript" ? "transcripción importada" : session.sources.mic && session.sources.system ? "micrófono + sistema" : session.sources.mic ? "micrófono" : "sistema"}</span>
        <span>· {session.language === "auto" ? "idioma detectado" : session.language}</span>
        {session.error && <span className="chip chip-danger">{session.error}</span>}
        {session.stats && session.stats.no_speech && <span className="chip chip-warn">sin voz detectada</span>}
        {session.stats && session.stats.final && (session.stats.final.skipped_silent > 0 || session.stats.final.dropped > 0) && (
          <span className="help">· {session.stats.final.skipped_silent} fragmentos en silencio · {session.stats.final.dropped} líneas descartadas como ruido</span>
        )}
        {session.stats && session.stats.final && session.stats.final.echo && session.stats.final.echo.removed > 0 && (
          <span className="help" title={(session.stats.final.echo.texts || []).join(" | ")}>· {session.stats.final.echo.removed} líneas de eco del micrófono eliminadas</span>
        )}
      </div>
      <hoard-proposal uri={`hoard://talos/recording/${id}`} />
      <hoard-proposal uri={`hoard://talos/minutes/${id}`} />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="grid gap-4">
          {session.status === "done" && !silent && <Player sessionId={id} duration={session.duration_s} seekTo={seek} onTime={setTime} chapters={chaptersState && chaptersState.chapters} />}
          {session.status === "done" && <Lanes segments={segments} moments={moments} duration={session.duration_s} time={time} onSeek={(t) => goTo(t, false)} />}
          {session.status === "processing" && <div className="banner banner-processing">Transcribiendo la sesión completa… el texto provisional se sustituirá al terminar.</div>}
          <Chapters sessionId={id} state={chaptersState} setState={setChaptersState} onSeek={goTo} notify={notify} time={time} />
          <Screen sessionId={id} moments={moments} time={time} onSeek={(t) => goTo(t, false)} />
          <Minutes moments={moments} sessionId={id} sessionDone={session.status === "done"} onSeek={goTo} onShow={(t) => goTo(t, false)} notify={notify} onState={setMinutesState} linksOff={isPrivateSession(session)} focus={route.query.get("accion")} />
          <section className="panel-white">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="text-[17px] font-semibold">Transcripción</h2>
              <span className="help">{segments.length} líneas · pulsa una para saltar</span>
            </div>
            {session.status === "done" && <Voices sessionId={id} segments={segments} act={act} onChanged={takeLines} onUndo={offerUndo} />}
            {undo && (
              <div className="mb-3 flex flex-wrap items-center gap-2 text-[13px]" role="status" data-undo="">
                <span>{undo.message}</span>
                <button type="button" className="btn btn-sm" onClick={() => { setUndo(null); undo.run(); }}>Deshacer</button>
              </div>
            )}
            {session.status === "done" && !segments.length && !undo ? (
              <p className="help px-2 py-6 text-center">Sin voz detectada: la grabación solo contiene silencio o ruido, así que no hay texto que mostrar.</p>
            ) : (
              <Transcript onCorrect={session.status === "done" ? correct : undefined} segments={segments} currentTime={session.status === "done" ? time : null} onSeek={session.status === "done" ? goTo : undefined} follow={active} />
            )}
          </section>
        </div>
        <aside className="grid content-start gap-4">
          <section className="panel">
            <label className="label" htmlFor="notes">Notas</label>
            <Editable as="textarea" id="notes" value={session.notes} draftRef={notesDraft} onCommit={(v) => save({ notes: v }, "Notas guardadas.")} placeholder="Acuerdos, tareas, contexto… se guarda al salir del campo." maxLength={20000} />
            <FamilyLinksOf text={session.notes} label="Enlaces de las notas" lang="es" off={isPrivateSession(session)} />
          </section>
          <section className="panel" aria-labelledby="scope-title" data-session-scope="">
            <div className="label" id="scope-title">Memoria de la familia</div>
            <p className="help mb-2">Dónde se archiva el acta en la memoria central. Si no lo cambias, en la esfera personal, como siempre.</p>
            <label className="label" htmlFor="session-sphere">Esfera</label>
            <select id="session-sphere" className="field field-sm" value={session.sphere || "personal"} onChange={(e) => save({ sphere: e.target.value }, "Esfera guardada.")}>
              {Object.entries(SPHERE_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <label className="label mt-2" htmlFor="session-project">Proyecto (opcional)</label>
            <Editable id="session-project" className="field field-sm" value={session.project || ""} draftRef={projectDraft} onCommit={(v) => save({ project: v.trim() }, v.trim() ? "Proyecto guardado." : "Proyecto quitado.")} placeholder="Sin proyecto" maxLength={120} />
          </section>
          <section className="panel">
            <div className="label">Etiquetas</div>
            <div className="flex flex-wrap gap-1">
              {session.tags.map((t) => (
                <span key={t} className="chip chip-tag">{t} <button type="button" className="ml-1" aria-label={`Quitar ${t}`} onClick={() => save({ remove_tags: [t] }, "Etiqueta quitada.")}>×</button></span>
              ))}
              {!session.tags.length && <span className="help">Sin etiquetas.</span>}
            </div>
            <form onSubmit={addTag} className="mt-2 flex gap-2">
              <input className="field field-sm" value={tagDraft} onChange={(e) => setTagDraft(e.target.value)} placeholder="nueva etiqueta" maxLength={40} aria-label="Nueva etiqueta" />
              <button type="submit" className="btn btn-sm">Añadir</button>
            </form>
          </section>
          {session.status === "done" && minutesState && minutesState.minutes && (
            <MinutesRelated session={session} minutes={minutesState.minutes} generating={minutesState.generating} />
          )}
        </aside>
      </div>
      <Confirm open={confirm} title="¿Borrar esta sesión?" onConfirm={remove} onCancel={() => setConfirm(false)}>Se eliminan el audio, la transcripción y las notas. No se puede deshacer.</Confirm>
    </div>
  );
}
