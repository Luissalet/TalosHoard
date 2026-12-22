// Thin fetch wrapper: JSON in/out, `{ error }` bodies become exceptions.
async function request(method, path, { params, body, form } = {}) {
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(params || {})) {
    if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, value);
  }
  const response = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: form !== undefined ? form : body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { error: text };
  }
  if (!response.ok) throw new Error((data && data.error) || `Error ${response.status}`);
  return data;
}

export const api = {
  status: () => request("GET", "/audio/api/status"),
  devices: () => request("GET", "/audio/api/devices"),
  settings: () => request("GET", "/audio/api/settings"),
  updateSettings: (patch) => request("PUT", "/audio/api/settings", { body: patch }),
  downloadModel: () => request("POST", "/audio/api/models/download"),
  start: (body) => request("POST", "/audio/api/sessions/start", { body }),
  stop: (id) => request("POST", `/audio/api/sessions/${id}/stop`),
  sessions: (params) => request("GET", "/audio/api/sessions", { params }),
  session: (id) => request("GET", `/audio/api/sessions/${id}`),
  patchSession: (id, patch) => request("PATCH", `/audio/api/sessions/${id}`, { body: patch }),
  deleteSession: (id) => request("DELETE", `/audio/api/sessions/${id}`),
  retranscribe: (id) => request("POST", `/audio/api/sessions/${id}/retranscribe`),
  minutes: (id) => request("GET", `/audio/api/sessions/${id}/minutes`),
  makeMinutes: (id, body) => request("POST", `/audio/api/sessions/${id}/minutes`, { body }),
  sendCommitments: (id) => request("POST", `/audio/api/sessions/${id}/minutes/commitments`),
  correctAction: (id, itemId, patch) => request("PUT", `/audio/api/sessions/${id}/minutes/actions/${encodeURIComponent(itemId)}`, { body: patch }),
  archiveMinutes: (id) => request("POST", `/audio/api/sessions/${id}/minutes/archive`),
  minutesRevision: async (id, revision) => {
    const response = await fetch(`/audio/api/sessions/${id}/minutes/revisions/${revision}`);
    if (!response.ok) throw new Error(`Error ${response.status}`);
    return response.text();
  },
  editMinutes: (id, patch) => request("PATCH", `/audio/api/sessions/${id}/minutes`, { body: patch }),
  correctLines: (id, changes) => request("PATCH", `/audio/api/sessions/${id}/segments`, { body: { changes } }),
  restoreLine: (id, line) => request("POST", `/audio/api/sessions/${id}/segments/restore`, { body: line }),
  renameVoice: (id, speaker, name, uri) => request("POST", `/audio/api/sessions/${id}/speakers`, { body: { speaker, name, uri: uri || "" } }),
  voices: (id) => request("GET", `/audio/api/sessions/${id}/voices`),
  separateVoices: (id) => request("POST", `/audio/api/sessions/${id}/voices`),
  joinVoices: (id) => request("POST", `/audio/api/sessions/${id}/voices/undo`),
  refuseVoice: (id, speaker) => request("POST", `/audio/api/sessions/${id}/voices/refuse`, { body: { speaker } }),
  followUps: (project) => request("GET", "/audio/api/sessions/follow-ups/items", { params: { state: "open", project } }),
  resolve: (id, itemId, resolved) => request("PUT", `/audio/api/sessions/follow-ups/${id}/${encodeURIComponent(itemId)}`, { body: { resolved } }),
  importTranscript: (body) => request("POST", "/audio/api/import/transcript", { body }),
  // Talos's own routes (outside /audio): what was on the computer while the meeting was recorded.
  moments: (id) => request("GET", `/api/meetings/${encodeURIComponent(id)}/moments`),
  screenUrl: (id, frame, small) => `/api/meetings/${encodeURIComponent(id)}/screen/${frame}${small ? "?small=1" : ""}`,
  frameUrl: (id, frame) => `/audio/api/sessions/${id}/frames/${encodeURIComponent(frame)}`,
  importMeeting: (body) => request("POST", "/audio/api/import/meeting", { body }),
  importMeetingFiles: (files) => {
    const form = new FormData();
    for (const file of files) form.append("files", file, file.name);
    return request("POST", "/audio/api/import/meeting/files", { form });
  },
  minutesMarkdown: async (id) => {
    const response = await fetch(`/audio/api/sessions/${id}/minutes?format=md`);
    if (!response.ok) throw new Error(`Error ${response.status}`);
    return response.text();
  },
  // Talos's own route (outside /audio): whether these final minutes leave for the central memory, never their text.
  knowledgeMinutes: (id) => request("GET", `/api/knowledge/minutes/${encodeURIComponent(id)}`),
  chapters: (id) => request("GET", `/audio/api/sessions/${id}/chapters`),
  makeChapters: (id, body) => request("POST", `/audio/api/sessions/${id}/chapters`, { body }),
  bench: () => request("GET", "/audio/api/bench"),
  startBench: (body) => request("POST", "/audio/api/bench", { body }),
  benchJob: (jobId) => request("GET", `/audio/api/bench/${jobId}`),
  peaks: (id, n = 400) => request("GET", `/audio/api/sessions/${id}/peaks`, { params: { n } }),
  search: (params) => request("GET", "/audio/api/search", { params }),
  tags: () => request("GET", "/audio/api/tags"),
  importFile: (file, fields) => {
    const form = new FormData();
    form.append("file", file, file.name);
    for (const [key, value] of Object.entries(fields || {})) form.append(key, value);
    return request("POST", "/audio/api/import", { form });
  },
  audioUrl: (id) => `/audio/api/sessions/${id}/audio`,
  exportUrl: (id, format) => `/audio/api/sessions/${id}/export?format=${format}`,
  liveUrl: (id) => `/audio/api/sessions/${id}/live`,
};
