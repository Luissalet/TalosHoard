import React, { useMemo } from "react";
import { fmtClock, SPEAKER_LABEL } from "../format.js";

/** Who speaks when: a lane for each voice on the clock of the meeting, and another for what was on the screen and what was copied. */
export default function Lanes({ segments, moments, duration, time, onSeek }) {
  const total = Math.max(duration || 0, segments.length ? segments[segments.length - 1].end_s : 0);
  const voices = useMemo(() => {
    const found = new Map();
    for (const line of segments) {
      const spans = found.get(line.speaker) || [];
      const last = spans.at(-1);
      // Lines that follow each other closely are one stretch: a long meeting has thousands of them.
      if (last && line.start_s - last.to < total / 400) last.to = Math.max(last.to, line.end_s);
      else spans.push({ from: line.start_s, to: line.end_s });
      found.set(line.speaker, spans);
    }
    return [...found];
  }, [segments, total]);
  const windows = moments?.windows || [];
  const marks = [...(moments?.copies || []).map((c) => ({ at: c.at, text: c.text })), ...(moments?.files || []).map((f) => ({ at: f.at, text: f.name }))];
  if (!total || (voices.length < 2 && !windows.length && !marks.length)) return null;
  const place = (from, to) => ({ left: `${(from / total) * 100}%`, width: `${((Math.min(to, total) - from) / total) * 100}%` });
  const press = (e) => {
    const area = e.currentTarget.getBoundingClientRect();
    onSeek(Math.max(0, Math.min(1, (e.clientX - area.left) / area.width)) * total);
  };
  return (
    <section className="lanes" aria-label="Quién habla en cada momento">
      {voices.map(([name, spans]) => {
        const said = spans.reduce((sum, s) => sum + s.to - s.from, 0);
        return (
          <React.Fragment key={name}>
            <span className="help lane-name" title={SPEAKER_LABEL[name] || name}>{SPEAKER_LABEL[name] || name}</span>
            <div className="lane" data-voice={name} onClick={press} title={`${SPEAKER_LABEL[name] || name}: ${fmtClock(said)}`}>
              {spans.map((s) => <i key={s.from} className={time >= s.from && time < s.to ? "now" : ""} style={place(s.from, s.to)} />)}
              <span className="cursor" style={{ left: `${Math.min(1, time / total) * 100}%` }} />
            </div>
          </React.Fragment>
        );
      })}
      {(windows.length > 0 || marks.length > 0) && (
        <>
          <span className="help lane-name">En pantalla</span>
          <div className="lane lane-screen" onClick={press}>
            {windows.map((w) => (
              <button key={w.at} type="button" style={place(w.at, w.to)} aria-current={time >= w.at && time < w.to ? "true" : undefined} title={`${fmtClock(w.at)} · ${w.title || w.app}`} onClick={(e) => { e.stopPropagation(); onSeek(w.at); }}>{w.title || w.app}</button>
            ))}
            {marks.map((m, index) => <button key={`m${index}`} type="button" className="mark" style={{ left: `${(m.at / total) * 100}%` }} title={`${fmtClock(m.at)} · ${m.text}`} aria-label={`${fmtClock(m.at)} · ${m.text}`} onClick={(e) => { e.stopPropagation(); onSeek(m.at); }} />)}
            <span className="cursor" style={{ left: `${Math.min(1, time / total) * 100}%` }} />
          </div>
        </>
      )}
    </section>
  );
}
