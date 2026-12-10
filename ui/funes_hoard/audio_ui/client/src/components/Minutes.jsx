import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useTurnRefresh } from "../copilot.js";
import { fmtClock, fmtDateTime, SPEAKER_LABEL } from "../format.js";
import FamilyLinks from "./FamilyLinks.jsx";

const OWNER_LABEL = { yo: "Yo", otros: "Otros" };
const WHEN_FORMAT = { day: "numeric", month: "short", year: "numeric" };

function whenOf(item) {
  if (item.due_date) {
    const [y, m, d] = item.due_date.split("-").map(Number);
    const text = new Date(y, m - 1, d).toLocaleDateString("es-ES", { weekday: "short", ...WHEN_FORMAT });
    return item.due_text ? `${text} (${item.due_text})` : text;
  }
  return item.due_text || "";
}

const KNOWLEDGE = {
  off: { text: "La publicación en la memoria central está desactivada: Talos no envía esta acta.", chip: "No se envía", cls: "" },
  importer: { text: "Irá por el importador de la memoria central; Talos no la envía al momento.", chip: "Por el importador", cls: "chip-tag" },
  waiting: { text: "Se enviará a la memoria central en el próximo ciclo (modo «Envío inmediato»).", chip: "Por enviar", cls: "chip-warn" },
  sent: { text: "Enviada a la memoria central (resumen, decisiones y preguntas abiertas; nunca la transcripción).", chip: "Enviada", cls: "chip-ok" },
  queued: { text: "La memoria central no responde: el envío queda pendiente y se reintentará.", chip: "Pendiente de envío", cls: "chip-warn" },
  refused: { text: "La memoria central rechazó el acta.", chip: "Rechazada", cls: "chip-danger" },
};

export const SPHERE_LABEL = { personal: "Personal", work: "Trabajo", freelance: "Autónomo" };

/** Whether the final minutes left for Talos's central memory, and in which sphere and project. Hidden when Talos does
 * not answer (standalone use). */
function KnowledgeState({ sessionId, minutesAt }) {
  const [state, setState] = useState(null);
  useEffect(() => {
    let live = true;
    api.knowledgeMinutes(sessionId).then((s) => live && setState(s)).catch(() => live && setState(null));
    return () => { live = false; };
  }, [sessionId, minutesAt]);
  const info = state && KNOWLEDGE[state.state];
  if (!info) return null;
  const scope = state.scope;
  const where = scope ? `${SPHERE_LABEL[scope.sphere] || scope.sphere}${scope.project ? ` · ${scope.project}` : ""}` : "";
  // Mopple's importer still files every set of minutes it reads under the personal sphere
  const importerPersonal = state.reason === "importer_files_personal";
  return (
    <p className="help flex flex-wrap items-center gap-2" role="status" data-knowledge-state={state.state}>
      <span className={`chip ${info.cls}`}>{info.chip}</span>
      <span>{info.text}{state.reason && !importerPersonal ? ` (${state.reason})` : ""}</span>
      {where && <span className="chip chip-tag" data-knowledge-scope={scope.sphere}>{`Esfera: ${where}`}</span>}
      {importerPersonal && <span>Ojo: el importador de la memoria central aún archiva las actas en la esfera personal; con «Envío inmediato» va a la suya.</span>}
      {state.state === "off" && <a href="/static/knowledge.html" className="underline">Abrir Memoria central</a>}
    </p>
  );
}

const APP_LABEL = { kafka: "Plazo en Kafka", people: "Cita en People" };

/** Where a firm commitment was delivered (deadline and appointment) and the field to correct its day everywhere. */
function CommitmentSync({ sessionId, item, onDone, notify }) {
  const [due, setDue] = useState(item.due_date || "");
  const [saving, setSaving] = useState(false);
  useEffect(() => setDue(item.due_date || ""), [item.due_date]);
  const save = async () => {
    if (!due || due === item.due_date) return;
    setSaving(true);
    try {
      const result = await api.correctActionDue(sessionId, item.id, due);
      notify(result.sent && result.sent.state === "partial" ? "Fecha corregida en el acta; alguna app no respondió, vuelve a enviar." : "Fecha corregida en el acta, el plazo y la cita.");
      onDone();
    } catch (error) {
      notify(error.message);
    }
    setSaving(false);
  };
  const delivered = item.delivered || {};
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-[13px]" data-commitment-sync={item.id}>
      <label className="help" htmlFor={`due-${item.id}`}>Fecha</label>
      <input id={`due-${item.id}`} type="date" className="field field-sm w-auto" value={due} onChange={(e) => setDue(e.target.value)} />
      <button type="button" className="btn btn-sm" disabled={saving || !due || due === item.due_date} onClick={save}>Corregir fecha</button>
      {Object.keys(APP_LABEL).map((app) => {
        const info = delivered[app];
        if (!info) return <span key={app} className="chip">{APP_LABEL[app]}: sin enviar</span>;
        return <span key={app} className={`chip ${info.state === "done" ? "chip-ok" : "chip-warn"}`} title={info.uri || info.detail}
          data-delivered={app}>{APP_LABEL[app]}: {info.state === "done" ? `al día (${info.due})` : "pendiente"}</span>;
      })}
    </div>
  );
}

