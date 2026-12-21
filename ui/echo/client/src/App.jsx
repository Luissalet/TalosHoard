import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { setRefreshHandler } from "./copilot-context.js";
import { Toast } from "./components/ui.jsx";
import { captureState } from "./components/capture-state.js";
import Copias from "./pages/Copias.jsx";
import { T, notice } from "./say.js";
import Estado from "./pages/Estado.jsx";

const PAGES = [
  { path: "historial", label: T("Historial", "History"), wide: true, icon: "M4 5h16v4H4zM4 11h16v8H4zM8 15h8", component: Copias },
  { path: "fijados", label: T("Fijados", "Pinned"), wide: true, icon: "M12 2l2.5 6.5L21 9l-5 4.5L17.5 21 12 17.5 6.5 21 8 13.5 3 9l6.5-.5z", component: Copias, pinned: true },
  { path: "estado", label: T("Estado", "Status"), icon: "M4 20V10m5 10V4m5 16v-8m5 8V7", component: Estado },
];

const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

function useHashRoute() {
  const read = () => {
    const [path, query] = window.location.hash.replace(/^#\/?/, "").split("?");
    const parts = path.split("/");
    return { page: parts[0] || "historial", param: parts[1] || null, query: new URLSearchParams(query || "") };
  };
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const onChange = () => setRoute(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}

function Icon({ d }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

export default function App() {
  const route = useHashRoute();
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const [toast, setToast] = useState(null);

  const refreshStatus = useCallback(async () => {
    try {
      const s = await api.status();
      setStatus(s);
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);
  useEffect(() => {
    refreshStatus();
    const timer = setInterval(refreshStatus, 5000);
    return () => clearInterval(timer);
  }, [refreshStatus]);
  useEffect(() => setRefreshHandler(refreshStatus), [refreshStatus]);

  const notify = useCallback((message, actions) => { if (!notice(message, actions)) setToast(message); }, []);
  const act = useCallback(
    async (fn, okMessage) => {
      try {
        const result = await fn();
        if (okMessage) notify(okMessage);
        await refreshStatus();
        return result;
      } catch (e) {
        notify(e.message);
        throw e;
      }
    },
    [refreshStatus, notify],
  );

  const togglePause = useCallback(async () => {
    const next = await act(() => (status?.paused ? api.resume() : api.pause()));
    notify(captureState(next).message);
  }, [act, status, notify]);

  const value = useMemo(() => ({ status, refreshStatus, notify, act }), [status, refreshStatus, notify, act]);

  const page = PAGES.find((p) => p.path === route.page) || PAGES[0];
  const Component = page.component;

  return (
    <AppContext.Provider value={value}>
      <div className="t-marco">
        <aside className="t-lateral">
          <nav aria-label={T("Secciones", "Sections")}>
            {PAGES.map((p) => (
              <a key={p.path} href={`#/${p.path}`} className="nav-link" aria-current={p.path === page.path ? "page" : undefined}>
                <Icon d={p.icon} />
                {p.label}
              </a>
            ))}
          </nav>
          {status && (
            <div className="t-pie num">
              <div><b>{captureState(status).label}</b></div>
              <div><b>{status.clips_count}</b> {T("copias", "copies")}, <b>{status.pinned_count}</b> {T("fijadas", "pinned")}</div>
              <button type="button" className="btn btn-sm mt-2 w-full" onClick={togglePause} title={!status.watching && !status.paused ? T("Quitar la pausa no inicia la captura si está detenida.", "Resuming does not start the capture when it is stopped.") : undefined}>
                {status.paused ? T("Quitar pausa", "Resume") : T("Poner en pausa", "Pause")}
              </button>
            </div>
          )}
        </aside>
        <main className="t-centro">
          {error && <div className="h-aviso" role="alert"><span className="h-crece">{T("No se pudo contactar con Portapapeles", "Clipboard could not be reached")}: {error}</span><button type="button" className="btn btn-sm" onClick={refreshStatus}>{T("Reintentar", "Try again")}</button></div>}
          {page.wide ? <Component key={page.path} param={route.param} query={route.query} pinned={!!page.pinned} /> : <div className="t-cuerpo"><Component /></div>}
        </main>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </AppContext.Provider>
  );
}
