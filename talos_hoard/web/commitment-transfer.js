const session = document.querySelector('#session');
const confidence = document.querySelector('#min-conf');
const language = document.querySelector('#lang');
const button = document.querySelector('#send-commitments');
const status = document.querySelector('#commitments-transfer-status');
const links = document.querySelector('#commitments-transfer-links');

const COPY = {
  es: {
    send: 'Enviar compromisos a People',
    sending: 'Enviando compromisos…',
    empty: 'No hay compromisos firmes para enviar.',
    unavailable: 'No se ha podido enviar a People. Reintenta cuando esté disponible.',
    partial: 'El envío se ha interrumpido. Puedes reintentarlo.',
    receipt: (r) => [r.imported + ' importados', r.queued + ' por revisar',
                     r.duplicates + ' ya existían', r.rejected + ' rechazados'].join(' · '),
  },
  en: {
    send: 'Send commitments to People',
    sending: 'Sending commitments…',
    empty: 'There are no firm commitments to send.',
    unavailable: 'Could not send to People. Retry when it is available.',
    partial: 'The transfer was interrupted. You can retry it.',
    receipt: (r) => [r.imported + ' imported', r.queued + ' to review',
                     r.duplicates + ' already present', r.rejected + ' rejected'].join(' · '),
  },
};

let pending = false;
let last = null;

function render() {
  const copy = COPY[document.documentElement.lang === 'en' ? 'en' : 'es'];
  button.textContent = pending ? copy.sending : copy.send;
  document.querySelector('#follow-up-link').textContent =
    document.documentElement.lang === 'en' ? 'Meeting follow-up' : 'Seguimiento de reuniones';
  button.disabled = pending || !session.value;
  status.hidden = !pending && !last;
  if (pending) status.textContent = copy.sending;
  else if (last) status.textContent = last.state === 'sent' ? copy.receipt(last) :
    last.state === 'partial' ? copy.partial + ' ' + copy.receipt(last) : copy[last.state] || copy.unavailable;
}

function renderLinks(result) {
  links.replaceChildren();
  links.hidden = !result?.links?.length;
  for (const uri of result?.links || []) {
    const row = document.createElement('li');
    row.textContent = uri;
    links.append(row);
  }
}

button.addEventListener('click', async () => {
  const id = session.value;
  if (!id || pending) return;
  pending = true;
  last = null;
  renderLinks(null);
  render();
  try {
    const response = await fetch('/audio/api/sessions/' + encodeURIComponent(id) + '/requirements/transfer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ min_confidence: Number(confidence.value) || 0 }),
    });
    last = response.ok ? await response.json() : { state: 'unavailable' };
  } catch {
    last = { state: 'unavailable' };
  } finally {
    pending = false;
    if (session.value !== id) last = null;
    render();
    renderLinks(last);
  }
});

session.addEventListener('change', () => {
  last = null;
  renderLinks(null);
  render();
});
language.addEventListener('change', render);
new MutationObserver(render).observe(session, { childList: true });
import('/api/family/uri-links.js').then(({ hoardLinks }) => hoardLinks.enhance(links)).catch(() => {});
render();