/** Meeting minutes of a finished session: summary, decisions, action items with evidence, open questions. */
export default function Minutes({ sessionId, sessionDone, onSeek, notify, onState, linksOff = false, focus = null }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const timer = useRef(null);
  const focused = useRef("");

  // The page shows what the other apps know about these minutes beside them; it needs to know when they are final.
  useEffect(() => { if (onState) onState(sessionDone ? state : null); }, [state, sessionDone]); // eslint-disable-line react-hooks/exhaustive-deps

  const load = useCallback(() => api.minutes(sessionId).then(setState).catch(() => setState(null)), [sessionId]);

  useEffect(() => {
    if (!sessionDone) return undefined;
    load();
    // The minutes of a meeting that just finished are written in the background: look again shortly.
    const later = [1500, 5000].map((ms) => setTimeout(load, ms));
    return () => later.forEach(clearTimeout);
  }, [sessionDone, load]);

  // After an assistant turn (it may have written or regenerated the minutes) read them again in place.
  useTurnRefresh(() => { if (sessionDone) load(); });

  useEffect(() => {
    clearInterval(timer.current);
    if (state && state.generating) timer.current = setInterval(load, 2000);
    return () => clearInterval(timer.current);
  }, [state && state.generating, load]); // eslint-disable-line react-hooks/exhaustive-deps

  // Arriving from a deadline or an appointment (…?accion=<id>): bring that action item into view once.
  const focusReady = !!(state && state.minutes && focus);
  useEffect(() => {
    if (!focusReady || focused.current === focus) return;
    const node = document.getElementById(`accion-${focus}`);
    if (node) {
      focused.current = focus;
      node.scrollIntoView({ block: "center" });
      node.focus({ preventScroll: true });
    }
  }, [focusReady, focus]);

  if (!sessionDone || !state) return null;
  const { minutes, generating, last, model } = state;

  const generate = async (regenerate) => {
    setBusy(true);
    try {
      setState(await api.makeMinutes(sessionId, { regenerate }));
    } catch (error) {
      notify(error.message);
    }
    setBusy(false);
  };
  const copy = async () => {
    try {
      const text = await api.minutesMarkdown(sessionId);
      await navigator.clipboard.writeText(text);
      notify("Acta copiada como Markdown.");
    } catch {
      notify("No se pudo copiar; usa el botón MD para descargarla.");
    }
  };

  const firm = minutes ? minutes.action_items.filter((item) => item.firm) : [];
  const sendCommitments = async () => {
    setSending(true);
    try {
      const result = await api.sendCommitments(sessionId);
      notify(result.state === "sent" ? `${result.commitments.length} compromisos al día en Kafka y People.`
        : result.state === "partial" ? "Alguna app no respondió; vuelve a enviar (no se duplica nada)." : "No hay compromisos con responsable y fecha.");
      await load();
    } catch (error) {
      notify(error.message);
    }
    setSending(false);
  };

  const noModel = !minutes && model && !model.available;
  const failure = last && ["error", "no_model"].includes(last.status) ? last : null;

  return (
    <section className="panel-white" aria-labelledby="minutes-title">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="minutes-title" className="text-[17px] font-semibold">Acta</h2>
        <div className="flex flex-wrap gap-2">
          {minutes && <button type="button" className="btn btn-sm" onClick={copy}>Copiar Markdown</button>}
          <button type="button" className="btn btn-sm btn-primary" disabled={busy || generating || noModel} onClick={() => generate(!!minutes)}>
            {generating ? "Escribiendo…" : minutes ? "Regenerar acta" : "Generar acta"}
          </button>
        </div>
      </div>
      {generating && <div className="banner banner-processing mb-3" role="status">Escribiendo el acta con el modelo local… puede tardar unos minutos en reuniones largas.</div>}
      {failure && !generating && (
        <div className="mb-3 rounded-md border p-3 text-[13px]" style={{ background: "var(--danger-bg)", color: "var(--danger-ink)", borderColor: "var(--danger-line)" }} role="alert">
          {failure.status === "no_model" ? "No hay ningún modelo de lenguaje disponible. " : "No se pudo escribir el acta. "}{failure.detail}
        </div>
      )}
      {!minutes && !generating && (
        <p className="help">
          {noModel
            ? `Todavía no hay acta y no hay modelo de lenguaje local disponible (${model.detail || "carga uno en Faustus u Ollama"}). No se inventa nada: cuando haya modelo podrás generarla.`
            : "Todavía no hay acta. El modelo local la escribe a partir de la transcripción y comprueba que cada compromiso cite palabras que de verdad se dijeron."}
        </p>
      )}
      {minutes && (
        // «Enlaces de la familia»: hoard:// URIs written in the minutes become links to their place (not for a private
        // session); the block is created again whenever the minutes change.
        <FamilyLinks version={`${minutes.created_at}|${minutes.summary}|${JSON.stringify([minutes.decisions, minutes.open_questions, minutes.action_items])}`}
          off={linksOff} lang="es" className="grid gap-4 text-[14px]">
          <div>
            <h3 className="label">Resumen</h3>
            <ul className="list-disc pl-5">{minutes.summary.split("\n").filter(Boolean).map((line, i) => <li key={i}>{line}</li>)}</ul>
          </div>
          {minutes.decisions.length > 0 && (
            <div>
              <h3 className="label">Decisiones</h3>
              <ul className="list-disc pl-5">{minutes.decisions.map((d, i) => <li key={i}>{d}</li>)}</ul>
            </div>
          )}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="label">Acciones y compromisos ({minutes.action_items.length})</h3>
              {firm.length > 0 && (
                <button type="button" className="btn btn-sm" disabled={sending} onClick={sendCommitments} data-send-commitments="">
                  {sending ? "Enviando…" : `Enviar ${firm.length} compromisos a Kafka y People`}
                </button>
              )}
            </div>
            {minutes.action_items.length === 0 ? (
              <p className="help">No se detectaron compromisos con cita en la transcripción.</p>
            ) : (
              <ul className="grid gap-2">
                {minutes.action_items.map((item, i) => (
                  <li key={item.id || i} id={item.id ? `accion-${item.id}` : undefined} tabIndex={-1} data-action-id={item.id}
                    aria-current={focus && item.id === focus ? "true" : undefined} className="rounded-md border p-3"
                    style={{ borderColor: focus && item.id === focus ? "var(--accent)" : "var(--line)", boxShadow: focus && item.id === focus ? "0 0 0 2px var(--accent)" : undefined }}>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="chip chip-tag">{OWNER_LABEL[item.owner] || item.owner || "¿quién?"}</span>
                      {item.counterpart && <span className="help">para {OWNER_LABEL[item.counterpart] || item.counterpart}</span>}
                      {whenOf(item) && <span className="chip chip-warn">{whenOf(item)}</span>}
                    </div>
                    <div className="mt-1 font-semibold">{item.action}</div>
                    <button type="button" className="mt-1 block w-full text-left help" onClick={() => onSeek && onSeek(item.evidence.start_s)} aria-label={`Escuchar desde ${fmtClock(item.evidence.start_s)}`}>
                      <span className="num font-semibold" style={{ color: "var(--accent)" }}>{fmtClock(item.evidence.start_s)} ▸</span>{" "}
                      {SPEAKER_LABEL[item.evidence.speaker] || item.evidence.speaker}: «{item.evidence.quote}»
                    </button>
                    {item.firm && <CommitmentSync sessionId={sessionId} item={item} onDone={load} notify={notify} />}
                  </li>
                ))}
              </ul>
            )}
          </div>
          {minutes.open_questions.length > 0 && (
            <div>
              <h3 className="label">Preguntas abiertas</h3>
              <ul className="list-disc pl-5">{minutes.open_questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
            </div>
          )}
          {minutes.participants.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="label mb-0 mr-1">Participantes</span>
              {minutes.participants.map((p) => <span key={p} className="chip chip-tag">{p}</span>)}
            </div>
          )}
          <p className="help">Escrita por {minutes.model || "el modelo local"} el {fmtDateTime(minutes.created_at)}. Cada compromiso lleva la cita literal de la transcripción: compruébala antes de fiarte.</p>
          <KnowledgeState sessionId={sessionId} minutesAt={minutes.created_at} />
        </FamilyLinks>
      )}
    </section>
  );
}
