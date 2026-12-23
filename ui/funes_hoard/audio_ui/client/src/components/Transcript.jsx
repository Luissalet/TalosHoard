import React, { useEffect, useRef, useState } from "react";
import { fmtClock, SPEAKER_LABEL } from "../format.js";

function LineEditor({ line, names, onSave, onClose }) {
  const [who, setWho] = useState(SPEAKER_LABEL[line.speaker] || line.speaker);
  const [text, setText] = useState(line.text);
  const submit = (e) => {
    e.preventDefault();
    const change = { id: line.id };
    if (text.trim() && text.trim() !== line.text) change.text = text.trim();
    if (who.trim() && who.trim() !== (SPEAKER_LABEL[line.speaker] || line.speaker)) change.speaker = who.trim();
    if (Object.keys(change).length > 1) onSave(change);
    else onClose();
  };
  return (
    <form className="grid gap-2 rounded-md border p-3" style={{ borderColor: "var(--accent)" }} onSubmit={submit} onKeyDown={(e) => e.key === "Escape" && onClose()} data-line-editor={line.id}>
      <label className="grid gap-1"><span className="help">Quién lo dice</span>
        <input className="field field-sm" style={{ maxWidth: 220 }} list="voces-sesion" maxLength={60} value={who} onChange={(e) => setWho(e.target.value)} />
      </label>
      <textarea className="field" rows={2} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} aria-label="Lo que dice" autoFocus />
      <datalist id="voces-sesion">{names.map((n) => <option key={n} value={SPEAKER_LABEL[n] || n} />)}</datalist>
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn btn-sm btn-primary" disabled={!text.trim()}>Guardar</button>
        <button type="button" className="btn btn-sm" onClick={onClose}>Cancelar</button>
        <button type="button" className="btn btn-sm btn-danger ml-auto" onClick={() => onSave({ id: line.id, text: "" })}>Quitar la línea</button>
      </div>
    </form>
  );
}

/** Segment list with channel colours; click → onSeek(start_s); follows `currentTime` and auto-scrolls when `follow`.
 * With `onCorrect` each line can be corrected or taken out. */
export default function Transcript({ segments, currentTime = null, onSeek, follow = false, highlight = "", onCorrect }) {
  const [editing, setEditing] = useState(null);
  const box = useRef(null);
  const activeId = currentTime == null ? null : (segments.find((s) => currentTime >= s.start_s && currentTime < Math.max(s.end_s, s.start_s + 0.5)) || {}).id;

  useEffect(() => {
    if (!follow || !box.current) return;
    box.current.scrollTop = box.current.scrollHeight;
  }, [segments.length, follow]);

  useEffect(() => {
    if (activeId == null || !box.current) return;
    const el = box.current.querySelector(`[data-id="${activeId}"]`);
    // Only the transcript's own box scrolls: the page stays where the reader is.
    if (el) {
      const top = el.offsetTop - box.current.offsetTop;
      if (top < box.current.scrollTop || top + el.offsetHeight > box.current.scrollTop + box.current.clientHeight) box.current.scrollTop = Math.max(0, top - 40);
    }
  }, [activeId]);

  if (!segments.length) return <p className="help px-2 py-6 text-center">Todavía no hay texto.</p>;
  const names = [...new Set(segments.map((s) => s.speaker))];
  return (
    <div className="transcript" ref={box}>
      {segments.map((seg) => (onCorrect && editing === seg.id ? (
        <LineEditor key={seg.id} line={seg} names={names} onClose={() => setEditing(null)} onSave={(change) => { setEditing(null); onCorrect(change); }} />
      ) : (
        <div
          key={seg.id}
          data-id={seg.id}
          className={`seg seg-${seg.speaker} ${seg.live ? "live" : ""} ${onCorrect ? "seg-edit" : ""}`}
          aria-current={seg.id === activeId ? "true" : undefined}
          onClick={() => onSeek && onSeek(seg.start_s)}
          role={onSeek ? "button" : undefined}
          tabIndex={onSeek ? 0 : undefined}
          onKeyDown={(e) => e.key === "Enter" && e.target === e.currentTarget && onSeek && onSeek(seg.start_s)}
        >
          <span className="t num">{fmtClock(seg.start_s)}</span>
          <span className="who">{SPEAKER_LABEL[seg.speaker] || seg.speaker}</span>
          <span className="text min-w-0 break-words">{highlight ? mark(seg.text, highlight) : seg.text}</span>
          {onCorrect && <button type="button" className="btn-link text-[12px]" aria-label={`Corregir la línea de ${fmtClock(seg.start_s)}`} onClick={(e) => { e.stopPropagation(); setEditing(seg.id); }}>Corregir</button>}
        </div>
      )))}
    </div>
  );
}

function mark(text, words) {
  const terms = words.split(/\s+/).filter((w) => w.length >= 2);
  if (!terms.length) return text;
  const pattern = new RegExp(`(${terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text.split(pattern).map((part, index) => (pattern.test(part) ? <mark key={index}>{part}</mark> : part));
}
