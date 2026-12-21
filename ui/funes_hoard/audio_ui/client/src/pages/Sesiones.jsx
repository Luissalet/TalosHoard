import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useEditorSnapshot, useTurnRefresh } from "../copilot.js";
import { changedFields } from "../copilot-context.js";
import { useApp } from "../App.jsx";
import { StatusChip } from "../components/ui.jsx";
import { fmtClock, fmtDateTime, fmtDue, fmtDuration, KIND_LABEL, speakerName } from "../format.js";
import { T, useActions } from "../say.js";

const SOUND = ".wav,.mp3,.m4a,.ogg,.opus,.flac,.mp4,.webm,.mkv,.aac,.mov";
const WRITTEN = /\.(srt|vtt|txt)$/i;
const uriOf = (id) => `hoard://talos/recording/${id}`;

/** What a session holds, to read without opening it: its sound, the minutes, the screen and the first words. */
function Look({ session }) {
  const sound = useRef(null);
  const [blocks, setBlocks] = useState([]);
  const [minutes, setMinutes] = useState(null);
  useEffect(() => {
    let live = true;
    fetch(`/api/family/things/preview?uri=${encodeURIComponent(uriOf(session.id))}`).then((r) => (r.ok ? r.json() : { blocks: [] })).then((found) => live && setBlocks(found.blocks)).catch(() => {});
    api.minutes(session.id).then((r) => live && setMinutes(r.minutes)).catch(() => {});
    return () => { live = false; };
  }, [session.id]);
  const audio = blocks.find((b) => b.as === "audio");
  const pictures = blocks.find((b) => b.as === "gallery")?.images || [];
  useEffect(() => { if (audio && sound.current) sound.current.data = { title: session.title, type: "audio", blocks: [audio] }; }, [audio]); // eslint-disable-line react-hooks/exhaustive-deps
  const said = audio?.lines?.slice(0, 12) || [];
  return (
    <>
      {audio && <hoard-preview ref={sound} />}
      {minutes && (
        <div className="a-cuerpo">
          <h3>{T("Resumen", "Summary")}</h3>
          {minutes.summary.split("\n").filter(Boolean).map((line, i) => <p key={i}>{line}</p>)}
          {minutes.action_items.length > 0 && <h3>{T("Acuerdos", "Agreements")}</h3>}
          <ul>{minutes.action_items.map((item) => <li key={item.id} data-done={item.outcome || undefined}><span className="a-texto">{item.action}</span><span className="h-sub">{[speakerName(item.owner), fmtDue(item)].filter(Boolean).join(", ")}</span></li>)}</ul>
        </div>
      )}
      {pictures.length > 0 && <div className="a-fotos">{pictures.map((image) => <img key={image.src} src={image.src} alt={image.alt} title={image.alt} loading="lazy" />)}</div>}
      {!minutes && said.map((line, i) => <p key={i}><span className="h-sub num">{fmtClock(line.at)}</span> {line.who && <b>{line.who}</b>} {line.text}</p>)}
      {session.notes && <><h3>{T("Notas", "Notes")}</h3><p className="a-nota">{session.notes}</p></>}
    </>
  );
}

