import { RefreshCw, Search as SearchIcon } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useEditorSnapshot, useTurnRefresh } from "../copilot";
import { changedFields } from "../copilot-context";
import { api, errorMessage, type RecallContradiction, type RecallItem, type RecallResponse, type SourceHealthItem, type SourceItem } from "../api";
import { STRINGS, type Lang } from "../i18n";
import { Badge, EmptyState } from "./Common";
import { RecallCasePanel } from "./RecallCasePanel";
import { FamilyMemory } from "./FamilyMemory";
import type { RecallCase } from "../api";

type Strings = (typeof STRINGS)[Lang];

const SOURCE_COLOR: Record<string, string> = {
  funes: "var(--cat-coding)",
  argus: "var(--cat-design)",
  echo: "var(--cat-writing)",
  scribe: "var(--cat-communication)",
};

function sourceColor(source: string): string {
  return SOURCE_COLOR[source] || "var(--cat-other)";
}

function sourceLabel(t: Strings, source: string): string {
  const key = `recall_source_${source}` as keyof typeof STRINGS["en"];
  return (t[key] as string) || source;
}

function itemTime(item: RecallItem, lang: Lang): string {
  if (!item.time) return "";
  try {
    return new Date(item.time).toLocaleString(lang === "es" ? "es-ES" : "en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      day: "2-digit",
      month: "2-digit",
    });
  } catch {
    return item.time;
  }
}

