// The bar of every Talos page: theme, language, the menu and Ctrl K. Runs right after the bar, before the page's own code.
(() => {
  const root = document.documentElement;
  const get = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
  const put = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private mode */ } };
  const bar = document.querySelector('.fusion-bar');

  const wanted = () => get('talos-theme') || get('funes-theme') || 'dark';
  const shown = (theme) => (theme === 'system' ? (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark') : theme);
  const paint = (theme) => { root.dataset.theme = shown(theme); root.style.colorScheme = shown(theme); };
  paint(wanted());

  const lang = () => {
    const saved = get('talos-lang') || get('cassandra-lang') || (navigator.language || 'es').slice(0, 2);
    return saved === 'en' ? 'en' : 'es';
  };
  root.lang = lang();

  const talos = window.talos = {
    get lang() { return lang(); },
    get theme() { return shown(wanted()); },
    setTheme(theme) {
      put('talos-theme', theme); put('funes-theme', theme); paint(theme);
      dispatchEvent(new CustomEvent('talos-theme', { detail: theme }));
    },
    setLang(next) { put('talos-lang', next); put('cassandra-lang', next); location.reload(); },
  };

  if (!bar) return;
  const en = lang() === 'en';
  if (en) for (const el of bar.querySelectorAll('[data-en]')) el.textContent = el.dataset.en;
  bar.querySelector('.t-mods [aria-current=page]')?.scrollIntoView({ block: 'nearest', inline: 'center' });

  const themeText = () => (talos.theme === 'light' ? (en ? 'Dark theme' : 'Tema oscuro') : (en ? 'Light theme' : 'Tema claro'));
  const theme = bar.querySelector('[data-t=theme]');
  const paintTheme = () => { theme.textContent = themeText(); };
  paintTheme();
  addEventListener('talos-theme', paintTheme);
  theme.onclick = () => talos.setTheme(talos.theme === 'light' ? 'dark' : 'light');
  const language = bar.querySelector('[data-t=lang]');
  language.textContent = en ? 'Español' : 'English';
  language.onclick = () => talos.setLang(en ? 'es' : 'en');
  bar.querySelector('[data-t=do]').onclick = () => window.hoardGestures?.palette?.();

  const menu = bar.querySelector('.t-mas');
  document.addEventListener('pointerdown', (event) => { if (menu.open && !menu.contains(event.target)) menu.open = false; });
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && menu.open) { menu.open = false; menu.querySelector('summary').focus(); } });
  menu.addEventListener('click', (event) => { if (event.target.closest('a,button')) menu.open = false; });

  // Every page offers going to any other one from Ctrl K; each module adds what it can do.
  const go = [...bar.querySelectorAll('.t-mods a, .t-mas a')].map((a) => ({
    id: 'go-' + a.getAttribute('href'), title: { es: 'Ir a ' + (a.dataset.es || a.textContent), en: 'Go to ' + (a.dataset.en || a.textContent) },
    icon: 'ir', keywords: 'ir abrir go open', weight: -1, when: (things) => !things.length, run: () => { location.href = a.href; },
  }));
  const known = window.hoardGestures = window.hoardGestures || {};
  known.actions = [...(known.actions || []), ...go,
    { id: 'theme', title: { es: 'Cambiar entre claro y oscuro', en: 'Switch between light and dark' }, keywords: 'tema theme', weight: -1, when: (things) => !things.length, run: () => theme.click() }];
})();
