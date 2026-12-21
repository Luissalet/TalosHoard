// Features: turn each engine on or off, and the last things two of them hold.
const en = document.documentElement.lang === 'en';
const T = (es, english) => (en ? english : es);
const $ = (selector) => document.querySelector(selector);
const list = $('#modules'), error = $('#error'), summary = $('#summary'), stopAll = $('#stop-all');

const TEXTS = { features: 'Features', stop: 'Turn all off', meetings: 'Latest recordings', cases: 'Investigations', all: 'All' };
if (en) for (const el of document.querySelectorAll('[data-text]')) el.textContent = TEXTS[el.dataset.text];

const ICONS = {
  screen: 'M2 3h12v8.5H2zM6 14h4', clipboard: 'M6 3H3.5v11h9V3H10M6 2h4v2.5H6z', activity: 'M1.5 8h3l2-5 3 10 2-5h3', audio: 'M8 1.8a2 2 0 0 1 2 2v3.8a2 2 0 0 1-4 0V3.8a2 2 0 0 1 2-2ZM3.8 7.5a4.2 4.2 0 0 0 8.4 0M8 11.7v2.5',
  services: 'M2.5 2.5h11v4.5h-11zM2.5 9h11v4.5h-11zM5 4.8h.01M5 11.2h.01', disk: 'M3.5 2.5h9l2 8.5v2.5h-13V11zM1.7 11h12.6',
};
const ABOUT = {
  screen: ['Capturas con su texto, búsqueda visual y línea de tiempo', 'Captures with their text, visual search and a timeline'],
  clipboard: ['Lo que copias, con búsqueda, fijados y selecciones', 'What you copy, with search, pins and selections'],
  activity: ['Ventanas, archivos, commits y el día contado', 'Windows, files, commits and the story of the day'],
  audio: ['Reuniones grabadas, transcritas y con su acta', 'Meetings recorded, transcribed and with their minutes'],
  services: ['Salud de servicios y webs, incidentes, registros y GPU', 'Health of services and sites, incidents, logs and GPU'],
  disk: ['Qué ocupa el disco, limpieza, ZIP y copias', 'What fills the disk, clean-up, ZIP and copies'],
};
const NAMES = { screen: 'Screen', clipboard: 'Clipboard', activity: 'Activity', audio: 'Audio', services: 'Services', disk: 'Disk' };

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(path, init = {}) {
  const response = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' } });
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : body.error || T('No se pudo guardar el cambio.', 'The change could not be saved.'));
  return body;
}
const showError = (message) => { error.textContent = message; error.hidden = !message; };

const when = (value) => (value ? new Date(typeof value === 'number' ? value * 1000 : value).toLocaleString(en ? 'en-GB' : 'es-ES', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '');
const SOURCES = {
  audio: { path: '/audio/api/sessions?limit=8', rows: (body) => body.sessions, title: (row) => row.title || T('Sin título', 'Untitled'), at: (row) => row.started_at, href: (id) => '/audio/#/sesiones/' + id, kind: 'recording' },
  activity: { path: '/activity/api/recall/cases', rows: (body) => body.items, title: (row) => row.name, at: (row) => row.updated_at || row.created_at, href: (id) => '/activity/#/timeline/' + id, kind: 'investigation' },
};
let turn = 0;
function recent(modules) {
  const mine = ++turn;
  for (const [key, source] of Object.entries(SOURCES)) {
    const box = $('#quick-' + key + ' > div'), on = modules.find((module) => module.id === key)?.enabled;
    $('#quick-' + key).hidden = !on;
    if (!on) continue;
    const load = async () => {
      try {
        const rows = source.rows(await request(source.path)).slice(0, 8);
        if (turn !== mine) return;
        box.replaceChildren(...(rows.length ? rows.map((row) => {
          const link = make('a', '', 'h-fila'); link.href = source.href(encodeURIComponent(row.id));
          Object.assign(link.dataset, { hoardThing: `hoard://talos/${source.kind}/${row.id}`, hoardType: key === 'audio' ? 'audio' : 'collection', hoardTitle: source.title(row) });
          link.append(make('span', source.title(row), 'h-crece'), make('small', when(source.at(row))));
          return link;
        }) : [make('p', T('Nada todavía', 'Nothing yet'), 'muted')]));
      } catch {
        if (turn !== mine) return;
        const retry = make('button', T('Reintentar', 'Try again'), 'h-btn h-btn-s'); retry.type = 'button'; retry.onclick = load;
        box.replaceChildren(make('p', T('No se han podido cargar.', 'They could not be loaded.'), 'muted'), retry);
      }
    };
    load();
  }
}

function render(data) {
  const active = data.modules.filter((module) => module.enabled).length;
  summary.textContent = T(`${active} de ${data.modules.length} activas`, `${active} of ${data.modules.length} on`);
  stopAll.disabled = !active;
  list.replaceChildren(...data.modules.map((module) => {
    const name = en ? NAMES[module.id] || module.name : module.name;
    const row = make('article', '', 'module'); row.id = module.id;
    row.innerHTML = `<svg class="h-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="${ICONS[module.id] || ''}"/></svg>`;
    const title = make('b');
    if (module.enabled) { const open = make('a', name); open.href = `/${module.id}/`; title.append(open); } else title.textContent = name;
    const about = make('span', ABOUT[module.id]?.[en ? 1 : 0] || module.description);
    const side = make('div');
    const state = make('span', module.enabled ? T('Activada', 'On') : T('Desactivada', 'Off'), 'h-sub');
    const toggle = make('input', '', 'h-int'); toggle.type = 'checkbox'; toggle.checked = module.enabled; toggle.setAttribute('role', 'switch'); toggle.setAttribute('aria-label', name);
    toggle.onchange = async () => {
      toggle.disabled = true; state.textContent = module.enabled ? T('Deteniendo', 'Stopping') : T('Activando', 'Starting'); showError('');
      try { await request(`/api/modules/${module.id}`, { method: 'PUT', body: JSON.stringify({ enabled: !module.enabled }) }); }
      catch (e) { showError(e.message); }
      finally { await refresh(); $(`#${module.id} input`)?.focus(); }
    };
    side.append(state, toggle);
    row.append(title, about, side, make('code', module.data_dir));
    if (module.error) row.append(make('p', module.error, 'module-error'));
    return row;
  }));
  list.setAttribute('aria-busy', 'false');
  const tabs = document.querySelectorAll('.t-mods a');
  for (const module of data.modules) {
    const tab = [...tabs].find((a) => a.dataset.en === NAMES[module.id]);
    if (tab) { tab.toggleAttribute('data-off', !module.enabled); tab.href = module.enabled ? `/${module.id}/` : `/#${module.id}`; }
  }
  recent(data.modules);
}

async function refresh() {
  try { render(await request('/api/modules')); }
  catch (e) { showError(`${e.message} ${T('Comprueba que Talos sigue abierto y recarga.', 'Check that Talos is still running and reload.')}`); }
}
stopAll.onclick = async () => {
  stopAll.disabled = true; showError('');
  try { render(await request('/api/modules/stop-all', { method: 'POST', body: '{}' })); }
  catch (e) { showError(e.message); await refresh(); }
};
await refresh();
