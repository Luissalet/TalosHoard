import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useTurnRefresh } from "../copilot.js";
import { fmtClock, fmtDateTime, fmtDue, speakerName, SPHERE_LABEL } from "../format.js";
import { LOCALE, T, useProposals } from "../say.js";
import FamilyLinks from "./FamilyLinks.jsx";

const KNOWLEDGE = {
  off: { text: T("No sale de Talos", "Stays in Talos"), cls: "" },
  importer: { text: T("La recogerá el importador", "The importer will pick it up"), cls: "" },
  waiting: { text: T("Por enviar", "To be sent"), cls: "h-ins-on" },
  sent: { text: T("Enviada", "Sent"), cls: "h-ins-ok" },
  queued: { text: T("Pendiente, no responde", "Waiting, no answer"), cls: "h-ins-on" },
  refused: { text: T("Rechazada", "Refused"), cls: "h-ins-x" },
};
const APPS = { kafka: T("Plazo en Kafka", "Deadline in Kafka"), people: T("Cita en People", "Appointment in People") };
const FIELD = { due_date: T("fecha", "date"), owner: T("responsable", "owner"), counterpart: T("para quién", "for whom"), action: T("texto", "text"), summary: T("resumen", "summary"), decisions: T("decisiones", "decisions"), open_questions: T("preguntas", "questions") };
const REASON = { generated: T("Escrita por el modelo", "Written by the model"), imported: T("Importada", "Imported"), corrected: T("Corregida a mano", "Corrected by hand"), previous: T("Primera versión", "First version"), restored: T("Recuperada", "Restored") };
const day = (iso) => (iso ? iso.split("-").reverse().join("-") : T("sin fecha", "no date"));
const nobody = T("nadie", "nobody");

/** Whether the final minutes left for the central memory, and in which sphere and project. Hidden when Talos does not answer. */
function KnowledgeState({ sessionId, minutesAt }) {
  const [state, setState] = useState(null);
  useEffect(() => {
    let live = true;
    api.knowledgeMinutes(sessionId).then((s) => live && setState(s)).catch(() => live && setState(null));
    return () => { live = false; };
  }, [sessionId, minutesAt]);
  const info = state && KNOWLEDGE[state.state];
  if (!info) return null;
  const { scope } = state;
  const where = scope ? [SPHERE_LABEL[scope.sphere] || scope.sphere, scope.project].filter(Boolean).join(", ") : "";
  return (
    <div className="a-dato" role="status" data-knowledge-state={state.state}>
      <span>{T("Memoria central", "Central memory")}</span>
      <span><a href="/static/knowledge.html" className={`h-ins ${info.cls}`} title={state.reason || undefined}>{info.text}</a>{where && <span data-knowledge-scope={scope.sphere}> {where}</span>}</span>
    </div>
  );
}

/** A readable link to a record of another app; the shared script resolves and opens it where it lives. */
function Record({ uri, children, className }) {
  const [address, locator] = uri.split("#");
  return <a href={address} className={className} data-hoard-uri={address} data-hoard-locator={locator || undefined}>{children}</a>;
}

/** The pictures of a moment, kept from the meeting's shared screen. */
function Pictures({ sessionId, frames }) {
  if (!frames || !frames.length) return null;
  return (
    <span className="a-fotos" data-minute-pictures="">
      {frames.map((frame) => (
        <a key={frame} href={api.frameUrl(sessionId, frame)} target="_blank" rel="noreferrer" aria-label={T(`Ver la pantalla de ese momento (${frame})`, `See the screen at that moment (${frame})`)}>
          <img src={api.frameUrl(sessionId, frame)} alt="" loading="lazy" />
        </a>
      ))}
    </span>
  );
}

const Clock = ({ at, onSeek }) => (at == null ? null : <button type="button" className="a-hora num" onClick={(e) => { e.stopPropagation(); onSeek(at); }} aria-label={T(`Ir al ${fmtClock(at)}`, `Go to ${fmtClock(at)}`)}>{fmtClock(at)}</button>);

