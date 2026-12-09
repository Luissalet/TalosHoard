// Central memory settings: publish mode, counters and what is published (no entry text is ever shown or fetched).
import { KS, el, knowledgeRequest, knowledgeStatus, confirmDialog, withdrawProblem } from '/static/knowledge-ui.js';

const S = {
  es: {
    nav_modules: 'Funciones', nav_analysis: 'Reuniones y procedimientos', nav_knowledge: 'Memoria central', title: 'Memoria central',
    intro: 'Qué publica Talos en la memoria central de la familia. Solo sale lo que tú o un agente publicáis a propósito.',
    mode_title: 'Modo de publicación', mode_off: 'Desactivada', mode_off_hint: 'No se publica nada; los gestos de publicar quedan deshabilitados.',
    mode_file: 'Fichero', mode_file_hint: 'Lo publicado se escribe en un fichero que el importador de la memoria central lee en su próxima importación.',
    mode_push: 'Envío inmediato', mode_push_hint: 'Además del fichero, se envía al momento; si la memoria central no responde, queda pendiente y se reintenta. Las actas que se terminen se envían también.',
    never: 'Nunca sale de Talos: transcripciones, audio, capturas, portapapeles, títulos de ventana ni la actividad en crudo. Solo resúmenes curados, procedimientos revisados y actas finales (resumen, decisiones y preguntas abiertas).',
    counts_title: 'Estado', published: 'Publicado', pending: 'Pendiente de envío', refused: 'Rechazado', last_error: 'Último error', none_error: 'ninguno',
    file_label: 'Fichero que lee el importador', list_title: 'Lo publicado', reload: 'Actualizar', loading: 'Cargando…',
    saving: 'Guardando…', saved: (m) => `Modo guardado: ${m}.`, empty: 'Todavía no hay nada publicado. Publica un resumen del día desde Actividad o un procedimiento desde Reuniones y procedimientos.',
    retry: 'Reintentar', kind: { project_session: 'Resumen de sesión', procedure: 'Procedimiento', meeting_minutes: 'Acta' },
    col_kind: 'Tipo', col_title: 'Título', col_date: 'Fecha', col_status: 'Estado', col_action: 'Acción',
    minutes_note: 'Las actas enviadas no se retiran desde aquí: se silencian en la memoria central.', removed: 'Retirado.',
    unreachable: 'No se pudo leer el estado. Comprueba que Talos siga abierto y pulsa Reintentar.',
  },
  en: {
    nav_modules: 'Modules', nav_analysis: 'Meetings and procedures', nav_knowledge: 'Central memory', title: 'Central memory',
    intro: 'What Talos publishes to the family’s central memory. Only what you or an agent deliberately publish leaves.',
    mode_title: 'Publishing mode', mode_off: 'Off', mode_off_hint: 'Nothing is published; the publish buttons are disabled.',
    mode_file: 'File', mode_file_hint: 'Published entries are written to a file that the central memory importer reads on its next import.',
    mode_push: 'Send now', mode_push_hint: 'Besides the file, entries are sent at once; if the central memory does not answer they wait and are retried. Minutes that become final are sent too.',
    never: 'Never leaves Talos: transcripts, audio, screenshots, clipboard, window titles or any raw activity. Only curated summaries, reviewed procedures and final minutes (summary, decisions and open questions).',
    counts_title: 'Status', published: 'Published', pending: 'Waiting to be sent', refused: 'Refused', last_error: 'Last error', none_error: 'none',
    file_label: 'File the importer reads', list_title: 'Published', reload: 'Refresh', loading: 'Loading…',
    saving: 'Saving…', saved: (m) => `Mode saved: ${m}.`, empty: 'Nothing is published yet. Publish a day summary from Activity or a procedure from Meetings and procedures.',
    retry: 'Retry', kind: { project_session: 'Work-session summary', procedure: 'Procedure', meeting_minutes: 'Minutes' },
    col_kind: 'Type', col_title: 'Title', col_date: 'Date', col_status: 'Status', col_action: 'Action',
    minutes_note: 'Sent minutes are not withdrawn here: they are silenced in the central memory.', removed: 'Withdrawn.',
    unreachable: 'The status could not be read. Check that Talos is still open and press Retry.',
  },
};
const $ = (s) => document.querySelector(s);
let lang = (() => { try { return localStorage.getItem('talos-lang') || (navigator.language || 'es').slice(0, 2); } catch { return 'es'; } })();
if (!S[lang]) lang = 'es';
const t = (k) => S[lang][k];
const k = (key) => KS[lang][key];
let last = null;
// ?entry=<kind>:<id> (what hoard://talos/digest/session-<id> and hoard://talos/procedure/procedure-<id> open): that published
// entry is marked in the list, once, when the list first arrives.
let markEntry = new URLSearchParams(location.search).get('entry');

const showError = (m) => { $('#error').textContent = m || ''; $('#error').hidden = !m; };
const modeName = (m) => t('mode_' + m);
const when = (iso) => { const d = iso ? new Date(iso) : null; return d && !Number.isNaN(d.getTime()) ? d.toLocaleString(lang, { dateStyle: 'medium', timeStyle: 'short' }) : '—'; };

function chip(status) {
  const c = el('span', KS[lang].status[status] || status, 'k-chip k-' + status);
  return c;
}

