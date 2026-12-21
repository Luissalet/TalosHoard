import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { setRefreshHandler } from "./copilot-context.js";
import { Toast } from "./components/ui.jsx";
import { captureState } from "./components/capture-state.js";
import Historial from "./pages/Historial.jsx";
import Fijados from "./pages/Fijados.jsx";
import Estado from "./pages/Estado.jsx";

const PAGES = [
  { path: "historial", label: "Historial", icon: "M4 5h16v4H4zM4 11h16v8H4zM8 15h8", component: Historial },
  { path: "fijados", label: "Fijados", icon: "M12 2l2.5 6.5L21 9l-5 4.5L17.5 21 12 17.5 6.5 21 8 13.5 3 9l6.5-.5z", component: Fijados },
  { path: "estado", label: "Estado", icon: "M4 20V10m5 10V4m5 16v-8m5 8V7", component: Estado },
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

  const notify = useCallback((message) => setToast(message), []);
  const act = useCallback(
    async (fn, okMessage) => {
      try {
        const result = await fn();
        if (okMessage) setToast(okMessage);
        await refreshStatus();
        return result;
      } catch (e) {
        setToast(e.message);
        throw e;
      }
    },
    [refreshStatus],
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
          <nav aria-label="Secciones">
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
              <div><b>{status.clips_count}</b> copias, <b>{status.pinned_count}</b> fijadas</div>
              <button type="button" className="btn btn-sm mt-2 w-full" onClick={togglePause} title={!status.watching && !status.paused ? "Quitar la pausa no inicia la captura si está detenida." : undefined}>
                {status.paused ? "Quitar pausa" : "Poner en pausa"}
              </button>
            </div>
          )}
        </aside>
        <main className="t-centro">
          {error && <div className="h-aviso" role="alert"><span className="h-crece">No se pudo contactar con Portapapeles: {error}</span><button type="button" className="btn btn-sm" onClick={refreshStatus}>Reintentar</button></div>}
          <div className="t-cuerpo"><Component param={route.param} query={route.query} /></div>
        </main>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </AppContext.Provider>
  );
}
