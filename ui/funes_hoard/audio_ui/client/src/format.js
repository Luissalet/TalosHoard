import { LOCALE, T } from "./say.js";

const pad = (n) => String(n).padStart(2, "0");

export const KIND_LABEL = { meeting: T("Reunión", "Meeting"), interview: T("Entrevista", "Interview"), note: T("Nota de voz", "Voice note"), other: T("Otro", "Other") };
export const STATUS_LABEL = { recording: T("Grabando", "Recording"), processing: T("Transcribiendo", "Transcribing"), done: T("Lista", "Ready"), failed: T("Error", "Error") };
export const SPEAKER_LABEL = { yo: T("Yo", "Me"), otros: T("Otros", "Others"), S1: T("Voz", "Voice") };
export const speakerName = (name) => SPEAKER_LABEL[name] || (name || "").replace(/^Voz (?=\d+$)/, T("Voz ", "Voice "));
export const SPHERE_LABEL = { personal: "Personal", work: T("Trabajo", "Work"), freelance: T("Autónomo", "Freelance") };

/** «mar, 22 dic», with the words it was said with when they add something. */
export function fmtDue(item) {
  if (!item.due_date) return item.due_text || "";
  const [y, m, d] = item.due_date.split("-").map(Number);
  const date = new Date(y, m - 1, d);
  return date.toLocaleDateString(LOCALE, { weekday: "short", day: "numeric", month: "short", ...(y === new Date().getFullYear() ? {} : { year: "numeric" }) });
}

export function fmtClock(seconds) {
  seconds = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

export function fmtDuration(seconds) {
  seconds = Math.round(seconds || 0);
  if (seconds < 60) return `${seconds} s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min`;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return minutes ? `${hours} h ${minutes} min` : `${hours} h`;
}

export function fmtDateTime(epoch) {
  if (!epoch) return "—";
  const date = new Date(epoch * 1000);
  return date.toLocaleString(LOCALE, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function fmtDay(epoch) {
  if (!epoch) return "—";
  return new Date(epoch * 1000).toLocaleDateString(LOCALE, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

export function fmtBytes(bytes) {
  if (bytes == null) return "—";
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(0)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(1)} GB`;
}

export function localDay(date = new Date()) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
