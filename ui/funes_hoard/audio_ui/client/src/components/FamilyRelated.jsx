import React, { useEffect } from "react";
import { en } from "../say.js";

// «Relacionado en la familia»: the family's shared <hoard-related> element. Talos serves it at /api/family/related.js
// (outside /audio) and answers /api/family/related itself; its server decides the scope from the minutes' uri, so the
// page never sends one. Loaded once, on demand: without Talos (the audio module on its own) the tag stays empty.
const SCRIPT = "/api/family/related.js";
const PRIVATE_TAGS = ["privado", "privada", "private"];
const RELATED_TEXT_ID = "minutes-related-text";
/** What the panel says while nothing is asked (a private session, minutes being rewritten). */
export const PRIVATE_LABEL = "Acta privada o en revisión: no se consulta en la familia.";
let loading = null;

const fold = (value) => String(value || "").normalize("NFKD").replace(/\p{M}/gu, "").trim().toLowerCase();

/** A session tagged «privado», «privada» or «private» is private: nothing is asked about its minutes. */
export const isPrivateSession = (session) => (session && session.tags || []).some((tag) => PRIVATE_TAGS.includes(fold(tag)));

export function loadRelatedElement() {
  if (typeof window === "undefined" || !window.customElements || window.customElements.get("hoard-related")) return;
  if (!loading) loading = import(/* @vite-ignore */ SCRIPT).catch(() => { loading = null; });
}

/** What the other apps of the family know about these final minutes. Only what Talos would publish of them is read
 * (summary, decisions, open questions; never the actions, names or transcript), and nothing at all while they are
 * being rewritten or when the session is private: the element then carries data-private and asks nothing (it watches
 * that attribute, so one element serves the whole page; the server also declines private or unfinished minutes). */
export default function MinutesRelated({ session, minutes, generating }) {
  useEffect(loadRelatedElement, []);
  if (!session || !minutes) return null;
  const isPrivate = isPrivateSession(session) || !!generating;
  const uri = `hoard://talos/digest/meeting-${session.id}`;
  const text = [minutes.summary, ...(minutes.decisions || []), ...(minutes.open_questions || [])].filter(Boolean).join("\n");
  return (
    <div className="grid min-w-0 gap-1" data-related-for="minutes">
      <div id={RELATED_TEXT_ID} hidden>{isPrivate ? "" : text}</div>
      <hoard-related
        uri={uri}
        item-title={session.title || "Acta"}
        private-label={PRIVATE_LABEL}
        text-from={`#${RELATED_TEXT_ID}`}
        lang={en ? "en" : "es"}
        limit="6"
        data-private={isPrivate ? "" : undefined}
      />
    </div>
  );
}