/** A text that is corrected where it is: a double click (or Enter) opens it, Enter saves, an empty one goes away. */
function Words({ value, path, lines = false, onSave, label, children }) {
  const [draft, setDraft] = useState(null);
  const box = useRef(null);
  useEffect(() => { const el = box.current; if (el) { el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; } }, [draft]);
  if (draft !== null) {
    const done = (save) => { if (save && draft.trim() !== value.trim()) onSave(draft.trim()); setDraft(null); };
    return (
      <textarea ref={box} className="h-campo" autoFocus rows={1} value={draft} aria-label={label} onChange={(e) => setDraft(e.target.value)} onBlur={() => done(true)}
        onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") { setDraft(null); } else if (e.key === "Enter" && !e.shiftKey && !lines) { e.preventDefault(); done(true); } }} />
    );
  }
  return (
    <div className="a-texto" data-proposal-path={path} tabIndex={0} role="textbox" aria-readonly="true" aria-label={label} title={T("Doble clic para corregir", "Double click to correct")}
      onDoubleClick={() => setDraft(value)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === "F2") { e.preventDefault(); setDraft(value); } }}>
      {children || value}
    </div>
  );
}

/** One more line at the end of a list. */
function Add({ label, onAdd }) {
  const [draft, setDraft] = useState("");
  return (
    <form className="a-suma" onSubmit={(e) => { e.preventDefault(); if (draft.trim()) { onAdd(draft.trim()); setDraft(""); } }}>
      <input value={draft} maxLength={300} placeholder={label} aria-label={label} onChange={(e) => setDraft(e.target.value)} />
    </form>
  );
}

/** One agreement: done or not, who and when, corrected in place; its deadline and its appointment follow. */
function Agreement({ sessionId, item, focus, onChange, onSeek, moments }) {
  const [owner, setOwner] = useState(speakerName(item.owner));
  useEffect(() => setOwner(speakerName(item.owner)), [item.owner]);
  const delivered = item.delivered || {};
  const evidence = item.evidence || {};
  const said = !evidence.from_minutes && evidence.quote;
  const front = said && (moments?.windows || []).find((w) => w.frame && evidence.start_s >= w.at && evidence.start_s < w.to);
  const place = `actions/${item.id}`;
  const correct = (patch) => onChange(() => api.correctAction(sessionId, item.id, patch), patch);
  const saveOwner = () => { if (owner.trim() !== speakerName(item.owner)) correct({ owner: owner.trim() }); };
  return (
    <li id={`accion-${item.id}`} tabIndex={-1} data-action-id={item.id} data-proposal-path={place} className="a-acuerdo" data-done={item.outcome || undefined} aria-current={focus ? "true" : undefined}>
      <input type="checkbox" className="h-cas" checked={!!item.outcome} aria-label={T("Hecho", "Done")} onChange={(e) => { const resolved = e.target.checked; onChange(() => api.resolve(sessionId, item.id, resolved)); }} />
      <div>
        <Words value={item.action} path={`${place}/action`} label={T("Texto del acuerdo", "Text of the agreement")} onSave={(v) => v && correct({ action: v })} />
        <div className="a-quien" data-commitment-sync={item.id}>
          <input className="a-en" list={`people-${sessionId}`} maxLength={80} value={owner} placeholder={T("¿Quién?", "Who?")} aria-label={T("Responsable", "Owner")} data-proposal-path={`${place}/owner`}
            size={Math.max(6, owner.length + 1)} onChange={(e) => setOwner(e.target.value)} onBlur={saveOwner} onKeyDown={(e) => { if (e.key === "Enter") e.target.blur(); }} />
          {item.counterpart && <span data-proposal-path={`${place}/counterpart`}>{T("para", "for")} {speakerName(item.counterpart)}</span>}
          <label className="a-fecha" data-proposal-path={`${place}/due`} data-vacia={item.due_date ? undefined : ""}>
            <span>{fmtDue(item) || T("Poner fecha", "Set a date")}</span>
            <input type="date" value={item.due_date || ""} aria-label={T("Fecha", "Date")} onChange={(e) => correct({ due: e.target.value })} onClick={(e) => e.target.showPicker?.()} />
          </label>
          {Object.entries(delivered).map(([app, info]) => {
            const text = info.state === "withdrawn" ? T("cancelado", "cancelled") : info.state === "done" ? "" : T("pendiente", "pending");
            const label = `${APPS[app] || app}${text ? `, ${text}` : ""}`;
            return <span key={app} className={`h-ins ${info.state === "done" ? "h-ins-ok" : "h-ins-on"}`} data-delivered={app}>{info.uri ? <Record uri={info.uri}>{label}</Record> : label}</span>;
          })}
        </div>
        {said ? (
          <button type="button" className="a-cita" onClick={() => onSeek(evidence.start_s, true)} aria-label={T(`Escuchar la frase, ${fmtClock(evidence.start_s)}`, `Hear the sentence, ${fmtClock(evidence.start_s)}`)}>
            {front && <img src={api.screenUrl(sessionId, front.frame, true)} alt={front.title} title={front.title} loading="lazy" />}
            <span><b className="num">{fmtClock(evidence.start_s)}</b> {speakerName(evidence.speaker)}: «{evidence.quote}»</span>
          </button>
        ) : null}
        <Pictures sessionId={sessionId} frames={evidence.frames} />
        {item.corrected && (
          <small data-corrected="">{T("Antes", "Before")}: {Object.entries(item.corrected).map(([field, change]) => `${FIELD[field] || field} «${field === "due_date" ? day(change.from) : speakerName(change.from) || nobody}»`).join(", ")}</small>
        )}
      </div>
      <button type="button" className="h-btn h-btn-0 h-btn-i h-btn-s a-quita" aria-label={T("Quitar este acuerdo", "Remove this agreement")} onClick={() => onChange(() => api.editMinutes(sessionId, { actions: [{ id: item.id, remove: true }] }), null, item)}>
        <svg className="h-ic" viewBox="0 0 16 16"><path d="M4 4l8 8M12 4l-8 8" /></svg>
      </button>
    </li>
  );
}