function renderCounts(data) {
  $('#c-published').textContent = String(data.published);
  $('#c-pending').textContent = String(data.pending);
  $('#c-refused').textContent = String(data.refused);
  $('#c-error').textContent = data.last_error || t('none_error');
  $('#c-error').classList.toggle('k-error-text', Boolean(data.last_error));
  $('#c-file').textContent = data.file || '';
  document.querySelector('.k-counts').setAttribute('aria-busy', 'false');
}

function renderModes(data) {
  const set = $('#modes'); set.disabled = false;
  for (const input of set.querySelectorAll('input')) input.checked = input.value === data.publish;
}

function entryRow(entry) {
  const li = el('li', '', 'k-entry');
  li.dataset.entry = `${entry.kind}:${entry.id}`;
  li.append(el('span', t('kind')[entry.kind] || entry.kind, 'k-kind'));
  const title = el('span', '', 'k-title');
  title.append(el('span', entry.title || entry.id), el('small', entry.id));
  li.append(title, el('span', when(entry.started_at), 'k-date'));
  const status = el('span', '', 'k-status'); status.append(chip(entry.status)); li.append(status);
  const action = el('span', '', 'k-action');
  if (entry.kind === 'meeting_minutes') { const dash = el('span', '—', 'muted-inline'); dash.title = t('minutes_note'); action.append(dash); }
  else {
    const b = el('button', k('unpublish'), 'secondary'); b.type = 'button';
    b.setAttribute('aria-label', `${k('unpublish')}: ${entry.title || entry.id}`);
    b.onclick = () => withdraw(entry, b);
    action.append(b);
  }
  li.append(action);
  return li;
}

function renderEntries(data) {
  const root = $('#entries'); root.replaceChildren();
  const all = [...(data.entries || []), ...(data.minutes || [])];
  if (!all.length) root.append(el('p', t('empty'), 'k-empty'));
  else {
    const head = el('div', '', 'k-entry k-entry-head'); head.setAttribute('aria-hidden', 'true');
    for (const c of ['col_kind', 'col_title', 'col_date', 'col_status', 'col_action']) head.append(el('span', t(c)));
    const ul = el('ul', '', 'k-entries');
    all.forEach((e) => ul.append(entryRow(e)));
    root.append(head, ul);
    if ((data.minutes || []).length) root.append(el('p', t('minutes_note'), 'muted'));
  }
  root.setAttribute('aria-busy', 'false');
  if (markEntry) {
    const target = [...root.querySelectorAll('li[data-entry]')].find((li) => li.dataset.entry === markEntry);
    markEntry = null;
    if (target) {
      target.classList.add('k-marked'); target.setAttribute('aria-current', 'true'); target.tabIndex = -1;
      target.focus({ preventScroll: true }); target.scrollIntoView({ block: 'center', behavior: 'instant' });
    }
  }
}

function render(data) { last = data; renderModes(data); renderCounts(data); renderEntries(data); }

async function load() {
  showError(''); $('#entries').setAttribute('aria-busy', 'true');
  try { render(await knowledgeStatus()); }
  catch (e) {
    const root = $('#entries'); root.replaceChildren(el('p', t('unreachable'), 'k-empty'));
    const retry = el('button', t('retry'), 'secondary'); retry.type = 'button'; retry.onclick = load; root.append(retry);
    root.setAttribute('aria-busy', 'false');
    showError(e.message);
  }
}

async function withdraw(entry, button) {
  const ok = await confirmDialog({ title: k('confirm_title'), body: `«${entry.title || entry.id}». ${k('confirm_body')}`, ok: k('confirm_ok'), cancel: k('cancel') });
  if (!ok) return;
  button.disabled = true; button.textContent = k('unpublishing'); showError('');
  const route = entry.kind === 'procedure' ? 'procedures' : 'summaries';
  try {
    const answer = await knowledgeRequest(`/api/knowledge/${route}/unpublish`, { method: 'POST', body: JSON.stringify({ id: entry.id }) });
    $('#mode-status').textContent = t('removed');
    await load();
    showError(withdrawProblem(answer, lang));
    $('#reload').focus();
  } catch (e) { showError(e.message); button.disabled = false; button.textContent = k('unpublish'); }
}

async function setMode(mode) {
  const set = $('#modes'); set.disabled = true; $('#mode-status').textContent = t('saving'); showError('');
  try {
    await knowledgeRequest('/api/knowledge/settings', { method: 'PUT', body: JSON.stringify({ publish: mode }) });
    $('#mode-status').textContent = t('saved')(modeName(mode));
    await load();
  } catch (e) { $('#mode-status').textContent = ''; showError(e.message); await load(); }
  finally { set.disabled = false; set.querySelector(`input[value="${mode}"]`)?.focus(); }
}

function applyLang() {
  document.documentElement.lang = lang;
  document.querySelectorAll('[data-i18n]').forEach((n) => { const v = S[lang][n.dataset.i18n]; if (typeof v === 'string') n.textContent = v; });
  document.title = `Talos’s Hoard · ${t('title')}`;
  $('#lang').value = lang;
  if (last) render(last);
}

for (const input of document.querySelectorAll('#modes input')) input.addEventListener('change', () => { if (input.checked) setMode(input.value); });
$('#reload').onclick = load;
$('#lang').onchange = (e) => { lang = e.target.value; try { localStorage.setItem('talos-lang', lang); } catch { /* private mode */ } applyLang(); };
applyLang();
await load();
