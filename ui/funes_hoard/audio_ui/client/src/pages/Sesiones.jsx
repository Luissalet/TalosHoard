import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useEditorSnapshot, useTurnRefresh } from "../copilot.js";
import { changedFields } from "../copilot-context.js";
import { useApp } from "../App.jsx";
import { Empty, PageHeader, StatusChip } from "../components/ui.jsx";
import { fmtDateTime, fmtDuration, KIND_LABEL } from "../format.js";

export default function Sesiones() {
  const { status, act } = useApp();
  const [rows, setRows] = useState(null);
  const [tags, setTags] = useState([]);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [tag, setTag] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [importing, setImporting] = useState(false);
  const file = useRef(null);
  const meetingFiles = useRef(null);
  const written = useRef(null);
  const [meeting, setMeeting] = useState(false);
  const [path, setPath] = useState("");

  const load = () => api.sessions({ q, kind, tag, from, to }).then((r) => setRows(r.sessions)).catch(() => setRows([]));
  useEffect(() => { load(); }, [q, kind, tag, from, to, status.sessions_total, status.queue_depth]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.tags().then((r) => setTags(r.tags)).catch(() => {}); }, [status.sessions_total]);
  // After an assistant turn the list is read again in place; the filters stay as they are.
  useTurnRefresh(() => { load(); api.tags().then((r) => setTags(r.tags)).catch(() => {}); });
  useEditorSnapshot(() => {
    const fields = changedFields({ q: "", kind: "", tag: "", from: "", to: "" }, { q, kind, tag, from, to });
    return { kind: "sessions-filter-form", object_id: null, dirty: Object.keys(fields).length > 0, fields };
  });

  const onImport = async (e) => {
    const chosen = e.target.files && e.target.files[0];
    if (!chosen) return;
    setImporting(true);
    await act(() => api.importFile(chosen, { kind: "other" }), `«${chosen.name}» importado; se transcribe en segundo plano.`);
    setImporting(false);
    e.target.value = "";
    load();
  };

  // Minutes written elsewhere: Baird's last meeting, a folder or a file. The same meeting again is a new version.
  const bring = async (work) => {
    setImporting(true);
    const result = await act(work);
    setImporting(false);
    if (result && result.session_id) window.location.hash = `#/sesiones/${result.session_id}`;
  };
  // Subtitles or a transcript written elsewhere: a session with its lines, without audio.
  const onTranscript = (e) => {
    const one = e.target.files && e.target.files[0];
    e.target.value = "";
    if (one) bring(async () => {
      const session = await api.importTranscript({ text: await one.text(), title: one.name.replace(/\.[^.]+$/, "") });
      return { session_id: session.id };
    });
  };
  const onMeetingFiles = (e) => {
    const chosen = Array.from(e.target.files || []);
    e.target.value = "";
    if (chosen.length) bring(() => api.importMeetingFiles(chosen));
  };

  return (
    <div>
      <PageHeader title="Sesiones" description="Reuniones, entrevistas y notas grabadas o importadas. Abre una para escucharla junto a su transcripción.">
        <div className="flex flex-wrap gap-2">
          <input ref={file} type="file" accept=".wav,.mp3,.m4a,.ogg,.opus,.flac,.mp4,.webm,.mkv,.aac,.mov" className="hidden" onChange={onImport} />
          <button type="button" className="btn" disabled={importing} onClick={() => file.current && file.current.click()}>{importing ? "Importando…" : "Importar archivo"}</button>
          <input ref={written} type="file" accept=".srt,.vtt,.txt" className="hidden" onChange={onTranscript} data-import-transcript="" />
          <button type="button" className="btn" disabled={importing} onClick={() => written.current && written.current.click()}>Importar transcripción</button>
          <button type="button" className="btn" aria-expanded={meeting} onClick={() => setMeeting((open) => !open)} data-import-meeting="">Importar acta</button>
          <a href="#/grabar" className="btn btn-primary">Grabar</a>
        </div>
      </PageHeader>
      {meeting && (
        <section className="panel mb-4 grid gap-3" aria-label="Importar un acta">
          <p className="help">Trae una reunión con su transcripción, acuerdos, responsables e imágenes. Si la reunión ya está aquí, se guarda como una versión nueva y sus plazos y citas se conservan.</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-primary" disabled={importing} onClick={() => bring(() => api.importMeeting({}))} data-import-baird="">Última reunión de Baird</button>
            <input ref={meetingFiles} type="file" multiple accept=".md,.markdown,.txt,.jsonl,.jpg,.png" className="hidden" onChange={onMeetingFiles} />
            <button type="button" className="btn" disabled={importing} onClick={() => meetingFiles.current && meetingFiles.current.click()}>Elegir archivos del acta</button>
          </div>
          <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (path.trim()) bring(() => api.importMeeting({ path: path.trim() })); }}>
            <input className="field min-w-0 flex-1" value={path} onChange={(e) => setPath(e.target.value)} placeholder="Carpeta de la reunión o acta .md de este PC" aria-label="Ruta de la reunión" />
            <button type="submit" className="btn" disabled={importing || !path.trim()}>Importar ruta</button>
          </form>
        </section>
      )}
      <div className="mb-4 grid gap-2 md:grid-cols-[minmax(0,1fr)_150px_150px_140px_140px]">
        <input className="field" placeholder="Buscar en títulos y texto…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Buscar" />
        <select className="field" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Tipo">
          <option value="">Todos los tipos</option>
          {Object.entries(KIND_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <select className="field" value={tag} onChange={(e) => setTag(e.target.value)} aria-label="Etiqueta">
          <option value="">Todas las etiquetas</option>
          {tags.map((t) => <option key={t.tag} value={t.tag}>{t.tag} ({t.count})</option>)}
        </select>
        <input className="field" type="date" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="Desde" />
        <input className="field" type="date" value={to} onChange={(e) => setTo(e.target.value)} aria-label="Hasta" />
      </div>
      {rows === null ? (
        <p className="help">Cargando…</p>
      ) : rows.length === 0 ? (
        <Empty title={q || kind || tag || from || to ? "Nada coincide con estos filtros" : "Todavía no hay sesiones"} action={<a href="#/grabar" className="btn btn-primary">Grabar la primera</a>}>
          {q || kind || tag || from || to ? "Prueba con otras palabras o quita filtros." : "Graba una reunión o importa un archivo de audio para empezar."}
        </Empty>
      ) : (
        <div className="panel-white p-0 md:px-3">
          {rows.map((s) => (
            <a data-hoard-thing={`hoard://talos/recording/${s.id}`} data-hoard-type="audio" data-hoard-title={s.title} key={s.id} href={`#/sesiones/${s.id}`} className="row">
              <div className="flex flex-wrap items-center gap-2">
                <span className="min-w-0 flex-1 truncate text-[15px] font-semibold">{s.title}</span>
                <StatusChip status={s.status} />
                <span className="chip">{KIND_LABEL[s.kind]}</span>
                {s.minutes_items != null && <span className="chip chip-ok">acta · {s.minutes_items} {s.minutes_items === 1 ? "acción" : "acciones"}</span>}
                <span className="help num">{fmtDuration(s.duration_s)}</span>
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-2 help">
                <span>{fmtDateTime(s.started_at)}</span>
                <span>· {s.origin === "baird" ? "reunión importada" : s.sources.mic && s.sources.system ? "yo + otros" : s.sources.mic ? "micrófono" : "sistema"}</span>
                {s.tags.map((t) => <span key={t} className="chip chip-tag">{t}</span>)}
              </div>
              {s.first_line && <div className="mt-1 truncate text-[13px]" style={{ color: "var(--muted)" }}>{s.first_line}</div>}
            </a>
          ))}
        </div>
      )}
    </div>
  );
}