/** Every version of the minutes: what each one changed, its text and the document it was filed as. */
function Versions({ sessionId, minutes, onDone, notify }) {
  const [text, setText] = useState(null);
  const [filing, setFiling] = useState(false);
  const revisions = minutes.revisions || [];
  const filed = minutes.archive;
  const current = filed && filed.revision === minutes.revision;
  const show = async (revision) => {
    if (text && text.revision === revision) { setText(null); return; }
    try { setText({ revision, body: await api.minutesRevision(sessionId, revision) }); } catch (error) { notify(error.message); }
  };
  const file = async () => {
    setFiling(true);
    try {
      const result = await api.archiveMinutes(sessionId);
      notify(result.existing ? T("Esta versión ya estaba archivada.", "This version was already filed.") : T(`Versión ${result.revision} archivada en Kafka.`, `Version ${result.revision} filed in Kafka.`));
      onDone();
    } catch (error) { notify(error.message); }
    setFiling(false);
  };
  const value = (change, side) => (change.field === "due_date" ? day(change[side]) : change[side] || nobody);
  const describe = (change) => change.kind === "section" ? T(`Cambian ${FIELD[change.field] || change.field}`, `Changes in ${FIELD[change.field] || change.field}`)
    : change.kind === "added" ? `${T("Nuevo", "New")}: ${change.text}` : change.kind === "removed" ? `${T("Retirado", "Removed")}: ${change.text}`
      : `${change.text}: ${FIELD[change.field]} «${value(change, "from")}» → «${value(change, "to")}»`;
  return (
    <details data-minutes-versions="">
      <summary>{T("Versiones", "Versions")} <span className="num">{Math.max(1, revisions.length)}</span></summary>
      <div className="a-versiones">
        <div>
          <button type="button" className="h-btn h-btn-s" disabled={filing || current} onClick={file} data-archive-minutes="">
            {filing ? T("Archivando", "Filing") : current ? T("Archivada en Kafka", "Filed in Kafka") : filed ? T("Archivar la nueva versión en Kafka", "File the new version in Kafka") : T("Archivar en Kafka", "File in Kafka")}
          </button>
          {filed && <Record uri={filed.dossier} className="h-btn h-btn-0 h-btn-s">{T("Abrir el expediente", "Open the dossier")}</Record>}
        </div>
        {revisions.map((row) => (
          <section key={row.revision}>
            <div>
              <b className="num">{row.revision}</b><span>{REASON[row.reason] || row.reason}, {fmtDateTime(row.created_at)}</span>
              {row.archived && <Record uri={row.archived.document}>{T("Documento", "Document")}</Record>}
              <button type="button" className="h-btn h-btn-0 h-btn-s" onClick={() => show(row.revision)}>{text && text.revision === row.revision ? T("Ocultar", "Hide") : T("Ver", "See")}</button>
            </div>
            {row.changes.length > 0 && <ul>{row.changes.map((change, i) => <li key={i}>{describe(change)}</li>)}</ul>}
            {text && text.revision === row.revision && <pre>{text.body}</pre>}
          </section>
        ))}
      </div>
    </details>
  );
}