function RecallItemsList({ result, lang, t }: { result: RecallResponse | null; lang: Lang; t: Strings }) {
  if (!result) return null;
  if (result.items.length === 0) return <EmptyState title={t.recall_no_items} body="" />;
  return (
    <div className="card" style={{ padding: 0 }}>
      {result.items.map((item, i) => (
        <div
          key={`${item.source}-${item.citation}-${i}`}
          id={"recall-result-" + i}
          tabIndex={-1}
          title={item.discard_reason}
          style={{
            opacity: item.status ? 0.55 : 1,
            display: "flex",
            gap: 12,
            alignItems: "flex-start",
            padding: "10px 16px",
            borderBottom: i < result.items.length - 1 ? "1px solid var(--border)" : "none",
          }}
        >
          <Badge text={sourceLabel(t, item.source)} color={sourceColor(item.source)} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontSize: 13, textDecoration: item.status ? "line-through" : undefined }}>{item.text}</div>
            {item.status && <div style={{ fontSize: 11 }}><Badge text={t.recall_dropped_badge} color="var(--cat-other)" /> {item.kept_citation}</div>}
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              {itemTime(item, lang)} · <code>{item.citation}</code>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

function ContradictionsNote({ items, lang, t }: { items: RecallContradiction[]; lang: Lang; t: Strings }) {
  if (items.length === 0) return null;
  return (
    <div className="card" role="note" data-testid="contradictions-note" style={{ marginBottom: 12, borderLeft: "3px solid var(--warning, #d97706)" }}>
      <div style={{ fontWeight: 600, fontSize: 13 }}>{t.recall_contradictions} ({items.length})</div>
      <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>{t.recall_contradictions_hint}</div>
      {items.map((c, i) => (
        <div key={`${c.dropped.citation}-${i}`} style={{ fontSize: 12, marginTop: 4 }}>
          <div>{lang === "es" ? c.reason : c.reason_en}</div>
          <div style={{ color: "var(--text-muted)" }}>
            {t.recall_kept}: <code>{c.kept.citation}</code> {c.kept.text.slice(0, 80)} · {t.recall_dropped}: <code>{c.dropped.citation}</code>{" "}
            <s>{c.dropped.text.slice(0, 80)}</s>
          </div>
        </div>
      ))}
    </div>
  );
}

function SourcesCard({ lang, t, onChanged }: { lang: Lang; t: Strings; onChanged: () => void }) {
  const [items, setItems] = useState<SourceItem[]>([]);
  const [health, setHealth] = useState<Record<string, SourceHealthItem>>({});
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);

  const refresh = useCallback(() => {
    api.sources().then((r) => setItems(r.items));
    api.sourcesHealth().then((r) => {
      const byId: Record<string, SourceHealthItem> = {};
      for (const s of r.sources) byId[s.id] = s;
      setHealth(byId);
    });
  }, []);

  useEffect(refresh, [refresh]);
  useTurnRefresh(refresh);
  useEditorSnapshot(() => {
    // Only the base URLs the user typed over (an untouched row follows the reloaded value).
    const fields = Object.fromEntries(
      Object.entries(edits).filter(([id, value]) => value !== items.find((s) => s.id === id)?.base_url).map(([id, value]) => [`${id}_base_url`, value]),
    );
    return { kind: "sources-form", object_id: null, dirty: Object.keys(fields).length > 0, fields };
  });

  const save = (id: string, patch: Partial<Pick<SourceItem, "base_url" | "enabled">>) => {
    setSaving(id);
    api
      .updateSource(id, patch)
      .then(() => {
        refresh();
        onChanged();
      })
      .finally(() => setSaving(null));
  };

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>{t.sources_title}</h3>
      <p style={{ fontSize: 13, color: "var(--text-muted)", marginTop: -4 }}>{t.sources_subtitle}</p>
      <table>
        <thead>
          <tr>
            <th />
            <th>{t.sources_base_url}</th>
            <th style={{ textAlign: "center" }}>{t.sources_enabled}</th>
            <th style={{ textAlign: "center" }}>{lang === "es" ? "Estado" : "Status"}</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {items.map((s) => {
            const h = health[s.id];
            const value = edits[s.id] ?? s.base_url;
            return (
              <tr key={s.id}>
                <td>
                  <Badge text={sourceLabel(t, s.id)} color={sourceColor(s.id)} />
                </td>
                <td>
                  <input
                    type="text"
                    value={value}
                    onChange={(e) => setEdits((prev) => ({ ...prev, [s.id]: e.target.value }))}
                    style={{ width: "100%", maxWidth: 260 }}
                  />
                </td>
                <td style={{ textAlign: "center" }}>
                  <input type="checkbox" checked={s.enabled} onChange={(e) => save(s.id, { enabled: e.target.checked })} />
                </td>
                <td style={{ textAlign: "center" }}>
                  {h ? (
                    <span className={`pill ${h.ok ? "recording" : "paused"}`}>
                      <span className="dot" />
                      {h.ok ? t.sources_status_ok : `${t.sources_status_down}${h.reason ? ` (${h.reason})` : ""}`}
                    </span>
                  ) : (
                    "…"
                  )}
                </td>
                <td>
                  <button
                    className="btn btn-primary"
                    disabled={saving === s.id || value === s.base_url}
                    onClick={() => save(s.id, { base_url: value })}
                  >
                    {t.sources_save}
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const DEFAULT_MINUTES = 15;

function recallAddress() {
  const params = new URLSearchParams(location.hash.split("?", 2)[1]);
  const minutes = Number(params.get("window"));
  return {
    query: params.get("q") || "",
    at: params.get("at") || "",
    windowMinutes: [15, 30, 60, 120].includes(minutes) ? minutes : DEFAULT_MINUTES,
    includeDropped: params.get("discarded") === "1",
  };
}

function pushRecallAddress(filters: ReturnType<typeof recallAddress>) {
  const [, view, caseId] = location.hash.split("?")[0].split("/");
  if (view === "timeline" && caseId) return;
  const params = new URLSearchParams();
  if (filters.query) params.set("q", filters.query);
  if (filters.at) params.set("at", filters.at);
  if (filters.windowMinutes !== DEFAULT_MINUTES) params.set("window", String(filters.windowMinutes));
  if (filters.includeDropped) params.set("discarded", "1");
  const next = "#/timeline" + (params.size ? "/?" + params.toString() : "");
  if (location.hash !== next) history.pushState(null, "", next);
}

export function RecallTimelineView({ lang }: { lang: Lang }) {
  const t = STRINGS[lang];
  const [initial] = useState(recallAddress);
  const [at, setAt] = useState(initial.at);
  const [windowMinutes, setWindowMinutes] = useState(initial.windowMinutes);
  const [query, setQuery] = useState(initial.query);
  const [result, setResult] = useState<RecallResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [includeDropped, setIncludeDropped] = useState(initial.includeDropped);
  const [search, setSearch] = useState<{ query: string; range?: RecallCase }>({ query: initial.query });
  const request = useRef(0);

  const loadCase = useCallback((saved: RecallCase) => {
    setQuery(saved.query);
    setAt(saved.at ?? "");
    setWindowMinutes(saved.window_minutes);
    setIncludeDropped(saved.include_dropped);
    setSearch({ query: saved.query, range: saved });
  }, []);

  useEffect(() => {
    const restore = () => {
      const [, view, caseId] = location.hash.split("?")[0].split("/");
      if (view !== "timeline" || caseId) return;
      const filters = recallAddress();
      setAt(filters.at);
      setWindowMinutes(filters.windowMinutes);
      setQuery(filters.query);
      setIncludeDropped(filters.includeDropped);
      setSearch({ query: filters.query });
    };
    window.addEventListener("hashchange", restore);
    return () => window.removeEventListener("hashchange", restore);
  }, []);

  const fetchRecall = useCallback((search: string, range?: RecallCase | null) => {
    const current = ++request.current;
    const include_dropped = includeDropped ? "true" : undefined;
    setLoading(true);
    setError(null);
    const response = search
      ? api.recallSearch(search, { since: range?.since, until: range?.until, include_dropped })
      : api.recall({ at: at || undefined, window: windowMinutes, include_dropped });
    response.then(value => {
      if (current === request.current) setResult(value);
    }).catch(error => {
      if (current === request.current) setError(errorMessage(error));
    }).finally(() => {
      if (current === request.current) setLoading(false);
    });
  }, [at, windowMinutes, includeDropped]);

  const submit = (text: string, moment = at, minutes = windowMinutes, discarded = includeDropped) => {
    pushRecallAddress({ query: text, at: moment, windowMinutes: minutes, includeDropped: discarded });
    setAt(moment);
    setWindowMinutes(minutes);
    setIncludeDropped(discarded);
    setSearch({ query: text });
  };

  const refresh = useCallback(() => fetchRecall(search.query, search.range), [fetchRecall, search]);
  useEffect(refresh, [refresh]);
  useTurnRefresh(refresh);
  useEditorSnapshot(() => {
    const fields = changedFields({ at: "", window_minutes: 15, query: "", include_dropped: false }, { at, window_minutes: windowMinutes, query, include_dropped: includeDropped });
    return { kind: "recall-form", object_id: null, dirty: Object.keys(fields).length > 0, fields };
  });

  const runSearch = () => submit(query.trim());

  return (
    <div>
      <div className="card" style={{ marginBottom: 16 }}>
        <h3 style={{ marginTop: 0 }}>{t.recall_title}</h3>
        <p style={{ fontSize: 13, color: "var(--text-muted)", marginTop: -4 }}>{t.recall_subtitle}</p>
        <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 10 }}>
          <label style={{ fontSize: 13, color: "var(--text-muted)" }}>
            {t.recall_at}{" "}
            <input type="text" placeholder="16:00 / ayer / -2h" value={at} onChange={(e) => setAt(e.target.value)}
              onKeyDown={(event) => { if (event.key === "Enter") submit(""); }} style={{ width: 140 }} />
          </label>
          <button className="btn btn-ghost" onClick={() => { setQuery(""); submit("", ""); }}>
            {t.recall_now}
          </button>
          <label style={{ fontSize: 13, color: "var(--text-muted)" }}>
            {t.recall_window}{" "}
            <select value={windowMinutes} onChange={(e) => submit(search.query, at, Number(e.target.value))}>
              {[15, 30, 60, 120].map((m) => (
                <option key={m} value={m}>
                  ±{m}m
                </option>
              ))}
            </select>
          </label>
          <label style={{ fontSize: 13, color: "var(--text-muted)" }}>
            <input type="checkbox" checked={includeDropped} onChange={(e) => submit(search.query, at, windowMinutes, e.target.checked)} /> {t.recall_show_dropped}
          </label>
          <button className="btn btn-ghost" onClick={() => submit("")}
            aria-label={lang === "es" ? "Actualizar intervalo" : "Refresh time window"}>
            <RefreshCw size={14} />
          </button>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            type="text"
            placeholder={t.recall_search_placeholder}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && runSearch()}
            style={{ flex: 1, minWidth: 0 }}
          />
          <button className="btn btn-primary" onClick={runSearch}>
            <SearchIcon size={14} /> {t.recall_search_button}
          </button>
        </div>
        {result?.summary?.unavailable && result.summary.unavailable.length > 0 && (
          <div style={{ marginTop: 10, display: "flex", gap: 6, flexWrap: "wrap" }}>
            {result.summary.unavailable.map((u) => (
              <span key={u.id} className="pill paused">
                <span className="dot" />
                {sourceLabel(t, u.id)}: {t.recall_unavailable} ({u.reason})
              </span>
            ))}
          </div>
        )}
      </div>

      {error && <div>
        <EmptyState title={t.load_error} body={error} />
        <button className="btn btn-ghost" onClick={refresh}>{lang === "es" ? "Reintentar" : "Retry"}</button>
      </div>}
      <FamilyMemory lang={lang} query={query.trim()} />
      <RecallCasePanel
        lang={lang}
        result={result}
        includeDropped={includeDropped}
        busy={loading || Boolean(error)}
        onOpen={loadCase}
      />
      {loading && <p role="status">{lang === "es" ? "Buscando…" : "Searching…"}</p>}
      {!error && result?.contradictions && <ContradictionsNote items={result.contradictions} lang={lang} t={t} />}
      {!error && <RecallItemsList result={result} lang={lang} t={t} />}

      <div style={{ marginTop: 16 }}>
        <SourcesCard lang={lang} t={t} onChanged={refresh} />
      </div>
    </div>
  );
}
