import React, { useEffect, useRef } from "react";

// «Enlaces de la familia»: every hoard://<app>/<type>/<id> written in a text on screen becomes a compact link
// «app · título» that opens the exact place in the app that owns it. The shared script is served by this app's own
// server at /api/family/uri-links.js (hoard_link.fam_open), which also resolves, describes and opens the URIs (the hub
// refuses browser calls from other origins). Loaded once, on demand: without the route (an old server) the text stays
// as it is.
const SCRIPT = "/api/family/uri-links.js";
let loading = null;

export function loadUriLinks() {
  if (typeof window === "undefined") return Promise.resolve(null);
  if (window.hoardLinks) return Promise.resolve(window.hoardLinks);
  if (!loading) {
    loading = import(/* @vite-ignore */ SCRIPT)
      .then((module) => module.hoardLinks || window.hoardLinks || null)
      .catch(() => { loading = null; return null; });
  }
  return loading;
}

// The same shape the script links (it decides; this only tells whether a text holds any URI at all).
const SEG = "[^\\s/#<>\"'`()\\[\\]{}|\\\\^«»“”]+";
const URI_RE = new RegExp(`(?<![A-Za-z0-9_.+-])hoard://[a-z0-9][a-z0-9_-]{0,63}/${SEG}(?:/${SEG})+(?:#[^\\s<>"'\`()\\[\\]{}|\\\\^«»“”]*)?`, "g");

/** The distinct family URIs written in a text (trailing punctuation is not part of one), at most `max`. */
export function urisIn(text, max = 12) {
  const found = [];
  for (const match of String(text || "").matchAll(URI_RE)) {
    const uri = match[0].replace(/[.,;:!?…*~]+$/, "");
    if (uri && !found.includes(uri)) found.push(uri);
    if (found.length >= max) break;
  }
  return found;
}

function Enhanced({ as: Tag, lang, off, children, ...props }) {
  const ref = useRef(null);
  useEffect(() => {
    if (off) return undefined;
    let live = true;
    let handle = null;
    loadUriLinks().then((links) => {
      if (live && links && ref.current) handle = links.enhance(ref.current, lang ? { lang } : {});
    });
    return () => { live = false; if (handle) handle.disconnect(); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return <Tag ref={ref} data-family-links="" data-hoard-links={off ? "off" : undefined} {...props}>{children}</Tag>;
}

/** A block whose text may hold family URIs. The script splits the text nodes it links, so the block is created again
 * (`version`, by default the text itself) whenever its content changes: React never updates a node the script split.
 * `off`: a private block; nothing is linked and nothing is asked. */
export default function FamilyLinks({ version, as = "div", lang, off = false, children, ...props }) {
  const base = version !== undefined ? String(version) : typeof children === "string" ? children : "";
  return <Enhanced key={`${off ? "off" : "on"}|${base}`} as={as} lang={lang} off={off} {...props}>{children}</Enhanced>;
}

/** Under a field being edited (a textarea is never linked): the family URIs it holds, as links. Nothing without any. */
export function FamilyLinksOf({ text, label, lang, off = false }) {
  const uris = urisIn(text);
  if (!uris.length) return null;
  return (
    <FamilyLinks version={uris.join(" ")} as="p" lang={lang} off={off} className="help mt-1 [overflow-wrap:anywhere]" data-links-of="">
      {`${label}: ${uris.join("  ")}`}
    </FamilyLinks>
  );
}