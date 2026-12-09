export type AgentEventKind = 'turn' | 'task' | 'commit';
export interface AgentEvent {
  ref: string; ts: number; kind: AgentEventKind; source: string; source_id: string;
  agent: string; title: string; status: string; repo: string; session_id?: string; author?: string;
}
export interface AgentDay {
  start: number; end: number; day: string; items: AgentEvent[]; total: number;
  totals: Record<AgentEventKind, number>; has_more: boolean; next_offset: number | null; truncated: boolean;
  sources: Record<string, { ok: boolean; truncated: boolean; reason: string; since?: number | null }>;
}

export interface StatusInfo {
  recording: boolean;
  paused: boolean;
  paused_until: number | null;
  idle_s: number;
  now: number;
  app: string | null;
  title: string | null;
  category: string | null;
  project: string | null;
  kind: string | null;
  since: number | null;
  fts_available: boolean;
  rules_version: number;
  probe_status: string;
  retention_days: number;
}

export interface SpanItem {
  id: number;
  start: number;
  end: number;
  kind: string;
  app: string;
  title: string;
  category: string;
  project: string | null;
  duration_s: number;
  human: string;
}

export interface TimelineResponse {
  start: number;
  end: number;
  human_range: string;
  total: number;
  items: SpanItem[];
  truncated: boolean;
  has_more: boolean;
}

export interface FocusBlock {
  key: string;
  start: number;
  end: number;
  duration_s: number;
  human: string;
}

export interface SummaryResponse {
  start: number;
  end: number;
  human_range: string;
  active_s: number;
  away_s: number;
  by_category: Record<string, number>;
  by_app: Record<string, number>;
  by_project: Record<string, number>;
  first_activity: number | null;
  last_activity: number | null;
  context_switches: number;
  focus_blocks: FocusBlock[];
  longest_focus_block_s: number;
}

export interface SearchItem {
  source: string;
  ref_id: number;
  ts: number;
  text: string;
  /** Window-title hits only: how long that window was open. */
  duration_s?: number;
}

export interface WhereContext {
  project: string | null;
  app: string;
  title: string;
  recent_titles?: string[];
  start: number;
  end: number;
  duration_s: number;
  files: string[];
  commits: { subject: string; sha: string }[];
}

export interface WhereResult { before: number; evidence_limit: string; contexts: WhereContext[] }

export interface ProjectItem {
  project: string;
  time_s: number;
  last_touched: number;
  commits: number;
}

export interface ProjectResume {
  project: string; since: number; until: number; last_activity: number | null;
  active_s: number; found: boolean; evidence_limit: string;
  recent_windows: { app: string; title: string; start: number; end: number; duration_s: number; human: string }[];
  recent_files: { path: string; ts: number; when: string }[];
  recent_commits: { subject: string; sha: string; ts: number; when: string }[];
}

export interface CommitItem {
  id: number;
  ts: number;
  repo: string;
  sha: string;
  subject: string;
  author: string;
}

export interface Job {
  id: string;
  kind: string;
  status: "queued" | "running" | "done" | "error";
  progress: number;
  total: number;
  error: string | null;
  result: Record<string, unknown> | null;
}

export interface FileEventItem {
  id: number;
  path: string;
  ts: number;
  app_hint: string | null;
}

export interface ClassifyRule {
  id: number;
  order_idx: number;
  match_type: string;
  pattern: string;
  category: string;
  project: string | null;
  enabled: number;
}

export interface PrivacyRule {
  id: number;
  kind: string;
  match_type: string;
  pattern: string;
  enabled: number;
}

export interface AgentCall {
  id: number;
  ts: number;
  tool: string;
  args_summary: string;
  duration_ms: number;
  ok: number;
  error: string | null;
}

export interface CommitRepo {
  id: number;
  path: string;
  enabled: number;
  last_scan_ts: number | null;
  last_repo_count: number | null;
}

export interface Resolution {
  capability: string;
  provider: string | null;
  url: string | null;
  model: string | null;
  api: string | null;
  state: "resolved" | "unavailable";
  reason: string;
  details: Record<string, unknown>;
}

export interface BackendStatus {
  capabilities: Record<string, Resolution>;
  only_resident: boolean;
  faustus_url: string | null;
  faustus_token_set: boolean;
  write_my_day_enabled: boolean;
  llm_url_override: string | null;
  llm_model_override: string | null;
}

