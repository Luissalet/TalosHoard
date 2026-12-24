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
  return (
    <p className="help flex flex-wrap items-center gap-2" role="status" data-knowledge-state={state.state}>
      <span className={`chip ${info.cls}`}>{info.chip}</span>
      <span>{info.text}{state.reason ? ` (${state.reason})` : ""}</span>
      {where && <span className="chip chip-tag" data-knowledge-scope={scope.sphere}>{`Esfera: ${where}`}</span>}
      {state.state === "off" && <a href="/static/knowledge.html" className="underline">Abrir Memoria central</a>}
    </p>
  );
}

const APP_LABEL = { kafka: "Plazo en Kafka", people: "Cita en People" };
const FIELD_LABEL = { due_date: "fecha", owner: "responsable", counterpart: "para quién", action: "texto", summary: "resumen", decisions: "decisiones", open_questions: "preguntas" };
const REASON_LABEL = { generated: "Escrita por el modelo", imported: "Importada", corrected: "Corregida a mano", previous: "Primera versión", restored: "Recuperada" };
const day = (iso) => (iso ? iso.split("-").reverse().join("-") : "sin fecha");

/** A readable link to a record of another app; the shared script resolves and opens it where it lives. */
function Record({ uri, children, className }) {
  const [address, locator] = uri.split("#");
  return <a href={address} className={className} data-hoard-uri={address} data-hoard-locator={locator || undefined}>{children}</a>;
}

/** The pictures of a moment, kept from the meeting's shared screen. */
function Pictures({ sessionId, frames }) {
  if (!frames || !frames.length) return null;
  return (
    <span className="mt-2 flex flex-wrap gap-2" data-minute-pictures="">
      {frames.map((frame) => (
        <a key={frame} href={api.frameUrl(sessionId, frame)} target="_blank" rel="noreferrer" aria-label={`Ver la pantalla de ese momento (${frame})`}>
          <img src={api.frameUrl(sessionId, frame)} alt={`Pantalla en ese momento (${frame})`} loading="lazy"
            className="rounded border" style={{ maxHeight: 96, maxWidth: "100%", borderColor: "var(--line)" }} />
        </a>
      ))}
    </span>
  );
}

