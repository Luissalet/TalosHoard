import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { T, notice } from "./say.js";
import { Banner, Toast } from "./components/ui.jsx";
import { useCopilotRefresh, useCopilotView } from "./copilot-view.js";
import FrameViewer from "./components/FrameViewer.jsx";
import Timeline from "./pages/Timeline.jsx";
import Buscar from "./pages/Buscar.jsx";
import Actividad from "./pages/Actividad.jsx";
import Ajustes from "./pages/Ajustes.jsx";
import Importar from "./pages/Importar.jsx";

const PAGES = [
  { path: "linea", label: T("Línea de tiempo", "Timeline"), wide: true, icon: "M3 12h18M7 12v-4m5 4v-7m5 7v-2M3 17h18", component: Timeline },
  { path: "buscar", label: T("Buscar", "Search"), icon: "M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-4-4", component: Buscar },
  { path: "importar", label: T("Importar capturas", "Import captures"), icon: "M12 3v12m-4-4 4 4 4-4M4 17v4h16v-4", component: Importar },
  { path: "actividad", label: T("Actividad", "Activity"), icon: "M4 20V10m5 10V4m5 16v-8m5 8V7", component: Actividad },
  { path: "ajustes", label: T("Ajustes", "Settings"), icon: "M12 8a4 4 0 100 8 4 4 0 000-8zM4 12h2m12 0h2M12 4v2m0 12v2", component: Ajustes },
];

const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

function useHashRoute() {
  const read = () => { const [page, param] = window.location.hash.replace(/^#\/?/, "").split("?")[0].split("/"); return { page: page || "linea", param: param || null }; };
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
  const [viewer, setViewer] = useState(null); // frame id open in the dialog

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

  // The assistant finished a turn: reload the status (every page reloads itself the same way); open views keep their typed fields.
  useCopilotRefresh(refresh);
  useCopilotView("viewer", viewer ? { frame_id: viewer } : null);

  const notify = useCallback((message, actions) => { if (!notice(message, actions)) setToast(message); }, []);
  const act = useCallback(
    async (fn, okMessage) => {
      try {
        const result = await fn();
        if (okMessage) notify(okMessage);
        await refresh();
        return result;
      } catch (e) {
        notify(e.message);
        return null;
      }
    },
    [refresh, notify],
  );
  const openFrame = useCallback((id) => setViewer(id), []);
  // "Buscar parecidas" from the frame viewer: remember the frame, go to Buscar, which takes it and runs the visual similarity search.
  const [pendingSimilar, setPendingSimilar] = useState(null);
  const similarRef = useRef(null);
  const findSimilar = useCallback((id) => {
    similarRef.current = id;
    setPendingSimilar(id);
    setViewer(null);
    window.location.hash = "#/buscar";
  }, []);
  const takeSimilar = useCallback(() => {
    const id = similarRef.current;
    similarRef.current = null;
    setPendingSimilar(null);
    return id;
  }, []);
  const value = useMemo(
    () => ({ status, refresh, notify, act, openFrame, pendingSimilar, takeSimilar, findSimilar }),
    [status, refresh, notify, act, openFrame, pendingSimilar, takeSimilar, findSimilar],
  );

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
              <div>{T("Hoy", "Today")} <b>{status.today.frames}</b> {T("capturas", "captures")}, <b>{status.today.hidden}</b> {T("ocultas", "hidden")}</div>
              <div><b>{(status.disk_usage_bytes / 1024 / 1024).toFixed(0)}</b> {T("de", "of")} {status.storage_cap_mb} MB</div>
            </div>
          )}
        </aside>
        <main className="t-centro">
          {error && <div className="h-aviso" role="alert"><span className="h-crece">{T("No se pudo contactar con Pantalla", "Screen could not be reached")}: {error}</span><button type="button" className="btn btn-sm" onClick={refresh}>{T("Reintentar", "Try again")}</button></div>}
          <div className="t-tira">
            <Banner
              status={status}
              onPause={() => act(api.pause)}
              onResume={() => act(api.resume)}
              onPrivate={(v) => act(() => api.setPrivate(v), v ? "Modo privado activado." : "Modo privado desactivado.")}
            />
          </div>
          {!status ? !error && <p className="h-vacio"><span className="h-carga">{T("Cargando", "Loading")}</span></p>
            : page.wide ? <Component key={page.path} param={route.param} /> : <div className="t-cuerpo"><Component key={page.path} /></div>}
        </main>
      </div>
      {viewer && <FrameViewer frameId={viewer} onClose={() => setViewer(null)} onNavigate={setViewer} />}
      <Toast message={toast} onClose={() => setToast(null)} />
    </AppContext.Provider>
  );
}