/** The minutes read and changed in one place: summary, decisions, agreements with what was said, open questions. */
export default function Minutes({ sessionId, sessionDone, onSeek, onShow, notify, onState, handle, moments, linksOff = false, focus = null }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const timer = useRef(null);
  const focused = useRef("");
  const root = useRef(null);
  const uri = `hoard://talos/minutes/${sessionId}`;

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
  useProposals(root, uri, load, !!state && sessionDone);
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
    if (!node) return;
    focused.current = focus;
    node.scrollIntoView({ block: "center" });
    node.focus({ preventScroll: true });
    // The sentence of the agreement too: its line of the transcript and its second, ready to play.
    const item = state.minutes.action_items.find((entry) => entry.id === focus);
    if (item && onShow && !item.evidence.from_minutes) onShow(item.evidence.start_s);
  }, [focusReady, focus]); // eslint-disable-line react-hooks/exhaustive-deps

  const { minutes, generating, last, model } = state || {};
  const say = (error) => notify(error.message);
  const generate = async () => {
    setBusy(true);
    try {
      setState(await api.makeMinutes(sessionId, minutes ? { regenerate: true, propose: true } : {}));
      if (minutes) notify(T("Al terminar, los cambios quedan marcados para que elijas.", "When it ends, the changes are marked for you to choose."));
    } catch (error) { say(error); }
    setBusy(false);
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(await api.minutesMarkdown(sessionId));
      notify(T("Acta copiada.", "Minutes copied."));
    } catch { notify(T("No se pudo copiar; descárgala con MD.", "It could not be copied; download it with MD.")); }
  };
  const send = async () => {
    setSending(true);
    try {
      const result = await api.sendCommitments(sessionId);
      notify(result.state === "sent" ? T(`${result.commitments.length} compromisos al día en Kafka y People${result.withdrawn.length ? `; ${result.withdrawn.length} cancelados` : ""}.`, `${result.commitments.length} commitments up to date in Kafka and People${result.withdrawn.length ? `; ${result.withdrawn.length} cancelled` : ""}.`)
        : result.state === "partial" ? T("Alguna app no respondió; vuelve a enviar.", "Some app did not answer; send again.") : T("No hay compromisos con responsable y fecha.", "There are no commitments with owner and date."));
      await load();
    } catch (error) { say(error); }
    setSending(false);
  };
  if (handle) handle.current = { generate, copy, send, has: !!minutes, can: !!state && !generating && !(model && !model.available) };

  if (!sessionDone || !state) return null;

  const edit = (patch) => change(() => api.editMinutes(sessionId, patch));
  async function change(work, patch, removed) {
    try {
      const result = await work();
      const sent = (patch && result && result.sent) || {};
      const touched = (sent.commitments || []).length || (sent.withdrawn || []).length;
      if (sent.state === "partial") notify(T("Corregido; alguna app no respondió, vuelve a enviar.", "Corrected; some app did not answer, send again."));
      else if (touched) notify(T("Corregido aquí, en el plazo y en la cita.", "Corrected here, in the deadline and in the appointment."));
      await load();
      if (removed) notify(T("Acuerdo quitado.", "Agreement removed."), [{ title: T("Deshacer", "Undo"), run: () => edit({ actions: [{ action: removed.action, owner: removed.owner, counterpart: removed.counterpart, due: removed.due_date || "", quote: removed.evidence?.quote || "" }] }) }]);
    } catch (error) { say(error); load(); }
  }

  const noModel = model && !model.available;
  const failure = last && ["error", "no_model"].includes(last.status) ? last : null;
  const firm = minutes ? minutes.action_items.filter((item) => item.firm) : [];
  const gone = (minutes && minutes.withdrawn) || [];
  const acta = (minutes && minutes.stats && minutes.stats.acta) || {};
  const said = new Map((acta.decisions || []).map((d) => [d.text, d]));
  const without = (list, i) => list.filter((_, at) => at !== i);
  const withAt = (list, i, value) => (value ? list.map((x, at) => (at === i ? value : x)) : without(list, i));
  const waiting = firm.filter((i) => !i.delivered || Object.keys(i.delivered).length < 2 || Object.values(i.delivered).some((d) => d.state === "pending")).length;

  return (
    <section ref={root} className="a-acta" aria-label={T("Acta", "Minutes")} data-proposal-uri={uri}>
      <hoard-proposal brief="" uri={uri} />
      <div className="a-orden">
        <button type="button" className={`h-btn h-btn-s ${minutes ? "" : "h-btn-1"}`} disabled={busy || generating || noModel} onClick={generate} title={noModel ? model.detail : undefined}>
          {generating ? <span className="h-carga">{T("Escribiendo", "Writing")}</span> : minutes ? T("Volver a escribir", "Write again") : T("Escribir el acta", "Write the minutes")}
        </button>
        {minutes && <button type="button" className="h-btn h-btn-0 h-btn-s" onClick={copy}>{T("Copiar", "Copy")}</button>}
        <span className="h-crece" />
        {(firm.length > 0 || gone.length > 0) && (
          <button type="button" className="h-btn h-btn-s" disabled={sending} onClick={send} data-send-commitments="" title={T("Plazos en Kafka y citas en People", "Deadlines in Kafka and appointments in People")}>
            {sending ? T("Enviando", "Sending") : waiting ? T(`Enviar ${firm.length} a Kafka y People`, `Send ${firm.length} to Kafka and People`) : T("Volver a enviar", "Send again")}
          </button>
        )}
      </div>
      {failure && !generating && <p className="h-error" role="alert">{failure.status === "no_model" ? T("No hay ningún modelo de lenguaje disponible. ", "No language model is available. ") : T("No se pudo escribir el acta. ", "The minutes could not be written. ")}{failure.detail}</p>}
      {!minutes && !generating && <div className="h-vacio"><b>{T("Sin acta", "No minutes")}</b>{noModel ? <span>{T("No hay modelo de lenguaje disponible", "No language model is available")}{model.detail ? `: ${model.detail}` : ""}</span> : null}</div>}
      {minutes && (
        <>
          <datalist id={`people-${sessionId}`}><option value="Yo" />{minutes.participants.map((p) => <option key={p} value={p} />)}</datalist>
          {/* hoard:// addresses written in the minutes become links (not in a private session); the block is made again when they change. */}
          <FamilyLinks version={`${minutes.revision}|${minutes.summary}|${JSON.stringify([minutes.decisions, minutes.open_questions, minutes.action_items, minutes.archive, minutes.question_follow])}`} off={linksOff} className="a-cuerpo">
            <h3>{T("Resumen", "Summary")}</h3>
            <Words lines value={minutes.summary} path="summary" label={T("Resumen, una idea por línea", "Summary, one idea per line")} onSave={(v) => edit({ summary: v.split("\n").filter((x) => x.trim()) })}>
              {minutes.summary.split("\n").filter(Boolean).map((line, i) => <p key={i}>{line}</p>)}
            </Words>

            <h3>{T("Decisiones", "Decisions")}</h3>
            <ul data-proposal-path="decisions">
              {minutes.decisions.map((d, i) => (
                <li key={minutes.decision_ids[i]} data-proposal-path={`decisions/${minutes.decision_ids[i]}`}>
                  <Words value={d} path={`decisions/${minutes.decision_ids[i]}/text`} label={T("Decisión", "Decision")} onSave={(v) => edit({ decisions: withAt(minutes.decisions, i, v) })} />
                  {said.get(d) && <Clock at={said.get(d).start_s} onSeek={onSeek} />}
                  {said.get(d) && <Pictures sessionId={sessionId} frames={said.get(d).frames} />}
                </li>
              ))}
              <Add label={T("Añadir una decisión", "Add a decision")} onAdd={(v) => edit({ decisions: [...minutes.decisions, v] })} />
            </ul>

            <h3>{T("Acuerdos", "Agreements")} <span className="num">{minutes.action_items.length || ""}</span></h3>
            {gone.length > 0 && <p className="h-sub" role="status" data-withdrawn="">{T(`Al enviar se cancelan el plazo y la cita de ${gone.map((i) => `«${i.text}»`).join(", ")}`, `Sending cancels the deadline and appointment of ${gone.map((i) => `“${i.text}”`).join(", ")}`)}</p>}
            <ul data-proposal-path="actions">
              {minutes.action_items.map((item) => <Agreement key={item.id} sessionId={sessionId} item={item} focus={item.id === focus} moments={moments} onSeek={onSeek} onChange={change} />)}
              <Add label={T("Añadir un acuerdo", "Add an agreement")} onAdd={(v) => edit({ actions: [{ action: v }] })} />
            </ul>

            {(acta.rectifications || []).length > 0 && (
              <div data-rectifications="">
                <h3>{T("Propuestas y rectificaciones", "Proposals and corrections")}</h3>
                <ul>{acta.rectifications.map((r, i) => <li key={i}><div className="a-texto">{r.text}</div><Clock at={r.start_s} onSeek={onSeek} /><Pictures sessionId={sessionId} frames={r.frames} /></li>)}</ul>
              </div>
            )}
            {(acta.marks || []).length > 0 && (
              <div>
                <h3>{T("Momentos marcados", "Marked moments")}</h3>
                <ul>{acta.marks.map((m, i) => <li key={i}><div className="a-texto">{m.text}</div><Clock at={m.start_s} onSeek={onSeek} /><Pictures sessionId={sessionId} frames={m.frames} /></li>)}</ul>
              </div>
            )}

            <h3>{T("Por resolver", "Open questions")}</h3>
            <ul data-proposal-path="questions">
              {minutes.open_questions.map((q, i) => {
                const follow = minutes.question_follow[i];
                return (
                  <li key={minutes.question_ids[i]} data-proposal-path={`questions/${minutes.question_ids[i]}`} className="a-acuerdo" data-done={follow.outcome || undefined}>
                    <input type="checkbox" className="h-cas" checked={!!follow.outcome} aria-label={T("Resuelta", "Answered")} onChange={(e) => { const resolved = e.target.checked; change(() => api.resolve(sessionId, follow.id, resolved)); }} />
                    <Words value={q} path={`questions/${minutes.question_ids[i]}/text`} label={T("Pregunta", "Question")} onSave={(v) => edit({ open_questions: withAt(minutes.open_questions, i, v) })} />
                  </li>
                );
              })}
              <Add label={T("Añadir una pregunta", "Add a question")} onAdd={(v) => edit({ open_questions: [...minutes.open_questions, v] })} />
            </ul>

            {(acta.missing || []).length > 0 && <><h3>{T("Tramos que faltan", "Missing parts")}</h3><ul>{acta.missing.map((line, i) => <li key={i}>{line}</li>)}</ul></>}
            <div className="a-dato"><span>{T("Asistentes", "Attendees")}</span>
              <Words value={minutes.participants.join(", ")} path="participants" label={T("Asistentes, separados por comas", "Attendees, separated by commas")} onSave={(v) => edit({ participants: v.split(",").map((x) => x.trim()).filter(Boolean) })}>
                {minutes.participants.join(", ") || T("Sin apuntar", "Not noted")}
              </Words>
            </div>
            <div className="a-dato"><span>{acta.source ? T("Importada", "Imported") : T("Escrita", "Written")}</span><span>{new Date(minutes.created_at * 1000).toLocaleString(LOCALE, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}{!acta.source && minutes.model ? `, ${minutes.model}` : ""}</span></div>
            <KnowledgeState sessionId={sessionId} minutesAt={minutes.created_at} />
            <Versions sessionId={sessionId} minutes={minutes} onDone={load} notify={notify} />
          </FamilyLinks>
        </>
      )}
    </section>
  );
}