/** Who, when and what of one agreement, corrected in place: its deadline and its appointment follow. */
function Agreement({ sessionId, item, onDone, notify }) {
  const [owner, setOwner] = useState(item.owner || "");
  const [due, setDue] = useState(item.due_date || "");
  const [whom, setWhom] = useState(item.counterpart || "");
  const [words, setWords] = useState(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => { setOwner(item.owner || ""); setDue(item.due_date || ""); setWhom(item.counterpart || ""); setWords(null); }, [item.owner, item.due_date, item.counterpart, item.action]);
  const patch = {};
  if (owner.trim() !== (item.owner || "")) patch.owner = owner.trim();
  if (due !== (item.due_date || "")) patch.due = due;
  if (whom.trim() !== (item.counterpart || "")) patch.counterpart = whom.trim();
  if (words !== null && words.trim() && words.trim() !== item.action) patch.action = words.trim();
  const dirty = Object.keys(patch).length > 0;
  const save = async (event) => {
    event.preventDefault();
    if (!dirty) return;
    setSaving(true);
    try {
      const result = await api.correctAction(sessionId, item.id, patch);
      const sent = result.sent || {};
      const touched = (sent.commitments || []).length || (sent.withdrawn || []).length;
      notify(sent.state === "partial" ? "Corregido en el acta; alguna app no respondió, vuelve a enviar."
        : touched ? "Corregido en el acta, el plazo y la cita." : "Corregido en el acta.");
      onDone();
    } catch (error) {
      notify(error.message);
    }
    setSaving(false);
  };
  const delivered = item.delivered || {};
  const sentAnywhere = Object.keys(delivered).length > 0;
  return (
    <form className="mt-2 grid gap-2 text-[13px]" onSubmit={save} data-commitment-sync={item.id}>
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1" htmlFor={`owner-${item.id}`}><span className="help">Responsable</span>
          <input id={`owner-${item.id}`} className="field field-sm" style={{ width: 150 }} list={`people-${sessionId}`} placeholder="yo o un nombre" maxLength={80}
            value={owner} onChange={(e) => setOwner(e.target.value)} />
        </label>
        <label className="grid gap-1" htmlFor={`whom-${item.id}`}><span className="help">Para quién</span>
          <input id={`whom-${item.id}`} className="field field-sm" style={{ width: 150 }} list={`people-${sessionId}`} maxLength={80} value={whom} onChange={(e) => setWhom(e.target.value)} />
        </label>
        <label className="grid gap-1" htmlFor={`due-${item.id}`}><span className="help">Fecha</span>
          <input id={`due-${item.id}`} type="date" className="field field-sm w-auto" value={due} onChange={(e) => setDue(e.target.value)} />
        </label>
        {words === null && <button type="button" className="btn btn-sm" onClick={() => setWords(item.action)}>Editar texto</button>}
        <button type="submit" className="btn btn-sm btn-primary" disabled={saving || !dirty} data-correct-action="">{saving ? "Guardando…" : "Guardar corrección"}</button>
      </div>
      {words !== null && <textarea className="field" rows={2} maxLength={300} value={words} onChange={(e) => setWords(e.target.value)} aria-label="Texto del acuerdo" />}
      {item.corrected && (
        <p className="help" data-corrected="">
          {Object.entries(item.corrected).map(([field, change]) => `${FIELD_LABEL[field] || field}: antes «${field === "due_date" ? day(change.from) : change.from || "nadie"}»`).join(" · ")}
        </p>
      )}
      {(item.firm || sentAnywhere) && (
        <div className="flex flex-wrap items-center gap-2">
          {Object.keys(APP_LABEL).map((app) => {
            const info = delivered[app];
            if (!info) return <span key={app} className="chip">{APP_LABEL[app]}: sin enviar</span>;
            const text = `${APP_LABEL[app]}: ${info.state === "done" ? `al día (${day(info.due)})` : info.state === "withdrawn" ? "cancelado" : "pendiente"}`;
            return (
              <span key={app} className={`chip ${info.state === "done" ? "chip-ok" : "chip-warn"}`} data-delivered={app}>
                {info.uri ? <Record uri={info.uri}>{text} ↗</Record> : text}
              </span>
            );
          })}
        </div>
      )}
    </form>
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
    try {
      setText({ revision, body: await api.minutesRevision(sessionId, revision) });
    } catch (error) {
      notify(error.message);
    }
  };
  const file = async () => {
    setFiling(true);
    try {
      const result = await api.archiveMinutes(sessionId);
      notify(result.existing ? "Esta versión ya estaba archivada." : `Versión ${result.revision} archivada en su expediente de Kafka.`);
      onDone();
    } catch (error) {
      notify(error.message);
    }
    setFiling(false);
  };
  const describe = (change) => change.kind === "section" ? `Cambian ${FIELD_LABEL[change.field] || change.field}`
    : change.kind === "added" ? `Nuevo: ${change.text}` : change.kind === "removed" ? `Retirado: ${change.text}`
      : `${change.text}: ${FIELD_LABEL[change.field]} de «${change.field === "due_date" ? day(change.from) : change.from || "nadie"}» a «${change.field === "due_date" ? day(change.to) : change.to || "nadie"}»`;
  return (
    <details data-minutes-versions="">
      <summary className="label cursor-pointer">Versiones del acta ({Math.max(1, revisions.length)})</summary>
      <div className="mt-2 grid gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn btn-sm" disabled={filing || current} onClick={file} data-archive-minutes="">
            {filing ? "Archivando…" : current ? "Versión actual archivada en Kafka" : filed ? "Archivar la nueva versión en Kafka" : "Archivar en un expediente de Kafka"}
          </button>
          {filed && <Record uri={filed.dossier} className="btn-link text-[13px]">Abrir el expediente ↗</Record>}
        </div>
        <ol className="grid gap-2">
          {revisions.map((row) => (
            <li key={row.revision} className="rounded-md border p-2 text-[13px]" style={{ borderColor: "var(--line)" }}>
              <div className="flex flex-wrap items-center gap-2">
                <strong>Versión {row.revision}</strong><span className="help">{REASON_LABEL[row.reason] || row.reason} · {fmtDateTime(row.created_at)}</span>
                <button type="button" className="btn btn-sm" onClick={() => show(row.revision)}>{text && text.revision === row.revision ? "Ocultar" : "Ver"}</button>
                {row.archived && <Record uri={row.archived.document} className="btn-link">Documento en Kafka ↗</Record>}
              </div>
              {row.changes.length > 0 && <ul className="mt-1 list-disc pl-5">{row.changes.map((change, i) => <li key={i}>{describe(change)}</li>)}</ul>}
              {text && text.revision === row.revision && <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded border p-2 text-[12px]" style={{ borderColor: "var(--line)" }}>{text.body}</pre>}
            </li>
          ))}
        </ol>
      </div>
    </details>
  );
}

/** A new agreement written by hand. */
function NewAgreement({ sessionId, onAdd }) {
  const empty = { action: "", owner: "", due: "" };
  const [draft, setDraft] = useState(null);
  if (!draft) return <button type="button" className="btn btn-sm mt-2" onClick={() => setDraft(empty)} data-add-action="">Añadir acuerdo</button>;
  const set = (key) => (e) => setDraft({ ...draft, [key]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    if (draft.action.trim() && await onAdd({ action: draft.action.trim(), owner: draft.owner.trim(), due: draft.due })) setDraft(null);
  };
  return (
    <form className="mt-2 grid gap-2 rounded-md border p-3 text-[13px]" style={{ borderColor: "var(--line)" }} onSubmit={submit}>
      <label className="grid gap-1"><span className="help">Acuerdo</span><input className="field field-sm" maxLength={300} value={draft.action} onChange={set("action")} autoFocus required /></label>
      <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1"><span className="help">Responsable</span><input className="field field-sm" style={{ width: 150 }} list={`people-${sessionId}`} placeholder="yo o un nombre" maxLength={80} value={draft.owner} onChange={set("owner")} /></label>
        <label className="grid gap-1"><span className="help">Fecha</span><input type="date" className="field field-sm w-auto" value={draft.due} onChange={set("due")} /></label>
        <button type="submit" className="btn btn-sm btn-primary">Guardar</button>
        <button type="button" className="btn btn-sm" onClick={() => setDraft(null)}>Cancelar</button>
      </div>
    </form>
  );
}

const lines = (text) => text.split("\n").map((line) => line.trim()).filter(Boolean);

/** Summary, decisions, open questions and attendees corrected by hand: one per line. */
function EditMinutes({ minutes, onSave, onClose }) {
  const [draft, setDraft] = useState({ summary: minutes.summary, decisions: minutes.decisions.join("\n"), open_questions: minutes.open_questions.join("\n"), participants: minutes.participants.join(", ") });
  const set = (key) => (e) => setDraft({ ...draft, [key]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    const patch = {};
    if (draft.summary !== minutes.summary) patch.summary = lines(draft.summary);
    if (draft.decisions !== minutes.decisions.join("\n")) patch.decisions = lines(draft.decisions);
    if (draft.open_questions !== minutes.open_questions.join("\n")) patch.open_questions = lines(draft.open_questions);
    if (draft.participants !== minutes.participants.join(", ")) patch.participants = draft.participants.split(",").map((x) => x.trim()).filter(Boolean);
    if (!Object.keys(patch).length || await onSave(patch)) onClose();
  };
  return (
    <form className="mb-4 grid gap-3" onSubmit={submit} data-edit-minutes="">
      {[["summary", "Resumen (una idea por línea)"], ["decisions", "Decisiones (una por línea)"], ["open_questions", "Preguntas abiertas (una por línea)"]].map(([key, label]) => (
        <label key={key}><span className="label">{label}</span><textarea className="field" rows={3} value={draft[key]} onChange={set(key)} /></label>
      ))}
      <label><span className="label">Participantes (separados por comas)</span><input className="field" value={draft.participants} onChange={set("participants")} /></label>
      <div className="flex gap-2">
        <button type="submit" className="btn btn-sm btn-primary">Guardar acta</button>
        <button type="button" className="btn btn-sm" onClick={onClose}>Cancelar</button>
      </div>
    </form>
  );
}

/** Meeting minutes of a finished session: summary, decisions, action items with evidence, open questions. */
export default function Minutes({ sessionId, sessionDone, onSeek, onShow, notify, onState, linksOff = false, focus = null, moments = null }) {
  const [editing, setEditing] = useState(false);
  const [removed, setRemoved] = useState(null);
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
    document.addEventListener("hoard-proposal-applied", load);
    return () => document.removeEventListener("hoard-proposal-applied", load);
  }, [load]);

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
      // The sentence of the agreement too: its line of the transcript and its second, ready to play.
      const item = state.minutes.action_items.find((entry) => entry.id === focus);
      if (item && onShow && !item.evidence.from_minutes) onShow(item.evidence.start_s);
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
  const gone = (minutes && minutes.withdrawn) || [];
  const acta = (minutes && minutes.stats && minutes.stats.acta) || {};
  const said = new Map((acta.decisions || []).map((d) => [d.text, d]));
  const moment = (at) => at == null ? null : (
    <button type="button" className="btn-link num" onClick={() => onSeek && onSeek(at)} aria-label={`Ir al ${fmtClock(at)}`}>{fmtClock(at)} ▸</button>
  );
  const sendCommitments = async () => {
    setSending(true);
    try {
      const result = await api.sendCommitments(sessionId);
      notify(result.state === "sent" ? `${result.commitments.length} compromisos al día en Kafka y People${result.withdrawn.length ? `; ${result.withdrawn.length} cancelados` : ""}.`
        : result.state === "partial" ? "Alguna app no respondió; vuelve a enviar (no se duplica nada)." : "No hay compromisos con responsable y fecha.");
      await load();
    } catch (error) {
      notify(error.message);
    }
    setSending(false);
  };

  // Changes made by hand: each one is a new version of the minutes.
  const change = async (work, message) => {
    try {
      const result = await work();
      if (result && result.sent && result.sent.state === "partial") notify("Guardado; alguna app no respondió, vuelve a enviar.");
      else if (message) notify(message);
      await load();
      return true;
    } catch (error) {
      notify(error.message);
      return false;
    }
  };
  const edit = (patch, message = "Acta guardada.") => change(() => api.editMinutes(sessionId, patch), message);
  const resolve = (itemId, resolved) => change(() => api.resolve(sessionId, itemId, resolved), resolved ? "Marcado como hecho." : "Vuelve a estar pendiente.");
  const remove = async (item) => { if (await edit({ actions: [{ id: item.id, remove: true }] }, "Acuerdo quitado.")) setRemoved(item); };
  const putBack = async () => {
    const item = removed;
    setRemoved(null);
    await edit({ actions: [{ action: item.action, owner: item.owner || "", counterpart: item.counterpart || "", due: item.due_date || "", quote: (item.evidence && item.evidence.quote) || "" }] }, "Acuerdo recuperado.");
  };
  // The picture of the screen when the sentence of an agreement was said (only in meetings recorded here).
  const screenAt = (at) => ((moments && moments.windows) || []).find((w) => w.frame && at >= w.at && at < w.to);

  const noModel = !minutes && model && !model.available;
  const failure = last && ["error", "no_model"].includes(last.status) ? last : null;

  return (
    <section className="panel-white" aria-labelledby="minutes-title">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="minutes-title" className="text-[17px] font-semibold">Acta</h2>
        <div className="flex flex-wrap gap-2">
          {minutes && <button type="button" className="btn btn-sm" onClick={copy}>Copiar Markdown</button>}
          {minutes && <button type="button" className="btn btn-sm" aria-expanded={editing} onClick={() => setEditing(!editing)}>Editar acta</button>}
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
      {minutes && editing && <EditMinutes minutes={minutes} onSave={edit} onClose={() => setEditing(false)} />}
      {minutes && (
        // «Enlaces de la familia»: hoard:// URIs written in the minutes become links to their place (not for a private
        // session); the block is created again whenever the minutes change.
        <FamilyLinks version={`${minutes.created_at}|${minutes.summary}|${JSON.stringify([minutes.decisions, minutes.open_questions, minutes.action_items, minutes.archive])}`}
          off={linksOff} lang="es" className="grid gap-4 text-[14px]">
          <div>
            <h3 className="label">Resumen</h3>
            <ul className="list-disc pl-5">{minutes.summary.split("\n").filter(Boolean).map((line, i) => <li key={i}>{line}</li>)}</ul>
          </div>
          {minutes.decisions.length > 0 && (
            <div>
              <h3 className="label">Decisiones</h3>
              <ul className="list-disc pl-5">{minutes.decisions.map((d, i) => {
                const detail = said.get(d);
                return <li key={i}>{d} {detail && moment(detail.start_s)}{detail && <Pictures sessionId={sessionId} frames={detail.frames} />}</li>;
              })}</ul>
            </div>
          )}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="label">Acciones y compromisos ({minutes.action_items.length})</h3>
              {(firm.length > 0 || gone.length > 0) && (
                <button type="button" className="btn btn-sm" disabled={sending} onClick={sendCommitments} data-send-commitments="">
                  {sending ? "Enviando…" : `Enviar ${firm.length} compromisos a Kafka y People`}
                </button>
              )}
            </div>
            {gone.length > 0 && (
              <p className="help mb-2" role="status" data-withdrawn="">
                Esta versión ya no incluye {gone.map((item) => `«${item.text}»`).join(", ")}: al enviar se cancelan su plazo y su cita.
              </p>
            )}
            <datalist id={`people-${sessionId}`}><option value="yo" />{minutes.participants.map((p) => <option key={p} value={p} />)}</datalist>
            {minutes.action_items.length === 0 ? (
              <p className="help">No se detectaron compromisos con cita en la transcripción.</p>
            ) : (
              <ul className="grid gap-2">
                {minutes.action_items.map((item, i) => (
                  <li key={item.id || i} id={item.id ? `accion-${item.id}` : undefined} tabIndex={-1} data-action-id={item.id}
                    aria-current={focus && item.id === focus ? "true" : undefined} className="rounded-md border p-3"
                    style={{ borderColor: focus && item.id === focus ? "var(--accent)" : "var(--line)", boxShadow: focus && item.id === focus ? "0 0 0 2px var(--accent)" : undefined }}>
                    <div className="flex flex-wrap items-center gap-2">
                      <label className="check"><input type="checkbox" checked={!!item.outcome} onChange={(e) => resolve(item.id, e.target.checked)} />Hecho</label>
                      <span className="chip chip-tag">{OWNER_LABEL[item.owner] || item.owner || "¿quién?"}</span>
                      {item.counterpart && <span className="help">para {OWNER_LABEL[item.counterpart] || item.counterpart}</span>}
                      {whenOf(item) && <span className="chip chip-warn">{whenOf(item)}</span>}
                      <button type="button" className="btn-link ml-auto text-[12px]" onClick={() => remove(item)}>Quitar</button>
                    </div>
                    <div className="mt-1 font-semibold" style={item.outcome ? { textDecoration: "line-through", color: "var(--muted)" } : undefined}>{item.action}</div>
                    {item.evidence.from_minutes ? <p className="help mt-1">Escrito en el acta, sin frase localizada en la transcripción.</p> : (
                      <button type="button" className="mt-1 block w-full text-left help" onClick={() => onSeek && onSeek(item.evidence.start_s)} aria-label={`Ir a la frase, ${fmtClock(item.evidence.start_s)}`}>
                        <span className="num font-semibold" style={{ color: "var(--accent)" }}>{fmtClock(item.evidence.start_s)} ▸</span>{" "}
                        {SPEAKER_LABEL[item.evidence.speaker] || item.evidence.speaker}: «{item.evidence.quote}»
                      </button>
                    )}
                    <Pictures sessionId={sessionId} frames={item.evidence.frames} />
                    {!item.evidence.from_minutes && screenAt(item.evidence.start_s) && (() => {
                      const w = screenAt(item.evidence.start_s);
                      return (
                        <a href={api.screenUrl(sessionId, w.frame)} target="_blank" rel="noreferrer" className="mt-2 inline-block" aria-label={`Lo que había en pantalla: ${w.title || w.app}`} data-action-screen="">
                          <img src={api.screenUrl(sessionId, w.frame, true)} alt={w.title || w.app} title={w.title || w.app} loading="lazy" className="rounded border" style={{ maxHeight: 96, borderColor: "var(--line)" }} />
                        </a>
                      );
                    })()}
                    <Agreement sessionId={sessionId} item={item} onDone={load} notify={notify} />
                  </li>
                ))}
              </ul>
            )}
            {removed && (
              <div className="mt-2 flex flex-wrap items-center gap-2" role="status">
                <span>Quitado: «{removed.action}».</span>
                <button type="button" className="btn btn-sm" onClick={putBack}>Deshacer</button>
              </div>
            )}
            <NewAgreement sessionId={sessionId} onAdd={(item) => edit({ actions: [item] }, "Acuerdo añadido.")} />
          </div>
          {(acta.rectifications || []).length > 0 && (
            <div data-rectifications="">
              <h3 className="label">Propuestas y rectificaciones</h3>
              <ul className="list-disc pl-5">{acta.rectifications.map((r, i) => <li key={i}>{r.text} {moment(r.start_s)}<Pictures sessionId={sessionId} frames={r.frames} /></li>)}</ul>
            </div>
          )}
          {(acta.marks || []).length > 0 && (
            <div>
              <h3 className="label">Momentos marcados</h3>
              <ul className="list-disc pl-5">{acta.marks.map((m, i) => <li key={i}>{m.text} {moment(m.start_s)}<Pictures sessionId={sessionId} frames={m.frames} /></li>)}</ul>
            </div>
          )}
          {minutes.open_questions.length > 0 && (
            <div>
              <h3 className="label">Preguntas abiertas</h3>
              <ul className="grid gap-1 pl-0" style={{ listStyle: "none" }}>{minutes.open_questions.map((q, i) => {
                const follow = (minutes.question_follow || [])[i];
                return (
                  <li key={i}>
                    <label className="check" style={follow && follow.outcome ? { textDecoration: "line-through", color: "var(--muted)" } : undefined}>
                      {follow && <input type="checkbox" checked={!!follow.outcome} onChange={(e) => resolve(follow.id, e.target.checked)} />}
                      <span>{q}</span>
                    </label>
                  </li>
                );
              })}</ul>
            </div>
          )}
          {minutes.participants.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              <span className="label mb-0 mr-1">Participantes</span>
              {minutes.participants.map((p) => <span key={p} className="chip chip-tag">{p}</span>)}
            </div>
          )}
          {(acta.missing || []).length > 0 && (
            <div>
              <h3 className="label">Tramos que faltan</h3>
              <ul className="list-disc pl-5">{acta.missing.map((line, i) => <li key={i}>{line}</li>)}</ul>
            </div>
          )}
          <Versions sessionId={sessionId} minutes={minutes} onDone={load} notify={notify} />
          <p className="help">{acta.source ? "Importada" : `Escrita por ${minutes.model || "el modelo local"}`} el {fmtDateTime(minutes.created_at)}. Cada compromiso lleva la cita literal de la transcripción: compruébala antes de fiarte.</p>
          <KnowledgeState sessionId={sessionId} minutesAt={minutes.created_at} />
        </FamilyLinks>
      )}
    </section>
  );
}
