import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { initialLang, makeT, saveLang } from "./i18n.js";
import { useCopilotRefresh } from "./copilot-view.js";
import { notice } from "./say.js";
import Panel from "./pages/Panel.jsx";
import Incidents from "./pages/Incidents.jsx";
import Gpu from "./pages/Gpu.jsx";
import Logs from "./pages/Logs.jsx";
import Audit from "./pages/Audit.jsx";
import Settings from "./pages/Settings.jsx";

const PAGES = [
  { path: "panel", key: "nav_panel", icon: "M3 12h4l3-8 4 16 3-8h4", component: Panel },
  { path: "incidents", key: "nav_incidents", icon: "M12 3l9 16H3zM12 10v4M12 17h.01", component: Incidents, wide: true },
  { path: "gpu", key: "nav_gpu", icon: "M4 7h16v10H4zM8 7V4M16 7V4M8 20v-3M16 20v-3", component: Gpu },
  { path: "logs", key: "nav_logs", icon: "M5 5h14M5 10h14M5 15h9M5 20h6", component: Logs },
  { path: "audit", key: "nav_audit", icon: "M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7zM9 12l2 2 4-4", component: Audit },
  { path: "services", key: "nav_services", icon: "M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1-1-3-2 .3-1.4-1.4.3-2-3-1-1 2h-2l-1-2-3 1 .3 2L6.8 7.3 5 7 4 10l2 1v2l-2 1 1 3 2-.3 1.4 1.4-.3 2 3 1 1-2h2l1 2 3-1-.3-2 1.4-1.4 2 .3 1-3-2-1z", component: Settings },
];

const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

function useHashRoute() {
  const read = () => {
    const [path, qs] = window.location.hash.replace(/^#\/?sites\/([^/?]+)/, "#/panel?site=$1").replace(/^#\/?sites\b/, "#/panel").replace(/^#\/?/, "").split("?");
    const parts = path.split("/");
    return { page: parts[0] || "panel", param: parts[1] || null, query: new URLSearchParams(qs || "") };
  };
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const onChange = () => setRoute(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

export function Icon({ d, size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

export function Toast({ message, onClose }) {
  useEffect(() => {
    if (!message) return undefined;
    const timer = setTimeout(onClose, 4500);
    return () => clearTimeout(timer);
  }, [message, onClose]);
  if (!message) return null;
  return (
    <div className="toast" role="status" onClick={onClose}>
      {message}
    </div>
  );
}

export default function App() {
  const route = useHashRoute();
  const [lang, setLang] = useState(initialLang);
  const t = useMemo(() => makeT(lang), [lang]);
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [toast, setToast] = useState(null);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const refresh = useCallback(async () => {
    try {
      setStatus(await api.status());
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [refresh]);

  // The assistant finished a turn: reload the status (every page reloads itself the same way); typed fields stay.
  useCopilotRefresh(refresh);

  const notify = useCallback((message, actions) => { if (!notice(message, actions)) setToast(message); }, []);
  const act = useCallback(
    async (fn, okMessage) => {
      try {
        const result = await fn();
        const message = typeof okMessage === "function" ? okMessage(result) : okMessage;
        if (message) notify(message);
        await refresh();
        return result;
      } catch (e) {
        notify(e.message);
        return null;
      }
    },
    [refresh, notify],
  );
  const value = useMemo(() => ({ status, refresh, act, notify, t, lang }), [status, refresh, act, notify, t, lang]);

  const page = PAGES.find((p) => p.path === route.page) || PAGES[0];
  const Component = page.component;
  const openIncidents = status?.incidents?.open || 0;

  const switchLang = () => {
    const next = lang === "es" ? "en" : "es";
    saveLang(next);
    if (window.talos) { window.talos.setLang(next); return; } // the bar and the other modules follow
    setLang(next);
  };

  return (
    <AppContext.Provider value={value}>
      <div className="t-marco">
        <aside className="t-lateral">
          <nav aria-label="Sections">
            {PAGES.map((p) => (
              <a key={p.path} href={`#/${p.path}`} className="nav-link" aria-current={p.path === page.path ? "page" : undefined}>
                <Icon d={p.icon} />
                {t(p.key)}
                {p.path === "incidents" && openIncidents > 0 && (
                  <span className="chip chip-danger ml-auto num">{openIncidents}</span>
                )}
              </a>
            ))}
          </nav>
          <div className="t-pie num">
            {status && (
              <div>{t("last_check")} <b>{status.poller.last_tick ? new Date(status.poller.last_tick).toLocaleTimeString() : "—"}</b>, {t("every")} {status.poller.interval_s} s</div>
            )}
            <button type="button" className="btn btn-sm mt-2" onClick={switchLang}>{t("language")}</button>
          </div>
        </aside>
        <main className="t-centro">
          {error && <div className="h-aviso" role="alert"><span className="h-crece">{t("unreachable")}: {error}</span><button type="button" className="btn btn-sm" onClick={refresh}>{t("retry")}</button></div>}
          {page.wide ? <Component param={route.param} query={route.query} /> : <div className="t-cuerpo"><Component param={route.param} query={route.query} /></div>}
        </main>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </AppContext.Provider>
  );
}