export interface BackendConfigPatch {
  only_resident?: boolean;
  faustus_url?: string;
  faustus_token?: string;
  capabilities?: Record<string, { url?: string; model?: string }>;
}

export interface RecallItem {
  time: string | null;
  source: string;
  kind: string;
  text: string;
  citation: string;
  ref: Record<string, unknown>;
  status?: string;
  discard_reason?: string;
  kept_citation?: string;
}

export interface FamilyMemoryResult {
  state: "ready" | "cached" | "unavailable";
  items: { uri: string; title: string | null; excerpt: string | null; app: string | null; kind: string | null }[];
}

export type RecallPin = Pick<RecallItem, "source" | "citation" | "time" | "ref">;

export interface RecallCaseInput {
  name: string;
  note: string;
  query: string;
  at?: string;
  since?: string;
  until?: string;
  window_minutes: number;
  include_dropped: boolean;
  pins: RecallPin[];
}

export interface RecallCase extends RecallCaseInput {
  id: string;
  updated_at: number;
}

export interface RecallContradiction {
  kept: { citation: string; time: string | null; source: string; text: string };
  dropped: { citation: string; time: string | null; source: string; text: string };
  rule: string;
  reason: string;
  reason_en: string;
}

export interface RecallUnavailable {
  id: string;
  name: string;
  reason: string;
}

export interface RecallResponse {
  at?: string;
  query?: string;
  window_minutes?: number;
  start?: string;
  end?: string;
  since?: string;
  until?: string;
  items: RecallItem[];
  contradictions?: RecallContradiction[];
  summary: { counts: Record<string, number>; total: number; unavailable: RecallUnavailable[]; dropped_by_contradiction?: number };
}

export interface SourceItem {
  id: string;
  name: string;
  base_url: string;
  token_path: string;
  enabled: boolean;
}

export interface SourceHealthItem {
  id: string;
  name: string;
  base_url: string;
  enabled: boolean;
  ok: boolean;
  reason: string | null;
  detail: Record<string, unknown> | null;
}

export interface DayNarrative {
  day: string;
  text: string | null;
  model: string | null;
  generated_at: number | null;
  enabled: boolean;
  available: boolean;
  reason: string | null;
}

