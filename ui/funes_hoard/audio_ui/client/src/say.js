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
      get id() { return `audio-${latest.current[i]?.id}`; },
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

/** The changes an agent left apart for one thing, marked on the elements that show them. */
export function useProposals(root, uri, onApplied, ready = true) {
  const latest = useRef(onApplied);
  latest.current = onApplied;
  useEffect(() => {
    if (!ready) return undefined;
    let live = true;
    let handle = null;
    import(/* @vite-ignore */ `${window.location.origin}/api/family/proposals.js`)
      .then(() => { if (live && root.current) handle = window.hoardProposals.watch(root.current, { uri }); })
      .catch(() => {});
    const applied = (event) => { if (event.detail?.uri === uri) latest.current(); };
    document.addEventListener("hoard-proposal-applied", applied);
    return () => { live = false; handle?.disconnect(); document.removeEventListener("hoard-proposal-applied", applied); };
  }, [uri, ready]); // eslint-disable-line react-hooks/exhaustive-deps
}
