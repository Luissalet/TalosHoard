import { useCallback, useEffect, useState } from "react";
import { api, errorMessage, type RecallCase, type RecallPin, type RecallResponse } from "../api";
import type { Lang } from "../i18n";
import "./RecallCasePanel.css";

const COPY = {
  es: {
    title: "Investigaciones",
    loading: "Cargando investigaciones…",
    empty: "Todavía no hay investigaciones guardadas.",
    missing: "La investigación ya no está disponible.",
    create: "Guardar como investigación",
    name: "Nombre de la investigación",
    note: "Notas",
    pins: "Evidencias fijadas",
    missingPin: "Fuera de los resultados actuales",
    removePin: "Quitar evidencia",
    pin: "Fijar evidencia",
    save: "Guardar investigación",
    remove: "Quitar investigación",
    cancel: "Cancelar",
    close: "Cerrar investigación",
    retry: "Reintentar",
  },
  en: {
    title: "Investigations",
    loading: "Loading investigations…",
    empty: "No saved investigations yet.",
    missing: "This investigation is no longer available.",
    create: "Save as investigation",
    name: "Investigation name",
    note: "Notes",
    pins: "Pinned evidence",
    missingPin: "Outside the current results",
    removePin: "Unpin evidence",
    pin: "Pin evidence",
    save: "Save investigation",
    remove: "Remove investigation",
    cancel: "Cancel",
    close: "Close investigation",
    retry: "Retry",
  },
};

function pinKey(pin: RecallPin): string {
  return JSON.stringify([pin.source, pin.ref.id, pin.ref.session_id, pin.ref.start_s, pin.citation]);
}

function caseId(): string {
  const fragment = window.location.hash.split("?")[0].split("/")[2] ?? "";
  try { return decodeURIComponent(fragment); } catch { return ""; }
}

export function RecallCasePanel({ lang, result, includeDropped, busy, onOpen }: {
  lang: Lang;
  result: RecallResponse | null;
  includeDropped: boolean;
  busy: boolean;
  onOpen: (item: RecallCase) => void;
}) {
  const t = COPY[lang];
  const [items, setItems] = useState<RecallCase[] | null>(null);
  const [id, setId] = useState(caseId);
  const [draft, setDraft] = useState<Pick<RecallCase, "name" | "note" | "pins"> | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const active = items?.find(item => item.id === id);

  const load = useCallback(() => {
    setError("");
    api.recallCases().then(value => setItems(value.items)).catch(error => setError(errorMessage(error)));
  }, []);

  useEffect(() => {
    load();
    const updateId = () => setId(caseId());
    window.addEventListener("hashchange", updateId);
    return () => window.removeEventListener("hashchange", updateId);
  }, [load]);

  useEffect(() => {
    if (active) {
      setDraft({ name: active.name, note: active.note, pins: active.pins });
      onOpen(active);
    } else if (items) {
      setDraft(null);
    }
  }, [active, items, onOpen]);

  const save = async () => {
    if (!draft || !result || !draft.name.trim()) return;
    setError("");
    setSaving(true);
    try {
      const updated = await api.saveRecallCase({
        ...draft, id: active?.id, name: draft.name.trim(),
        query: result.query || "", at: result.at, since: result.since, until: result.until,
        window_minutes: result.window_minutes ?? 15, include_dropped: includeDropped,
      });
      setItems(current => [updated, ...(current ?? []).filter(item => item.id !== updated.id)]);
      window.location.hash = "#/timeline/" + encodeURIComponent(updated.id);
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!active) return;
    setError("");
    setSaving(true);
    try {
      await api.deleteRecallCase(active.id);
      setItems(current => (current ?? []).filter(item => item.id !== active.id));
      window.location.hash = "#/timeline";
    } catch (error) {
      setError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  };

  const [evidence, setEvidence] = useState("");
  const results = result?.items ?? [];
  const selected = results.find(item => pinKey(item) === evidence);
  const pins = draft?.pins ?? [];
  const knownPins = new Set(pins.map(pinKey));

  return (
    <section className="recall-cases" aria-label={t.title}>
      <h3>{t.title}</h3>
      {error && <p role="alert">{error} <button type="button" className="btn btn-ghost" onClick={load}>{t.retry}</button></p>}
      {items?.length ? <ul className="recall-case-list">{items.map(item => (
        <li key={item.id} data-hoard-thing={`hoard://talos/investigation/${item.id}`} data-hoard-type="collection" data-hoard-title={item.name}><a href={"#/timeline/" + encodeURIComponent(item.id)}
          aria-current={item.id === id ? "page" : undefined}>{item.name}</a></li>
      ))}</ul> : <p role="status">{items ? t.empty : t.loading}</p>}
      {items && id && !active && <p role="status">{t.missing}</p>}
      {!draft && <button className="btn btn-ghost" disabled={!items || !result || busy}
        onClick={() => setDraft({ name: result?.query ?? "", note: "", pins: [] })}>{t.create}</button>}
      {draft && <form className="recall-case-editor" onSubmit={event => { event.preventDefault(); void save(); }}>
        <label>{t.name}<input required value={draft.name} onChange={event => setDraft({ ...draft, name: event.target.value })} /></label>
        <label>{t.note}<textarea value={draft.note} rows={2} onChange={event => setDraft({ ...draft, note: event.target.value })} /></label>
        {results.some(item => !knownPins.has(pinKey(item))) && <div className="recall-case-actions">
          <select aria-label={t.pin} value={evidence} onChange={event => setEvidence(event.target.value)}>
            <option value="">{t.pin}</option>
            {results.filter(item => !knownPins.has(pinKey(item))).map(item => (
              <option key={pinKey(item)} value={pinKey(item)}>{item.text.slice(0, 100)} · {item.citation}</option>
            ))}
          </select>
          <button type="button" className="btn btn-ghost" disabled={!selected} onClick={() => {
            if (!selected) return;
            const { source, citation, time, ref } = selected;
            setDraft({ ...draft, pins: [...pins, { source, citation, time, ref }] });
            setEvidence("");
          }}>{t.pin}</button>
        </div>}
        {pins.length > 0 && <div>
          <strong>{t.pins}</strong>
          <ul className="recall-case-list">{pins.map(pin => {
            const index = results.findIndex(item => pinKey(item) === pinKey(pin));
            return <li key={pinKey(pin)}>
              {index >= 0 ? <button type="button" className="btn btn-ghost"
                onClick={() => document.getElementById("recall-result-" + index)?.focus()}>{pin.citation}</button> :
                <span>{pin.citation} · {t.missingPin}</span>}
              <button type="button" className="btn btn-ghost"
                onClick={() => setDraft({ ...draft, pins: pins.filter(item => pinKey(item) !== pinKey(pin)) })}>{t.removePin}</button>
            </li>;
          })}</ul>
        </div>}
        <div className="recall-case-actions">
          <button type="submit" className="btn btn-primary" disabled={saving || busy}>{t.save}</button>
          {active ? <>
            <a href="#/timeline">{t.close}</a>
            <button type="button" className="btn btn-ghost" disabled={saving} onClick={remove}>{t.remove}</button>
          </> : <button type="button" className="btn btn-ghost" onClick={() => setDraft(null)}>{t.cancel}</button>}
        </div>
      </form>}
    </section>
  );
}