/** Talos's central-memory publishing (served by Talos itself at /api/knowledge, outside this module). */
export type KnowledgeMode = "off" | "file" | "push";
export interface KnowledgeEntry {
  id: string;
  kind: "project_session" | "procedure" | "meeting_minutes";
  title: string;
  started_at: string | null;
  ended_at?: string;
  status: "file" | "sent" | "queued" | "refused";
}
export interface KnowledgeStatus {
  publish: KnowledgeMode;
  published: number;
  pending: number;
  refused: number;
  last_error: string;
  entries: KnowledgeEntry[];
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const data = await res.json();
      message = data?.message || data?.detail?.message || message;
    } catch {
      /* ignore */
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

function qs(params: Record<string, string | number | undefined>): string {
  const parts: string[] = [];
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== "") parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`);
  }
  return parts.length ? `?${parts.join("&")}` : "";
}

export const api = {
  agentsDay: (params: { day: string; limit?: number; offset?: number; kind?: AgentEventKind }) =>
    req<AgentDay>('GET', `/activity/api/agents/day${qs(params)}`),
  status: () => req<StatusInfo>("GET", "/activity/api/status"),
  timeline: (params: { day?: string; start?: string; end?: string; min_minutes?: number; limit?: number; offset?: number }) =>
    req<TimelineResponse>("GET", `/activity/api/timeline${qs(params)}`),
  summary: (params: { day?: string; start?: string; end?: string }) =>
    req<SummaryResponse>("GET", `/activity/api/summary${qs(params)}`),
  week: (start?: string) => req<{ days: (SummaryResponse & { date: string })[] }>("GET", `/activity/api/week${qs({ start })}`),
  search: (query: string, params: { since?: string; until?: string; limit?: number }) =>
    req<{ query: string; items: SearchItem[]; truncated: boolean }>("GET", `/activity/api/search${qs({ query, ...params })}`),
  commits: (params: { since?: string; limit?: number }) =>
    req<{ items: CommitItem[]; truncated: boolean }>("GET", `/activity/api/commits${qs(params)}`),
  job: (id: string) => req<Job>("GET", `/activity/api/jobs/${id}`),
  recentFiles: (params: { since?: string; limit?: number }) =>
    req<{ items: FileEventItem[]; truncated: boolean }>("GET", `/activity/api/recent-files${qs(params)}`),
  projects: (params: { since?: string; limit?: number }) =>
    req<{ items: ProjectItem[]; truncated: boolean }>("GET", `/activity/api/projects${qs(params)}`),
  projectResume: (params: { project: string; days: number; limit: number }) =>
    req<ProjectResume>("POST", "/activity/api/projects/resume", params),
  whereWasI: (params: { before?: string; contexts?: number; all_categories?: boolean }) =>
    req<WhereResult>("GET", `/activity/api/where-was-i${qs({ ...params, all_categories: params.all_categories === undefined ? undefined : String(params.all_categories) })}`),
  agentCalls: (limit = 50) => req<{ items: AgentCall[] }>("GET", `/activity/api/agent-calls${qs({ limit })}`),

  classifyRules: () => req<{ items: ClassifyRule[]; categories: string[] }>("GET", "/activity/api/classify/rules"),
  addClassifyRule: (rule: Partial<ClassifyRule>) => req("POST", "/activity/api/classify/rules", rule),
  updateClassifyRule: (id: number, rule: Partial<ClassifyRule>) => req("PUT", `/activity/api/classify/rules/${id}`, rule),
  deleteClassifyRule: (id: number) => req("DELETE", `/activity/api/classify/rules/${id}`),
  reorderClassifyRules: (order: number[]) => req("POST", "/activity/api/classify/reorder", { order }),
  previewClassifyRule: (rule: Partial<ClassifyRule>) =>
    req<{ would_change: number; sample_size: number }>("POST", "/activity/api/classify/preview", rule),
  reapplyClassifyRules: () => req<{ job_id: string }>("POST", "/activity/api/classify/reapply"),

  privacyRules: () => req<{ items: PrivacyRule[] }>("GET", "/activity/api/privacy/rules"),
  addPrivacyRule: (rule: { kind: string; match_type: string; pattern: string; enabled?: boolean }) =>
    req("POST", "/activity/api/privacy/rules", rule),
  deletePrivacyRule: (id: number) => req("DELETE", `/activity/api/privacy/rules/${id}`),
  pause: (minutes: number) => req<{ paused: boolean; until: number }>("POST", "/activity/api/privacy/pause", { minutes }),
  pauseUntilResumed: () => req<{ paused: boolean }>("POST", "/activity/api/privacy/pause-until-resumed"),
  resume: () => req<{ paused: boolean }>("POST", "/activity/api/privacy/resume"),
  getRetention: () => req<{ days: number }>("GET", "/activity/api/privacy/retention"),
  setRetention: (days: number) => req<{ days: number }>("PUT", "/activity/api/privacy/retention", { days }),
  deleteRange: (start: number, end: number) =>
    req<{ deleted: Record<string, number> }>("POST", "/activity/api/privacy/delete-range", { start, end }),
  exportUrl: (start?: number, end?: number) => `/activity/api/privacy/export${qs({ start, end })}`,
  exportCsvUrl: (start?: number, end?: number) => `/activity/api/privacy/export.csv${qs({ start, end })}`,

  commitRepos: () => req<{ items: CommitRepo[] }>("GET", "/activity/api/commit-repos"),
  addCommitRepo: (path: string) => req("POST", "/activity/api/commit-repos", { path, enabled: true }),
  deleteCommitRepo: (id: number) => req("DELETE", `/activity/api/commit-repos/${id}`),
  commitAuthors: () => req<{ authors: string[] }>("GET", "/activity/api/commit-authors"),
  setCommitAuthors: (authors: string[]) => req<{ authors: string[] }>("PUT", "/activity/api/commit-authors", { authors }),

  backendStatus: () => req<BackendStatus>("GET", "/activity/api/backend"),
  saveBackendConfig: (patch: BackendConfigPatch) =>
    req<{ saved: boolean; faustus_token_set: boolean }>("PUT", "/activity/api/backend/config", patch),
  recheckBackend: () => req<{ ok: boolean }>("POST", "/activity/api/backend/recheck"),

  dayNarrative: (day?: string) => req<DayNarrative>("GET", `/activity/api/day-narrative${qs({ day })}`),
  generateDayNarrative: (day?: string, force = false) =>
    req<{ day: string; text: string; model: string | null; generated_at: number; cached: boolean }>(
      "POST",
      "/activity/api/day-narrative",
      { day, force },
    ),
  knowledgeStatus: () => req<KnowledgeStatus>("GET", "/api/knowledge"),
  publishDaySummary: (body: { day: string; project: string; title: string }) =>
    req<{ id: string; uri: string; push: { status: string } | null }>("POST", "/api/knowledge/summaries/publish", body),
  unpublishSummary: (id: string) => req<{ removed: boolean }>("POST", "/api/knowledge/summaries/unpublish", { id }),
  writeMyDaySetting: () => req<{ enabled: boolean }>("GET", "/activity/api/settings/write-my-day"),
  setWriteMyDaySetting: (enabled: boolean) => req<{ enabled: boolean }>("PUT", "/activity/api/settings/write-my-day", { enabled }),
  meetingsAwaySetting: () => req<{ minutes: number }>("GET", "/activity/api/settings/meetings-away"),
  setMeetingsAwaySetting: (minutes: number) => req<{ minutes: number }>("PUT", "/activity/api/settings/meetings-away", { minutes }),

  recall: (params: { at?: string; window?: number; sources?: string; limit_per_source?: number; include_dropped?: string }) =>
    req<RecallResponse>("GET", `/activity/api/recall${qs(params)}`),
  recallSearch: (query: string, params: { since?: string; until?: string; sources?: string; limit_per_source?: number; include_dropped?: string }) =>
    req<RecallResponse>("GET", `/activity/api/recall/search${qs({ query, ...params })}`),
  recallFamilySearch: (query: string, sphere: string, project: string) =>
    req<FamilyMemoryResult>("POST", "/activity/api/recall/family", { query, sphere, project }),
  recallCases: () => req<{ items: RecallCase[] }>("GET", "/activity/api/recall/cases"),
  saveRecallCase: (body: RecallCaseInput & { id?: string }) =>
    req<RecallCase>("POST", "/activity/api/recall/cases", body),
  deleteRecallCase: (id: string) =>
    req<{ id: string }>("DELETE", "/activity/api/recall/cases/" + encodeURIComponent(id)),
  sources: () => req<{ items: SourceItem[] }>("GET", "/activity/api/sources"),
  updateSource: (id: string, patch: Partial<Pick<SourceItem, "base_url" | "enabled" | "name" | "token_path">>) =>
    req<SourceItem>("PUT", `/activity/api/sources/${encodeURIComponent(id)}`, patch),
  sourcesHealth: () => req<{ sources: SourceHealthItem[] }>("GET", "/activity/api/sources/health"),
};

export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s > 0 && s < 60) return "<1m"; // a 12-second blip is not "0m"
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

/**
 * Locale for dates and times: the browser's own when it matches the
 * interface language (so an en-GB or es-MX user keeps their clock format),
 * otherwise the European variant of that language.
 */
export function localeFor(lang: string): string {
  try {
    const nav = navigator.language || "";
    // A POSIX-style value ("en-US@posix", seen on a Linux box with LANG=C)
    // is not a BCP 47 tag: toLocaleTimeString would throw and blank the app.
    if (nav.toLowerCase().startsWith(lang) && Intl.DateTimeFormat.supportedLocalesOf([nav]).length) return nav;
  } catch {
    /* ignore */
  }
  return lang === "es" ? "es-ES" : "en-GB";
}

export function formatClock(ts: number, lang?: string): string {
  return new Date(ts * 1000).toLocaleTimeString(lang ? localeFor(lang) : [], { hour: "2-digit", minute: "2-digit" });
}

/** "Tuesday, 22 September" in the interface language (first letter capitalised). */
export function formatLongDate(ts: number, lang: string): string {
  const text = new Date(ts * 1000).toLocaleDateString(localeFor(lang), { weekday: "long", day: "numeric", month: "long" });
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** YYYY-MM-DD for a local calendar day (what the API and <input type=date> use). */
export function isoDay(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Parse YYYY-MM-DD as a *local* date (new Date("2026-09-21") is UTC midnight). */
export function parseIsoDay(day: string): Date {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d);
}

export function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}
