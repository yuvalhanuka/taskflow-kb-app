export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

/** Longest chat message or reject reason the server accepts. */
export const MAX_TEXT_CHARS = 4000;

const EMPTY_STATUSES = [202, 204];

function reportConnection(online) {
  window.dispatchEvent(new CustomEvent("connection", { detail: online }));
}

async function errorMessage(response) {
  const body = await response.json().catch(() => ({}));
  return typeof body.detail === "string" ? body.detail : `Request failed (${response.status}).`;
}

async function request(method, path, body) {
  const options = { method };
  if (body !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options).catch(() => null);
  reportConnection(response !== null);
  if (response === null) throw new ApiError("Can’t reach the server.", 0);
  if (!response.ok) throw new ApiError(await errorMessage(response), response.status);
  return EMPTY_STATUSES.includes(response.status) ? null : response.json();
}

const get = (path) => request("GET", path);
const post = (path, body) => request("POST", path, body);
const put = (path, body) => request("PUT", path, body);
const del = (path) => request("DELETE", path);
const enc = encodeURIComponent;

export const api = {
  articles: (query) => get(query ? `/articles?q=${enc(query)}` : "/articles"),
  article: (id, version) => get(`/articles/${enc(id)}${version ? `?version=${version}` : ""}`),
  articleVersions: (id) => get(`/articles/${enc(id)}/versions`),
  articleProposals: (id) => get(`/articles/${enc(id)}/proposals`),
  articleGaps: (id) => get(`/articles/${enc(id)}/gaps`),
  saveArticle: (id, fields) => put(`/articles/${enc(id)}`, fields),

  proposals: (status) => get(status ? `/proposals?status=${status}` : "/proposals"),
  proposal: (id) => get(`/proposals/${enc(id)}`),
  editItem: (id, articleId, fields) => put(`/proposals/${enc(id)}/items/${enc(articleId)}`, fields),
  approve: (id) => post(`/proposals/${enc(id)}/approve`),
  reject: (id, reason) => post(`/proposals/${enc(id)}/reject`, { reason }),

  gaps: () => get("/gaps"),
  resolveGap: (id) => post(`/gaps/${enc(id)}/resolve`),

  preferences: (agent) => get(`/preferences/${agent}`),
  addPreference: (agent, preference) => post(`/preferences/${agent}`, { preference }),
  updatePreference: (agent, id, preference) => put(`/preferences/${agent}/${id}`, { preference }),
  deletePreference: (agent, id) => del(`/preferences/${agent}/${id}`),

  createChange: () => post("/changes"),
  pollFeed: () => post("/feed/poll"),

  threads: (kind) => get(`/threads?kind=${kind}`),
  messages: (id, kind) => get(`/threads/${enc(id)}/messages?kind=${kind}`),
  sendMessage: (id, kind, content) => post(`/threads/${enc(id)}/messages`, { content, kind }),
  retry: (id) => post(`/threads/${enc(id)}/retry`),
  rateMessage: (id, messageId, kind, rating) =>
    post(`/threads/${enc(id)}/messages/${enc(messageId)}/feedback`, { kind, rating }),
  markRead: (id) => post(`/threads/${enc(id)}/read`),
};
