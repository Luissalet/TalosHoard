// Words in the language of the page (frame.js sets it before the app starts) and small things every page shares.
import { useEffect, useRef } from "react";

export const en = typeof document !== "undefined" && document.documentElement.lang === "en";
export const T = (es, english) => (en ? english : es);
export const LOCALE = en ? "en-GB" : "es-ES";

/** A short notice with something to press; the family's own when its script is there. */
export function notice(text, actions = []) {
  if (!window.hoardGestures?.toast) return false;
  window.hoardGestures.toast(text, { actions: actions.map((a) => ({ ...a, title: { es: a.title, en: a.title } })), ms: actions.length ? 8000 : 4000 });
  return true;
}

/** What this page can do from Ctrl K while it is open. `list` is read again each time the palette asks. */
export function useActions(list) {
  const latest = useRef(list);
  latest.current = list;
  const count = list.length;
  useEffect(() => {
    const known = (window.hoardGestures = window.hoardGestures || {});
    const mine = Array.from({ length: count }, (_, i) => ({
      get id() { return `talos-${latest.current[i]?.id}`; },
      get title() { return latest.current[i]?.title; },
      get keywords() { return latest.current[i]?.keywords; },
      weight: 3,
      when: () => !!latest.current[i] && latest.current[i].when !== false,
      run: () => latest.current[i].run(),
    }));
    known.actions = [...mine, ...(known.actions || [])];
    return () => { known.actions = known.actions.filter((a) => !mine.includes(a)); };
  }, [count]);
}

/** Arrow keys over a list of rows: gives the onKeyDown of the box that scrolls. */
export function useArrows(rows, current, pick, open) {
  return (e) => {
    if (e.target.closest("input,textarea,select,button,a") && e.target !== e.currentTarget && !["ArrowDown", "ArrowUp"].includes(e.key)) return;
    if (e.key === "Enter" && current) { open?.(current); return; }
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!step || !rows.length || e.target.matches("textarea,select,input:not([type=checkbox])")) return;
    e.preventDefault();
    const next = rows[Math.max(0, Math.min(rows.length - 1, rows.indexOf(current) + step))];
    pick(next);
    requestAnimationFrame(() => document.querySelector('[data-elegida]')?.scrollIntoView({ block: "nearest" }));
  };
}
