import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { useEditorSnapshot, useTurnRefresh } from "../copilot.js";
import { changedFields } from "../copilot-context.js";
import { useApp } from "../App.jsx";
import ChaptersBar, { useChapters } from "../components/Chapters.jsx";
import MinutesRelated, { isPrivateSession } from "../components/FamilyRelated.jsx";
import { FamilyLinksOf } from "../components/FamilyLinks.jsx";
import Minutes from "../components/Minutes.jsx";
import Talk from "../components/Talk.jsx";
import Track from "../components/Track.jsx";
import VoicesBar, { useVoices, VoicesAsk } from "../components/Voices.jsx";
import { Confirm, StatusChip } from "../components/ui.jsx";
import { fmtDateTime, fmtDuration, KIND_LABEL, speakerName, SPHERE_LABEL } from "../format.js";
import { useLive } from "../live.js";
import { T, useActions, useProposals } from "../say.js";

function Editable({ value, onCommit, draftRef, className = "h-campo", as = "input", ...props }) {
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
  return <Tag className={className} value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={commit} onKeyDown={(e) => as === "input" && e.key === "Enter" && e.target.blur()} {...props} />;
}

export default function Sesion() {
  const { route, act, status, stopRecording, notify } = useApp();
  const id = route.id;
  const uri = `hoard://talos/recording/${id}`;
  const [session, setSession] = useState(null);
  const [missing, setMissing] = useState(false);
  const [moments, setMoments] = useState(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [tab, setTab] = useState(() => (route.query.get("accion") ? "acta" : window.matchMedia("(max-width:760px)").matches ? "texto" : "acta"));
  const [tagDraft, setTagDraft] = useState("");
  const done = !!session && session.status === "done";
  const [chapters, setChapters] = useChapters(id, done);
  const [minutesState, setMinutesState] = useState(null);
  const track = useRef(null);
  const minutes = useRef(null);
  const centre = useRef(null);

  const load = useCallback(() => api.session(id).then(setSession).catch(() => setMissing(true)), [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (done) api.moments(id).then(setMoments).catch(() => setMoments(null)); }, [id, done]);
  const active = !!session && (session.status === "recording" || session.status === "processing");
  const { segments: liveSegments } = useLive(id, active, () => load());
  // After an assistant turn the session is read again in place; the title/notes being typed keep their text.
  useTurnRefresh(() => { load(); });
  useProposals(centre, uri, load, !!session);
  useEffect(() => {
    const known = (window.hoardGestures = window.hoardGestures || {});
    known.selection = () => (document.querySelector(".h-velo") ? [] : [uri]);
    return () => { delete known.selection; };
  }, [uri]);

  const titleDraft = useRef(null);
  const notesDraft = useRef(null);
  useEditorSnapshot(() => {
    if (!session) return null;
    const fields = changedFields(
      { title: session.title || "", notes: session.notes || "", new_tag: "" },
      { title: titleDraft.current ?? session.title ?? "", notes: notesDraft.current ?? session.notes ?? "", new_tag: tagDraft },
    );
    return { kind: "session-form", object_id: id, dirty: Object.keys(fields).length > 0, fields };
  });

  const silent = !!session && !session.audio_path;
  const seek = useCallback((t, play = false) => track.current?.seek(t, play), []);
  const at = Number(route.query.get("t"));
  useEffect(() => { if (done && Number.isFinite(at) && at > 0) seek(at, !silent); }, [done, at]); // eslint-disable-line react-hooks/exhaustive-deps

  const lines = useMemo(() => {
    if (!session) return [];
    if (!active) return session.segments;
    return [...session.segments.filter((s) => !liveSegments.some((l) => l.id === s.id)), ...liveSegments].sort((a, b) => a.start_s - b.start_s || a.id - b.id);
  }, [session, active, liveSegments]);

  const take = (result) => { if (result) setSession((s) => ({ ...s, segments: result.segments })); return result; };
  const correct = useCallback(async (change) => {
    const result = take(await act(() => api.correctLines(id, [change])));
    const before = result && result.before[0];
    if (!before) return;
    const back = change.text === "" ? () => api.restoreLine(id, before) : () => api.correctLines(id, [{ id: change.id, text: before.text, speaker: before.speaker }]);
    notify(change.text === "" ? T("Línea quitada.", "Line removed.") : T("Línea corregida.", "Line corrected."), [{ title: T("Deshacer", "Undo"), run: async () => take(await act(back)) }]);
  }, [id, act]); // eslint-disable-line react-hooks/exhaustive-deps
  const [voices, setVoices] = useVoices(id, done, (view) => {
    if (view && view.state === "failed") { notify(view.error); return; }
    load();
    notify(T("Voces separadas.", "Voices told apart."), [{ title: T("Deshacer", "Undo"), run: async () => { const back = take(await act(() => api.joinVoices(id))); if (back) setVoices(back.voices); } }]);
  });
  const separate = async () => { const view = await act(() => api.separateVoices(id)); if (view) setVoices(view); };
  const refuse = async (speaker) => { const view = await act(() => api.refuseVoice(id, speaker)); if (view) setVoices(view); };
  const rename = async (from, to, uri) => {
    const named = take(await act(() => api.renameVoice(id, from, to, uri)));
    if (!named) return;
    setVoices(named.voices);
    notify(T(`${speakerName(from)} es ${to}.`, `${speakerName(from)} is ${to}.`), [{ title: T("Deshacer", "Undo"), run: async () => { const back = take(await act(() => api.renameVoice(id, to, from))); if (back) setVoices(back.voices); } }]);
  };

  const save = async (patch, message) => {
    const updated = await act(() => api.patchSession(id, patch), message);
    if (updated) setSession((s) => ({ ...s, ...updated }));
  };
  const recording = status.recording && status.recording.session_id === id;
  const go = (href) => { window.location.hash = href; };
  const search = session ? `#/buscar?session_id=${encodeURIComponent(id)}&session_title=${encodeURIComponent(session.title)}` : "#/buscar";
  useActions([
    { id: "play", title: T("Escuchar o parar", "Play or pause"), keywords: "play pausa audio", when: done && !silent, run: () => track.current?.toggle() },
    { id: "write", title: minutes.current?.has ? T("Volver a escribir el acta", "Write the minutes again") : T("Escribir el acta", "Write the minutes"), keywords: "acta resumen minutes", when: done && !!minutes.current?.can, run: () => minutes.current.generate() },
    { id: "copy", title: T("Copiar el acta", "Copy the minutes"), keywords: "acta markdown", when: !!minutes.current?.has, run: () => minutes.current.copy() },
    { id: "send", title: T("Enviar los compromisos a Kafka y People", "Send the commitments to Kafka and People"), keywords: "plazos citas agenda", when: !!minutes.current?.has, run: () => minutes.current.send() },
    { id: "voices", title: T("Separar las voces", "Tell the voices apart"), keywords: "hablantes quién habla speakers", when: done && !!voices && voices.can && voices.state !== "working" && !voices.voices.length, run: separate },
    { id: "find", title: T("Buscar en esta reunión", "Search in this meeting"), keywords: "buscar texto", run: () => go(search) },
    { id: "delete", title: T("Borrar esta reunión", "Delete this meeting"), keywords: "borrar eliminar", when: !recording, run: () => setConfirm(true) },
  ]);

  if (missing) return <div className="h-vacio"><b>{T("Esta sesión ya no existe", "This session no longer exists")}</b><a className="h-btn" href="#/sesiones">{T("Ver las sesiones", "See the sessions")}</a></div>;
  if (!session) return <p className="h-vacio"><span className="h-carga">{T("Cargando", "Loading")}</span></p>;

  const addTag = (e) => { e.preventDefault(); if (tagDraft.trim()) { save({ add_tags: [tagDraft.trim()] }); setTagDraft(""); } };
  const remove = async () => { setConfirm(false); if (await act(() => api.deleteSession(id), T("Sesión borrada.", "Session deleted."))) go("#/sesiones"); };
  const cleaned = (session.stats && session.stats.final) || {};
  const facts = [
    [T("Cuándo", "When"), fmtDateTime(session.started_at)], [T("Duración", "Length"), fmtDuration(session.duration_s)],
    [T("Origen", "Source"), session.origin === "baird" ? T("Acta importada", "Imported minutes") : session.origin === "transcript" ? T("Transcripción importada", "Imported transcript") : session.origin === "import" ? T("Archivo importado", "Imported file")
      : session.sources.mic && session.sources.system ? T("Micrófono y sistema", "Microphone and system") : session.sources.mic ? T("Micrófono", "Microphone") : T("Sistema", "System")],
    [T("Idioma", "Language"), session.language === "auto" ? T("Detectado", "Detected") : session.language],
    cleaned.skipped_silent > 0 && [T("En silencio", "Silent"), T(`${cleaned.skipped_silent} fragmentos`, `${cleaned.skipped_silent} chunks`)],
    cleaned.dropped > 0 && [T("Descartadas", "Dropped"), T(`${cleaned.dropped} líneas de ruido`, `${cleaned.dropped} lines of noise`)],
    cleaned.echo && cleaned.echo.removed > 0 && [T("Eco quitado", "Echo removed"), T(`${cleaned.echo.removed} líneas`, `${cleaned.echo.removed} lines`), (cleaned.echo.texts || []).join(" | ")],
  ].filter(Boolean);
  const tabs = [["texto", T("Texto", "Text")], ["acta", T("Acta", "Minutes")], ["ficha", T("Ficha", "Details")]];

  return (
    <div className="a-sesion" data-tab={tab}>
      <header className="h-herr a-cabeza">
        <a href="#/sesiones" className="h-btn h-btn-0 h-btn-i" aria-label={T("Sesiones", "Sessions")}><svg className="h-ic" viewBox="0 0 16 16"><path d="M10 3L5 8l5 5" /></svg></a>
        <Editable value={session.title} draftRef={titleDraft} onCommit={(v) => save({ title: v })} className="a-titulo" aria-label={T("Título", "Title")} maxLength={200} data-proposal-path="title" />
        {session.status !== "done" && <StatusChip status={session.status} />}
        <select className="h-sel a-tipo" value={session.kind} onChange={(e) => save({ kind: e.target.value })} aria-label={T("Tipo", "Kind")}>
          {Object.entries(KIND_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <a className="h-btn h-btn-0" href={search}>{T("Buscar", "Search")}</a>
        {recording && <button type="button" className="h-btn h-btn-1" onClick={stopRecording}>{T("Parar", "Stop")}</button>}
        {done && <span className="a-salidas">{["txt", "srt", "md"].map((f) => <a key={f} className="h-btn h-btn-0" href={api.exportUrl(id, f)} download>{f.toUpperCase()}</a>)}</span>}
        {session.status === "failed" && <button type="button" className="h-btn" onClick={() => act(() => api.retranscribe(id), T("Transcripción en cola.", "Transcription queued."))}>{T("Reintentar", "Try again")}</button>}
        <button type="button" className="h-btn h-btn-0 h-btn-x" onClick={() => setConfirm(true)} disabled={recording}>{T("Borrar", "Delete")}</button>
      </header>

      <div className="a-centro" ref={centre} data-proposal-uri={uri}>
        <hoard-proposal brief="" uri={uri} />
        {session.error && <p className="h-aviso" role="alert"><span className="h-crece">{session.error}</span></p>}
        {session.status === "processing" && <p className="h-aviso"><span className="h-carga">{T("Transcribiendo la sesión completa", "Transcribing the whole session")}</span></p>}
        {done && lines.length > 0 && (
          <Track ref={track} sessionId={id} session={session} segments={lines} sound={!silent} moments={moments} chapters={(chapters && chapters.chapters) || []} onTime={setTime} onPlaying={setPlaying} onRename={rename}
            voicesBar={<VoicesBar state={voices} onSeparate={separate} />} asked={<VoicesAsk state={voices} onName={rename} onRefuse={refuse} />}
            chaptersBar={<ChaptersBar sessionId={id} state={chapters} setState={setChapters} notify={notify} />} />
        )}
        {done && !lines.length && !silent && <audio className="a-solo" controls preload="metadata" src={api.audioUrl(id)} />}
        <nav className="h-tabs a-solo-movil" role="tablist">{tabs.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>{label}</button>)}</nav>
        <div className="a-caja-texto">
          {lines.length > 0
            ? <Talk segments={lines} chapters={done ? chapters && chapters.chapters : null} time={done ? time : null} playing={playing} follow={active} onSeek={done ? seek : undefined} onCorrect={done ? correct : undefined} />
            : <div className="h-vacio"><b>{done ? T("Sin voz", "No speech") : T("Todavía no hay texto", "No text yet")}</b></div>}
        </div>
      </div>

      <aside className="a-lado">
        <nav className="h-tabs a-solo-mesa" role="tablist">{tabs.slice(1).map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key || (key === "acta" && tab === "texto")} onClick={() => setTab(key)}>{label}</button>)}</nav>
        <div className="h-rueda" hidden={tab === "ficha"}>
          <Minutes sessionId={id} sessionDone={done} onSeek={seek} onShow={(t) => seek(t)} notify={notify} onState={setMinutesState} handle={minutes} moments={moments} linksOff={isPrivateSession(session)} focus={route.query.get("accion")} />
          {!done && <div className="h-vacio">{T("El acta se escribe al terminar", "The minutes are written at the end")}</div>}
        </div>
        <div className="h-rueda a-ficha" hidden={tab !== "ficha"}>
          <label className="a-campo">{T("Notas", "Notes")}
            <Editable as="textarea" rows={6} value={session.notes} draftRef={notesDraft} onCommit={(v) => save({ notes: v }, T("Notas guardadas.", "Notes saved."))} maxLength={20000} />
          </label>
          <FamilyLinksOf text={session.notes} label={T("Enlaces de las notas", "Links in the notes")} off={isPrivateSession(session)} />
          <div className="h-dato"><span>{T("Etiquetas", "Tags")}</span>
            <form onSubmit={addTag} className="a-etiquetas">
              {session.tags.map((t) => <span key={t} className="h-ins">{t}<button type="button" aria-label={T(`Quitar ${t}`, `Remove ${t}`)} onClick={() => save({ remove_tags: [t] })}>×</button></span>)}
              <input className="a-en" value={tagDraft} onChange={(e) => setTagDraft(e.target.value)} placeholder={T("Añadir", "Add")} maxLength={40} aria-label={T("Nueva etiqueta", "New tag")} />
            </form>
          </div>
          <div data-session-scope="">
            <label className="h-dato"><span>{T("Esfera", "Sphere")}</span>
              <select className="h-sel" value={session.sphere || "personal"} onChange={(e) => save({ sphere: e.target.value })}>
                {Object.entries(SPHERE_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="h-dato"><span>{T("Proyecto", "Project")}</span>
              <Editable value={session.project || ""} onCommit={(v) => save({ project: v.trim() })} placeholder={T("Sin proyecto", "No project")} maxLength={120} />
            </label>
          </div>
          {facts.map(([name, value, hint]) => <div key={name} className="a-dato" title={hint}><span>{name}</span><span>{value}</span></div>)}
          {done && minutesState && minutesState.minutes && <MinutesRelated session={session} minutes={minutesState.minutes} generating={minutesState.generating} />}
        </div>
      </aside>
      <Confirm open={confirm} title={T("¿Borrar esta sesión?", "Delete this session?")} confirmLabel={T("Borrar", "Delete")} onConfirm={remove} onCancel={() => setConfirm(false)}>{T("Se borran el audio, el texto y las notas. No se puede deshacer.", "The audio, the text and the notes are deleted. It cannot be undone.")}</Confirm>
    </div>
  );
}
