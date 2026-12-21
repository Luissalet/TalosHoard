const $ = (selector) => document.querySelector(selector);
const project = $('#project');
const state = $('#state');
const language = $('#lang');
const status = $('#status');
const retry = $('#retry');
const items = $('#items');
const COPY = {
  es: {
    title: 'Seguimiento de reuniones', home: 'Funciones', meetings: 'Reuniones y procedimientos',
    project: 'Proyecto', state: 'Estado', open: 'Pendientes', resolved: 'Resueltos', all: 'Todos',
    anyProject: 'Todos los proyectos', action: 'Acción', question: 'Pregunta', resolve: 'Marcar como resuelto',
    reopen: 'Reabrir', load: 'Cargando pendientes…', empty: 'No hay pendientes con estos filtros.',
    error: 'No se ha podido cargar el seguimiento.', updateError: 'No se ha podido guardar el cambio.',
    audioOff: 'Activa Audio en Funciones para ver los pendientes.', retry: 'Reintentar',
    openSession: 'Abrir sesión', openEvidence: 'Abrir evidencia',
  },
  en: {
    title: 'Meeting follow-up', home: 'Modules', meetings: 'Meetings and procedures',
    project: 'Project', state: 'Status', open: 'Open', resolved: 'Resolved', all: 'All',
    anyProject: 'All projects', action: 'Action', question: 'Question', resolve: 'Mark resolved',
    reopen: 'Reopen', load: 'Loading follow-ups…', empty: 'No follow-ups match these filters.',
    error: 'Could not load meeting follow-up.', updateError: 'Could not save the change.',
    audioOff: 'Enable Audio in Modules to see meeting follow-ups.', retry: 'Retry',
    openSession: 'Open session', openEvidence: 'Open evidence',
  },
};
let lang = localStorage.getItem('talos-lang') || (navigator.language.startsWith('es') ? 'es' : 'en');
if (!COPY[lang]) lang = 'en';
let loaded = null;
let request = 0;
const t = (key) => COPY[lang][key];

function element(tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function render() {
  document.documentElement.lang = lang;
  document.title = t('title') + ' · Talos';
  language.value = lang;
  document.querySelectorAll('[data-text]').forEach(node => { node.textContent = t(node.dataset.text); });
  if (!loaded) return;
  const selected = project.value;
  project.replaceChildren(new Option(t('anyProject'), ''), ...loaded.projects.map(name => new Option(name, name)));
  project.value = selected;
  status.textContent = loaded.items.length ? '' : t('empty');
  items.replaceChildren();
  for (const item of loaded.items) {
    const row = element('article', '');
    row.className = 'f-row';
    const due = item.due_date ? new Intl.DateTimeFormat(lang, { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(item.due_date)) : '';
    const cell = (value, name) => { const node = element('span', value || ''); node.className = name; node.title = value || ''; return node; };
    const text = element('b', item.text);
    if (item.resolved_at) text.className = 'f-done';
    row.append(text, cell(item.kind === 'action' ? item.owner : t(item.kind), 'f-owner'), cell(due, 'f-due num'), cell(item.project, 'f-project'));
    const where = element('a', item.title);
    where.className = 'f-where';
    row.append(where);
    const control = element('button', t(item.resolved_at ? 'reopen' : 'resolve'));
    control.className = 'secondary';
    control.onclick = async () => {
      control.disabled = true;
      try {
        const path = '/audio/api/sessions/follow-ups/' + encodeURIComponent(item.session_id) + '/' + encodeURIComponent(item.id);
        const response = await fetch(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ resolved: !item.resolved_at }) });
        if (!response.ok) throw new Error();
        await refresh();
      } catch {
        status.textContent = t('updateError');
        control.disabled = false;
      }
    };
    const exact = item.start_s != null;
    where.title = t(exact ? 'openEvidence' : 'openSession');
    where.href = '/audio/#/sesiones/' + encodeURIComponent(item.session_id) + (exact ? '?t=' + item.start_s : '');
    row.append(control);
    items.append(row);
  }
}

async function refresh() {
  const current = ++request;
  retry.hidden = true;
  status.textContent = t('load');
  try {
    const filters = new URLSearchParams({ state: state.value });
    if (project.value) filters.set('project', project.value);
    const response = await fetch('/audio/api/sessions/follow-ups/items?' + filters);
    if (!response.ok) throw new Error(response.status === 409 ? 'audioOff' : 'error');
    const data = await response.json();
    if (current !== request) return;
    loaded = data;
    render();
  } catch (error) {
    if (current !== request) return;
    status.textContent = t(error.message === 'audioOff' ? 'audioOff' : 'error');
    retry.hidden = false;
  }
}

language.onchange = () => {
  lang = language.value;
  localStorage.setItem('talos-lang', lang);
  render();
};
project.onchange = state.onchange = retry.onclick = refresh;
render();
void refresh();