export default function Sesiones() {
  const { status, act } = useApp();
  const [rows, setRows] = useState(null);
  const [tags, setTags] = useState([]);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [tag, setTag] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [picked, setPicked] = useState(null);
  const [importing, setImporting] = useState(false);
  const [meeting, setMeeting] = useState(false);
  const [path, setPath] = useState("");
  const [over, setOver] = useState(false);
  const file = useRef(null);
  const meetingFiles = useRef(null);
  const body = useRef(null);

  const load = () => api.sessions({ q, kind, tag, from, to }).then((r) => setRows(r.sessions)).catch(() => setRows([]));
  useEffect(() => { load(); }, [q, kind, tag, from, to, status.sessions_total, status.queue_depth]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { api.tags().then((r) => setTags(r.tags)).catch(() => {}); }, [status.sessions_total]);
  // After an assistant turn the list is read again in place; the filters stay as they are.
  useTurnRefresh(() => { load(); api.tags().then((r) => setTags(r.tags)).catch(() => {}); });
  useEditorSnapshot(() => {
    const fields = changedFields({ q: "", kind: "", tag: "", from: "", to: "" }, { q, kind, tag, from, to });
    return { kind: "sessions-filter-form", object_id: null, dirty: Object.keys(fields).length > 0, fields };
  });

  const open = (id) => { window.location.hash = `#/sesiones/${id}`; };
  // Minutes written elsewhere: Baird's last meeting, a folder or a file. The same meeting again is a new version.
  const bring = async (work, message) => {
    setImporting(true);
    const result = await act(work, message);
    setImporting(false);
    if (result && result.session_id) open(result.session_id);
    return result;
  };
  const take = async (files) => {
    const chosen = Array.from(files || []);
    if (!chosen.length) return;
    if (chosen.some((f) => /\.(md|markdown|jsonl)$/i.test(f.name))) { await bring(() => api.importMeetingFiles(chosen)); return; }
    setImporting(true);
    for (const one of chosen) {
      const title = one.name.replace(/\.[^.]+$/, "");
      const result = WRITTEN.test(one.name)
        ? await act(async () => api.importTranscript({ text: await one.text(), title }), T(`«${title}» importada.`, `“${title}” imported.`))
        : await act(() => api.importFile(one, { kind: "other" }), T(`«${one.name}» importado; se transcribe ahora.`, `“${one.name}” imported; it is being transcribed.`));
      if (chosen.length === 1 && result && WRITTEN.test(one.name) && (result.session_id || result.id)) open(result.session_id || result.id);
    }
    setImporting(false);
    load();
  };
  const choose = (ref) => ref.current && ref.current.click();
  useActions([
    { id: "record", title: T("Grabar una reunión", "Record a meeting"), keywords: "grabar record", run: () => { window.location.hash = "#/grabar"; } },
    { id: "import", title: T("Importar audio o subtítulos", "Import audio or subtitles"), keywords: "importar srt mp3", run: () => choose(file) },
    { id: "baird", title: T("Traer la última reunión de Baird", "Bring Baird's last meeting"), keywords: "acta importar", run: () => bring(() => api.importMeeting({})) },
  ]);

  const filtered = q || kind || tag || from || to;
  const current = rows && (rows.find((r) => r.id === picked) || rows[0]);
  const move = (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (e.key === "Enter" && current && e.target === e.currentTarget) { open(current.id); return; }
    if (!step || !rows.length) return;
    e.preventDefault();
    const next = rows[Math.max(0, Math.min(rows.length - 1, rows.indexOf(current) + step))];
    setPicked(next.id);
    body.current?.querySelector(`[data-row="${next.id}"]`)?.scrollIntoView({ block: "nearest" });
  };
  const press = (row) => { if (window.matchMedia("(max-width:760px)").matches) open(row.id); else setPicked(row.id); };
  const drop = { onDragOver: (e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setOver(true); } }, onDragLeave: (e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(false); }, onDrop: (e) => { if (e.dataTransfer.files.length) { e.preventDefault(); setOver(false); take(e.dataTransfer.files); } } };

  return (
    <div className={`a-lista ${over ? "h-suelta" : ""}`} {...drop}>
      <header className="h-herr">
        <input type="search" className="h-campo a-busca" placeholder={T("Buscar en títulos y texto", "Search titles and text")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={T("Buscar", "Search")} />
        <select className="h-sel" value={kind} onChange={(e) => setKind(e.target.value)} aria-label={T("Tipo", "Kind")}>
          <option value="">{T("Todos los tipos", "All kinds")}</option>
          {Object.entries(KIND_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <select className="h-sel" value={tag} onChange={(e) => setTag(e.target.value)} aria-label={T("Etiqueta", "Tag")}>
          <option value="">{T("Todas las etiquetas", "All tags")}</option>
          {tags.map((t) => <option key={t.tag} value={t.tag}>{t.tag} ({t.count})</option>)}
        </select>
        <label className="a-dia">{T("Desde", "From")}<input className="h-campo" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="a-dia">{T("Hasta", "To")}<input className="h-campo" type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
        <span className="h-crece" />
        <input ref={file} type="file" multiple accept={`${SOUND},.srt,.vtt,.txt`} hidden onChange={(e) => { take(e.target.files); e.target.value = ""; }} />
        <button type="button" className="h-btn" disabled={importing} onClick={() => choose(file)}>{importing ? <span className="h-carga">{T("Importando", "Importing")}</span> : T("Importar", "Import")}</button>
        <button type="button" className="h-btn" aria-expanded={meeting} aria-pressed={meeting} onClick={() => setMeeting((value) => !value)} data-import-meeting="">{T("Importar acta", "Import minutes")}</button>
        <a href="#/grabar" className="h-btn h-btn-1">{T("Grabar", "Record")}</a>
      </header>
      {meeting && (
        <form className="h-herr a-traer" aria-label={T("Importar un acta", "Import minutes")} onSubmit={(e) => { e.preventDefault(); if (path.trim()) bring(() => api.importMeeting({ path: path.trim() })); }}>
          <button type="button" className="h-btn" disabled={importing} onClick={() => bring(() => api.importMeeting({}))} data-import-baird="">{T("Última reunión de Baird", "Baird's last meeting")}</button>
          <input ref={meetingFiles} type="file" multiple accept=".md,.markdown,.txt,.jsonl,.jpg,.png" hidden onChange={(e) => { const chosen = Array.from(e.target.files || []); e.target.value = ""; if (chosen.length) bring(() => api.importMeetingFiles(chosen)); }} />
          <button type="button" className="h-btn" disabled={importing} onClick={() => choose(meetingFiles)}>{T("Elegir archivos", "Choose files")}</button>
          <input className="h-campo h-crece" value={path} onChange={(e) => setPath(e.target.value)} placeholder={T("Carpeta de la reunión o acta .md de este equipo", "Folder of the meeting or .md minutes on this computer")} aria-label={T("Ruta de la reunión", "Path of the meeting")} />
          <button type="submit" className="h-btn" disabled={importing || !path.trim()}>{T("Traer", "Bring")}</button>
        </form>
      )}
      <div className="a-dos">
        <div className="h-rueda" ref={body} tabIndex={rows && rows.length ? 0 : -1} onKeyDown={move} aria-label={T("Sesiones", "Sessions")}>
          {rows === null ? <p className="h-vacio"><span className="h-carga">{T("Cargando", "Loading")}</span></p> : rows.length === 0 ? (
            <div className="h-vacio">
              <b>{filtered ? T("Nada con estos filtros", "Nothing with these filters") : T("Todavía no hay sesiones", "No sessions yet")}</b>
              {filtered ? <button type="button" className="h-btn" onClick={() => { setQ(""); setKind(""); setTag(""); setFrom(""); setTo(""); }}>{T("Quitar los filtros", "Clear the filters")}</button> : <span>{T("Graba una reunión o suelta aquí un audio o unos subtítulos.", "Record a meeting or drop audio or subtitles here.")}</span>}
            </div>
          ) : (
            <table className="h-tabla">
              <thead><tr><th>{T("Sesión", "Session")}</th><th className="a-c2">{T("Cuándo", "When")}</th><th className="h-num a-c3">{T("Duración", "Length")}</th><th className="h-num a-c4">{T("Acuerdos", "Agreements")}</th><th className="a-c5">{T("Proyecto", "Project")}</th></tr></thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id} data-row={s.id} aria-selected={current === s} onClick={() => press(s)} onDoubleClick={() => open(s.id)} data-hoard-thing={s.status === "done" ? uriOf(s.id) : undefined} data-hoard-type="audio" data-hoard-title={s.title}>
                    <td>
                      <a href={`#/sesiones/${s.id}`}>{s.title}</a>
                      {s.status !== "done" && <StatusChip status={s.status} />}
                      {s.kind !== "meeting" && <span className="h-ins">{KIND_LABEL[s.kind]}</span>}
                      {s.tags.map((t) => <span key={t} className="h-ins">{t}</span>)}
                      <span className="h-sub">{s.first_line}</span>
                    </td>
                    <td className="num a-c2">{fmtDateTime(s.started_at)}</td>
                    <td className="h-num num a-c3">{s.duration_s ? fmtDuration(s.duration_s) : ""}</td>
                    <td className="h-num num a-c4">{s.minutes_items ?? ""}</td>
                    <td className="a-c5">{s.project || ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        {current && (
          <aside className="a-lado">
            <div className="a-orden"><b className="h-crece h-corta">{current.title}</b><a className="h-btn h-btn-s" href={`#/sesiones/${current.id}`}>{T("Abrir", "Open")}</a></div>
            <div className="h-rueda a-vista">{current.status === "done" ? <Look key={`${current.id}${current.edited_at || ""}`} session={current} /> : <StatusChip status={current.status} />}</div>
          </aside>
        )}
      </div>
    </div>
  );
}
