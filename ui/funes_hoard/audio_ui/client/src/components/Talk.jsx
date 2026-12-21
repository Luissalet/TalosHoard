import React, { memo, useEffect, useRef, useState } from "react";
import { fmtClock, speakerName } from "../format.js";
import { T } from "../say.js";

function Editor({ line, names, onSave, onClose }) {
  const [text, setText] = useState(line.text);
  const [who, setWho] = useState(speakerName(line.speaker));
  const box = useRef(null);
  useEffect(() => { const el = box.current; el.style.height = "auto"; el.style.height = `${el.scrollHeight + 2}px`; }, [text]);
  const save = () => {
    const change = { id: line.id };
    if (text.trim() !== line.text) change.text = text.trim();
    if (who.trim() && who.trim() !== speakerName(line.speaker)) change.speaker = who.trim();
    if (Object.keys(change).length > 1) onSave(change); else onClose();
  };
  const press = (e) => {
    e.stopPropagation();
    if (e.key === "Escape") onClose();
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); save(); }
  };
  return (
    <div className="a-corrige" onKeyDown={press}>
      <input className="h-campo" list="a-voces" value={who} maxLength={60} onChange={(e) => setWho(e.target.value)} aria-label={T("Quién lo dice", "Who says it")} />
      <textarea ref={box} className="h-campo" autoFocus rows={1} maxLength={4000} value={text} onChange={(e) => setText(e.target.value)} aria-label={T("Lo que dice", "What it says")} />
      <div>
        <button type="button" className="h-btn h-btn-1 h-btn-s" onClick={save}>{text.trim() ? T("Guardar", "Save") : T("Quitar la línea", "Remove the line")}</button>
        <button type="button" className="h-btn h-btn-0 h-btn-s" onClick={onClose}>{T("Cancelar", "Cancel")}</button>
      </div>
      <datalist id="a-voces">{names.map((n) => <option key={n} value={speakerName(n)} />)}</datalist>
    </div>
  );
}

const Line = memo(function Line({ line, first, active, onSeek, onEdit }) {
  return (
    <div className={`a-linea ${first ? "a-turno" : ""} ${line.live ? "live" : ""}`} data-id={line.id} data-proposal-path={`lines/${line.id}`} aria-current={active ? "true" : undefined}
      onClick={() => onSeek && !window.getSelection()?.toString() && onSeek(line.start_s)} onDoubleClick={() => onEdit && onEdit(line.id)}>
      <button type="button" className="num" disabled={!onSeek} aria-label={T(`Ir al ${fmtClock(line.start_s)}`, `Go to ${fmtClock(line.start_s)}`)}>{fmtClock(line.start_s)}</button>
      <b>{first ? speakerName(line.speaker) : ""}</b>
      <p data-proposal-path={`lines/${line.id}/text`}>{line.text}</p>
      {onEdit && (
        <button type="button" className="h-btn h-btn-0 h-btn-i h-btn-s a-lapiz" aria-label={T("Corregir esta línea", "Correct this line")} title={T("Corregir", "Correct")} onClick={(e) => { e.stopPropagation(); onEdit(line.id); }}>
          <svg className="h-ic" viewBox="0 0 16 16"><path d="M3 13l.6-2.8L10.8 3a1.2 1.2 0 0 1 1.7 0l.5.5a1.2 1.2 0 0 1 0 1.7L5.8 12.4z" /></svg>
        </button>
      )}
    </div>
  );
});

/** What was said, by turns. A click goes to that second; a double click corrects the line. */
export default function Talk({ segments, chapters, time = null, playing = false, follow = false, onSeek, onCorrect }) {
  const box = useRef(null);
  const [editing, setEditing] = useState(null);
  const active = time == null ? null : segments.findLast((s) => time >= s.start_s - 0.05 && time < Math.max(s.end_s, s.start_s + 0.5));
  const activeId = active ? active.id : null;
  useEffect(() => { if (follow && box.current) box.current.scrollTop = box.current.scrollHeight; }, [segments.length, follow]);
  useEffect(() => {
    if (activeId == null || !box.current || editing) return;
    const el = box.current.querySelector(`[data-id="${activeId}"]`);
    if (!el) return;
    const area = box.current.getBoundingClientRect();
    const own = el.getBoundingClientRect();
    if (own.top < area.top + 8 || own.bottom > area.bottom - 60) box.current.scrollTo({ top: box.current.scrollTop + own.top - area.top - area.height * 0.3, behavior: playing ? "smooth" : "auto" });
  }, [activeId]); // eslint-disable-line react-hooks/exhaustive-deps
  const names = [...new Set(segments.map((s) => s.speaker))];
  const pending = [...(chapters || [])];
  return (
    <div className="a-habla h-rueda" ref={box} data-look="content">
      {segments.map((line, i) => {
        const heads = [];
        while (pending.length && pending[0].start_s <= line.start_s + 0.01) heads.push(pending.shift());
        const first = !i || heads.length > 0 || segments[i - 1].speaker !== line.speaker;
        return (
          <React.Fragment key={line.id}>
            {heads.map((c) => <h2 key={c.start_s}>{c.title}</h2>)}
            {editing === line.id
              ? <Editor line={line} names={names} onClose={() => setEditing(null)} onSave={(change) => { setEditing(null); onCorrect(change); }} />
              : <Line line={line} first={first} active={line.id === activeId} onSeek={onSeek} onEdit={onCorrect ? setEditing : null} />}
          </React.Fragment>
        );
      })}
    </div>
  );
}
