import { useEffect, useRef, useState } from "react";
import { api, type FamilyMemoryResult } from "../api";
import type { Lang } from "../i18n";

const COPY = {
  es: {
    title: "Memoria central", scope: "Esfera", project: "Proyecto (opcional)", personal: "Personal",
    work: "Trabajo", freelance: "Autónomo", search: "Buscar en la memoria central",
    loading: "Buscando en la memoria central…", empty: "No hay resultados con esos filtros.",
    unavailable: "La memoria central no ha podido contestar.", retry: "Reintentar",
    cached: "La memoria central no responde. Se muestra la última consulta guardada.",
    queryNeeded: "Escribe la consulta en el buscador de Recuerdo.", results: "Resultados de",
  },
  en: {
    title: "Central memory", scope: "Sphere", project: "Project (optional)", personal: "Personal",
    work: "Work", freelance: "Freelance", search: "Search central memory",
    loading: "Searching central memory…", empty: "No results match these filters.",
    unavailable: "The central memory could not answer.", retry: "Retry",
    cached: "Central memory is offline. Showing the last saved response.",
    queryNeeded: "Enter your query in the Recall search box.", results: "Results for",
  },
};

export function FamilyMemory({ lang, query }: { lang: Lang; query: string }) {
  const t = COPY[lang];
  const [sphere, setSphere] = useState<"personal" | "work" | "freelance">("personal");
  const [project, setProject] = useState("");
  const [result, setResult] = useState<FamilyMemoryResult | null>(null);
  const [submitted, setSubmitted] = useState<{ query: string; sphere: typeof sphere; project: string } | null>(null);
  const [pending, setPending] = useState(false);
  const output = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const node = output.current;
    if (!node || !result?.items.length) return;
    let disposed = false;
    let handle: { disconnect: () => void } | undefined;
    const script = "/api/family/uri-links.js";
    import(/* @vite-ignore */ script).then(({ hoardLinks }) => {
      if (!disposed) handle = hoardLinks.enhance(node, { lang });
    }).catch(() => {});
    return () => { disposed = true; handle?.disconnect(); };
  }, [result, lang]);

  const search = async () => {
    setPending(true);
    setSubmitted({ query, sphere, project: project.trim() });
    setResult(null);
    try {
      setResult(await api.recallFamilySearch(query, sphere, project.trim()));
    } catch {
      setResult({ state: "unavailable", items: [] });
    } finally {
      setPending(false);
    }
  };

  return (
    <details className="recall-cases">
      <summary>{t.title}</summary>
      <form className="recall-case-editor" onSubmit={event => { event.preventDefault(); void search(); }}>
        <label>{t.scope}<select value={sphere} onChange={event => setSphere(event.target.value as typeof sphere)}>
          <option value="personal">{t.personal}</option>
          <option value="work">{t.work}</option>
          <option value="freelance">{t.freelance}</option>
        </select></label>
        <label>{t.project}<input value={project} onChange={event => setProject(event.target.value)} /></label>
        {!query && <p>{t.queryNeeded}</p>}
        <div className="recall-case-actions"><button className="btn btn-primary" type="submit" disabled={!query || pending}>
          {result && result.state !== "ready" ? t.retry : t.search}
        </button></div>
      </form>
      {pending && <p role="status">{t.loading}</p>}
      {result?.state === "unavailable" && <p role="status">{t.unavailable}</p>}
      {result?.state === "cached" && <p role="status">{t.cached}</p>}
      {result && result.state !== "unavailable" && submitted && (result.items.length ? <>
        <p role="status">{t.results} «{submitted.query}» · {t[submitted.sphere]}{submitted.project && " · " + submitted.project}</p>
        <ul ref={output} className="recall-case-list">
          {result.items.map((item, index) => <li key={item.uri + index} style={{ display: "block" }}>
            {item.title && <strong>{item.title}</strong>}
            <div><a href={item.uri}>{item.uri}</a></div>
            {item.excerpt && <p>{item.excerpt}</p>}
          </li>)}
        </ul>
      </> : <p role="status">{t.empty}</p>)}
    </details>
  );
}
