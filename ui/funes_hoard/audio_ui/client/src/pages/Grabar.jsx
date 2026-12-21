import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { useEditorSnapshot } from "../copilot.js";
import { changedFields } from "../copilot-context.js";
import Talk from "../components/Talk.jsx";
import { fmtClock, KIND_LABEL } from "../format.js";
import { useLive } from "../live.js";
import { T, useActions } from "../say.js";

const Level = ({ label, value }) => <div className="a-nivel"><span>{label}</span><div className="h-prog" style={{ "--v": Math.min(1, value || 0) }} /></div>;

/** What is still to be done from the earlier meetings, at hand while the next one is recorded. */
function Pending({ project }) {
  const [items, setItems] = useState([]);
  const load = () => api.followUps(project).then((r) => setItems(r.items.slice(0, 40))).catch(() => setItems([]));
  useEffect(() => { load(); }, [project]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!items.length) return null;
  return (
    <section className="a-cuerpo">
      <h3>{T("Pendiente de otras reuniones", "Left from other meetings")} <span className="num">{items.length}</span></h3>
      <ul>
        {items.map((item) => (
          <li key={`${item.session_id}${item.id}`} className="a-acuerdo">
            <input type="checkbox" className="h-cas" checked={false} aria-label={T("Hecho", "Done")} onChange={() => api.resolve(item.session_id, item.id, true).then(load)} />
            <div>
              <div className="a-texto">{item.text}</div>
              <div className="a-quien">
                {item.owner && <span>{item.owner === "yo" ? T("Yo", "Me") : item.owner}</span>}
                {item.due_date && <span className="num">{item.due_date.split("-").reverse().join("/")}</span>}
                <a href={`#/sesiones/${item.session_id}${item.start_s != null ? `?t=${item.start_s}` : ""}`}>{item.title}</a>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Live({ rec, onStop }) {
  const { segments } = useLive(rec.session_id, true);
  return (
    <div className="a-graba">
      <section>
        <div className="a-tiempo num" role="timer">{fmtClock(rec.elapsed_s)}</div>
        <p><b>{rec.title}</b></p>
        {rec.tracks.includes("mic") && <Level label={T("Micrófono", "Microphone")} value={rec.levels.mic} />}
        {rec.tracks.includes("system") && <Level label={T("Sistema", "System")} value={rec.levels.system} />}
        <button type="button" className="h-btn h-btn-1 a-grande" onClick={onStop}>{T("Parar", "Stop")}</button>
        <div className="a-dato"><span>{T("Líneas", "Lines")}</span><span className="num">{rec.live_segments}</span></div>
        <div className="a-dato"><span>{T("Fragmentos", "Chunks")}</span><span className="num">{rec.chunks_sent}{rec.skipped_silent ? T(`, ${rec.skipped_silent} en silencio`, `, ${rec.skipped_silent} silent`) : ""}{rec.dropped ? T(`, ${rec.dropped} descartados`, `, ${rec.dropped} dropped`) : ""}</span></div>
        <div className="a-dato"><span>{T("Tipo", "Kind")}</span><span>{KIND_LABEL[rec.kind]}</span></div>
      </section>
      <div className="a-caja-texto">{segments.length ? <Talk segments={segments} follow /> : <div className="h-vacio"><span className="h-carga">{T("Escuchando", "Listening")}</span></div>}</div>
    </div>
  );
}

export default function Grabar() {
  const { status, act, stopRecording } = useApp();
  const s = status.settings;
  const hasSystem = status.devices.system.length > 0;
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState(s.default_kind);
  const [mic, setMic] = useState(s.default_source_mic);
  const [system, setSystem] = useState(s.default_source_system && hasSystem);
  const [language, setLanguage] = useState(s.default_language);
  const [starting, setStarting] = useState(false);
  useEffect(() => { setSystem((v) => v && hasSystem); }, [hasSystem]);
  // The new-recording form reports what differs from the defaults in Ajustes (status is refreshed by the app itself).
  useEditorSnapshot(() => {
    const fields = changedFields(
      { title: "", kind: s.default_kind, mic: s.default_source_mic, system: s.default_source_system && hasSystem, language: s.default_language },
      { title, kind, mic, system, language },
    );
    return { kind: "recording-form", object_id: null, dirty: Object.keys(fields).length > 0, fields };
  });

  const nameOf = (list) => (list.find((d) => d.default) || list[0] || {}).name;
  const canRecord = status.backend !== "none" && (mic || system);
  const start = async (e) => {
    e?.preventDefault();
    setStarting(true);
    const session = await act(() => api.start({ title, kind, sources: { mic, system }, language }));
    setStarting(false);
    if (session) setTitle("");
  };
  useActions([
    { id: "start", title: T("Empezar a grabar", "Start recording"), keywords: "grabar record", when: !status.recording && canRecord, run: () => start() },
    { id: "stop", title: T("Parar la grabación", "Stop the recording"), keywords: "parar stop", when: !!status.recording, run: stopRecording },
  ]);

  if (status.recording) return <Live rec={status.recording} onStop={stopRecording} />;
  return (
    <div className="a-graba">
      <form onSubmit={start}>
        <label className="h-dato"><span>{T("Título", "Title")}</span><input className="h-campo" value={title} onChange={(e) => setTitle(e.target.value)} placeholder={T("Reunión con", "Meeting with")} maxLength={200} /></label>
        <label className="h-dato"><span>{T("Tipo", "Kind")}</span>
          <select className="h-sel" value={kind} onChange={(e) => setKind(e.target.value)}>{Object.entries(KIND_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
        </label>
        <label className="h-dato"><span>{T("Idioma", "Language")}</span>
          <select className="h-sel" value={language} onChange={(e) => setLanguage(e.target.value)}><option value="auto">{T("Detectar", "Detect")}</option><option value="es">Español</option><option value="en">English</option></select>
        </label>
        <label className="a-fuente"><input type="checkbox" className="h-int" role="switch" checked={mic} onChange={(e) => setMic(e.target.checked)} /><span>{T("Micrófono", "Microphone")}</span><small>{nameOf(status.devices.mic) || T("No detectado", "Not detected")}</small></label>
        <label className="a-fuente"><input type="checkbox" className="h-int" role="switch" checked={system} disabled={!hasSystem} onChange={(e) => setSystem(e.target.checked)} /><span>{T("Sonido del sistema", "System sound")}</span><small>{nameOf(status.devices.system) || T("No disponible en este equipo", "Not available on this computer")}</small></label>
        <button type="submit" className="h-btn h-btn-1 a-grande" disabled={!canRecord || starting}>{starting ? T("Empezando", "Starting") : T("Grabar", "Record")}</button>
        {status.backend === "none" ? <p className="h-error">{status.backend_notes.join(". ") || T("No hay captura de audio", "There is no audio capture")}</p> : !mic && !system && <p className="h-error">{T("Elige al menos una fuente", "Choose at least one source")}</p>}
        <div className="a-dato" style={{ marginTop: 16 }}><span>{T("Modelo", "Model")}</span><span>{status.transcriber.model}, {status.transcriber.device}{status.transcriber.download !== "ready" && <> <a className="btn-link" href="#/ajustes">{T("Descargar", "Download")}</a></>}</span></div>
      </form>
      <div className="h-rueda"><Pending /></div>
    </div>
  );
}
