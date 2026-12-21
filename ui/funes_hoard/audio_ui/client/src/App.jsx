import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { useTurnRefresh } from "./copilot.js";
import { Banner, Toast } from "./components/ui.jsx";
import Grabar from "./pages/Grabar.jsx";
import Sesiones from "./pages/Sesiones.jsx";
import Sesion from "./pages/Sesion.jsx";
import Buscar from "./pages/Buscar.jsx";
import Ajustes from "./pages/Ajustes.jsx";

const PAGES = [
  { path: "grabar", label: "Grabar", icon: "M12 3a3 3 0 00-3 3v6a3 3 0 006 0V6a3 3 0 00-3-3zM6 11a6 6 0 0012 0M12 17v4m-4 0h8", component: Grabar },
  { path: "sesiones", label: "Sesiones", icon: "M4 6h16M4 12h16M4 18h10", component: Sesiones },
  { path: "buscar", label: "Buscar", icon: "M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-4-4", component: Buscar },
  { path: "ajustes", label: "Ajustes", icon: "M12 8a4 4 0 100 8 4 4 0 000-8zM4 12h2m12 0h2M12 4v2m0 12v2", component: Ajustes },
];

const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

export function useHashRoute() {
  const read = () => {
    const [path, query] = window.location.hash.replace(/^#\/?/, "").split("?");
    const parts = path.split("/");
    return { page: parts[0] || "grabar", id: parts[1] || null, query: new URLSearchParams(query || "") };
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

  const refresh = useCallback(async () => {
    try {
      const next = await api.status();
      setStatus(next);
      setError(null);
      return next;
    } catch (e) {
      setError(e.message);
      return null;
    }
  }, []);
  useTurnRefresh(refresh);
  const busy = !!(status && (status.recording || status.queue_depth > 0));
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, busy ? 1000 : 5000);
    return () => clearInterval(timer);
  }, [refresh, busy]);

  const notify = useCallback((message) => setToast(message), []);
  const act = useCallback(
    async (fn, okMessage) => {
      try {
        const result = await fn();
        if (okMessage) setToast(okMessage);
        await refresh();
        return result;
      } catch (e) {
        setToast(e.message);
        return null;
      }
    },
    [refresh],
  );
  const stopRecording = useCallback(() => {
    if (!status || !status.recording) return;
    return act(() => api.stop(status.recording.session_id), "Grabación detenida. Transcribiendo…");
  }, [status, act]);
  const value = useMemo(() => ({ status, refresh, notify, act, route, stopRecording }), [status, refresh, notify, act, route, stopRecording]);

  const page = PAGES.find((p) => p.path === route.page) || PAGES[0];
  const Component = page.path === "sesiones" && route.id ? Sesion : page.component;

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
              <div><b>{status.sessions_total}</b> sesiones</div>
              <div>{status.transcriber.model}, {status.transcriber.device}</div>
            </div>
          )}
        </aside>
        <main className="t-centro">
          {error && <div className="h-aviso" role="alert"><span className="h-crece">No se pudo contactar con Audio: {error}</span><button type="button" className="btn btn-sm" onClick={refresh}>Reintentar</button></div>}
          {status && (status.recording || status.queue_depth > 0) && (
            <div className="t-tira">
              <Banner status={status} onStop={stopRecording} />
            </div>
          )}
          <div className="t-cuerpo">{status ? <Component key={`${page.path}/${route.id || ""}`} /> : !error && <p className="h-carga">Cargando</p>}</div>
        </main>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </AppContext.Provider>
  );
}
