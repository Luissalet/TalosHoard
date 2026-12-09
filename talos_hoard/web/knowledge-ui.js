// Shared pieces of the central-memory gestures (knowledge.publish): the status request, labels and a keyboard-safe
// confirmation dialog. Plain DOM, textContent only.
export const KS = {
  es: {
    nav: 'Memoria central',
    off_short: 'La publicación en la memoria central está desactivada.',
    off_hint: 'Actívala en Memoria central (modo «Fichero» o «Envío inmediato») para publicar.',
    open_settings: 'Abrir Memoria central',
    publish: 'Publicar en la memoria central', publishing: 'Publicando…', unpublish: 'Retirar', unpublishing: 'Retirando…',
    published_as: 'Publicado en la memoria central', status: { file: 'en el fichero del importador', sent: 'enviado', queued: 'pendiente de envío', refused: 'rechazado' },
    confirm_title: 'Retirar de la memoria central',
    confirm_body: 'Se quita del fichero que lee el importador. Lo que la memoria central ya importó solo se silencia allí si el modo es «Envío inmediato».',
    withdraw_refused: 'Se quitó del fichero, pero la memoria central no lo silenció y sigue allí. Motivo:',
    confirm_ok: 'Retirar', cancel: 'Cancelar', project: 'Proyecto', project_hint: 'Obligatorio para un resumen de sesión.',
    title_label: 'Título', project_optional: 'Proyecto (opcional)', required: 'Escribe un proyecto.',
    draft_note: 'Se publica el Markdown del borrador tal como lo ves aquí (el mismo de «Exportar Markdown»); revísalo antes.',
    title_required: 'Escribe un título.', loading: 'Comprobando la memoria central…', unreachable: 'No se pudo leer el estado de la memoria central.',
    minutes: {
      not_final: 'Sin acta final: no sale nada hacia la memoria central.',
      off: 'Acta final. La publicación está desactivada: Talos no la envía.',
      importer: 'Acta final. Irá por el importador de la memoria central (no se envía desde Talos).',
      waiting: 'Acta final. Se enviará a la memoria central en el próximo ciclo (modo «Envío inmediato»).',
      sent: 'Acta enviada a la memoria central.',
      queued: 'Acta pendiente de envío: la memoria central no responde y se reintentará.',
      refused: 'La memoria central rechazó el acta.',
    },
  },
  en: {
    nav: 'Central memory',
    off_short: 'Publishing to the central memory is off.',
    off_hint: 'Turn it on in Central memory ("File" or "Send now" mode) to publish.',
    open_settings: 'Open Central memory',
    publish: 'Publish to the central memory', publishing: 'Publishing…', unpublish: 'Withdraw', unpublishing: 'Withdrawing…',
    published_as: 'Published to the central memory', status: { file: 'in the importer file', sent: 'sent', queued: 'waiting to be sent', refused: 'refused' },
    confirm_title: 'Withdraw from the central memory',
    confirm_body: 'It is removed from the file the importer reads. What the central memory already imported is only silenced there in "Send now" mode.',
    withdraw_refused: 'It was removed from the file, but the central memory did not silence it and still holds it. Reason:',
    confirm_ok: 'Withdraw', cancel: 'Cancel', project: 'Project', project_hint: 'Required for a work-session summary.',
    title_label: 'Title', project_optional: 'Project (optional)', required: 'Enter a project.',
    draft_note: 'The draft Markdown is published as shown here (the same as "Export Markdown"); review it first.',
    title_required: 'Enter a title.', loading: 'Checking the central memory…', unreachable: 'The central memory status could not be read.',
    minutes: {
      not_final: 'No final minutes: nothing leaves for the central memory.',
      off: 'Final minutes. Publishing is off: Talos does not send them.',
      importer: 'Final minutes. They go through the central memory importer (Talos does not send them).',
      waiting: 'Final minutes. They are sent to the central memory on the next cycle ("Send now" mode).',
      sent: 'Minutes sent to the central memory.',
      queued: 'Minutes waiting to be sent: the central memory does not answer; it will be retried.',
      refused: 'The central memory refused the minutes.',
    },
  },
};

export function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined && text !== null && text !== '') n.textContent = text;
  if (cls) n.className = cls;
  return n;
}

export async function knowledgeRequest(path, init = {}) {
  const r = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' } });
  let body = null;
  try { body = await r.json(); } catch { body = null; }
  if (!r.ok) {
    const e = new Error((body && (body.message || (typeof body.detail === 'string' ? body.detail : body.error))) || r.statusText || `HTTP ${r.status}`);
    e.status = r.status; e.code = body && body.error; throw e;
  }
  return body;
}

export const knowledgeStatus = () => knowledgeRequest('/api/knowledge');

/** The error to show after a withdrawal the central memory refused to silence (push mode), else ''. */
export const withdrawProblem = (answer, lang) => (answer && answer.push && answer.push.status === 'refused'
  ? `${KS[lang].withdraw_refused} ${answer.push.reason || KS[lang].status.refused}` : '');

/** Same instant? Server and browser write ISO times differently ("+00:00" vs "Z"). */
export const sameInstant = (a, b) => a && b && Date.parse(a) === Date.parse(b);

/** A modal confirmation that keeps focus inside, closes with Escape and returns focus where it was. Resolves true/false. */
export function confirmDialog({ title, body, ok, cancel }) {
  return new Promise((resolve) => {
    const back = document.activeElement;
    const dialog = el('dialog', '', 'k-dialog');
    dialog.setAttribute('aria-labelledby', 'k-dialog-title');
    const h = el('h2', title); h.id = 'k-dialog-title';
    const p = el('p', body);
    const row = el('div', '', 'k-dialog-actions');
    const no = el('button', cancel, 'secondary'); no.type = 'button';
    const yes = el('button', ok, 'danger'); yes.type = 'button';
    row.append(no, yes); dialog.append(h, p, row); document.body.append(dialog);
    let answer = false;
    no.onclick = () => dialog.close();
    yes.onclick = () => { answer = true; dialog.close(); };
    dialog.addEventListener('close', () => { dialog.remove(); if (back && back.focus) back.focus(); resolve(answer); });
    dialog.showModal();
    no.focus();
  });
}
