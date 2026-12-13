import { api, MAX_TEXT_CHARS } from "./api.js";
import { button, h, icon } from "./dom.js";
import { renderMarkdown } from "./markdown.js";
import { onChange, poll } from "./polling.js";

const STICKY_PX = 80;
const EVENT_TITLE_END = /: |\. |\.$|\n| \(/;

const drafts = new Map();
const pending = new Map();
const failures = new Map();
const ratings = new Map();

const WAITING_TEXT = { assistant: "Searching the knowledge base…", editor: "Waiting for the KB Editor…" };

const FAILED_TEXT = { assistant: "The Support Assistant couldn’t finish.", editor: "The KB Editor couldn’t finish." };
const RATINGS = [["up", "thumbs-up", "Good Answer"], ["down", "thumbs-down", "Bad Answer"]];

/** Create the thumbs under a reply. Votes go to the server log; the page only remembers them. */
function ratingButtons(messageId, threadId, kind) {
  const error = h("span", { class: "meta", role: "status" });
  const rate = async (rating) => {
    if (ratings.get(messageId) === rating) return;
    error.textContent = "";
    try {
      await api.rateMessage(threadId, messageId, kind, rating);
      ratings.set(messageId, rating);
      for (const item of buttons) item.setAttribute("aria-pressed", item.value === rating);
    } catch {
      error.textContent = "Rating not saved.";
    }
  };
  const buttons = RATINGS.map(([value, iconName, label]) => {
    const pressed = String(ratings.get(messageId) === value);
    const props = { type: "button", value, title: label, "aria-label": label, "aria-pressed": pressed };
    return h("button", { ...props, onclick: () => rate(value) }, icon(iconName));
  });
  return h("div", { class: "rating" }, buttons, error);
}

function messageRow({ id, role, content }, threadId, kind) {
  if (role === "event") {
    const title = content.split(EVENT_TITLE_END)[0];
    return h("details", { class: "event" }, h("summary", {}, title), h("pre", {}, content));
  }
  if (role === "user") return h("div", { class: "bubble" }, content);
  return h("div", { class: "reply" }, renderMarkdown(content), id ? ratingButtons(id, threadId, kind) : null);
}

/** Forget a send error when the server did save the message and only its run failed. */
function clearSavedFailure(messages, threadId, runStatus) {
  const failure = failures.get(threadId);
  const lastUser = messages.findLast((message) => message.role === "user");
  if (!failure || runStatus === "idle" || lastUser?.content !== failure.text) return;
  failures.delete(threadId);
  if (drafts.get(threadId) === failure.text) drafts.delete(threadId);
}

/** Add the message being sent, when the server does not list it yet. */
function withPending(messages, threadId) {
  const text = pending.get(threadId);
  const lastUser = messages.findLast((message) => message.role === "user");
  if (text === undefined || lastUser?.content === text) return messages;
  return [...messages, { role: "user", content: text }];
}

function suggestionButtons(suggestions, send) {
  return suggestions.map((text) => button(text, () => send(text)));
}

function emptyRows({ intro, suggestions = [] }, send) {
  return [
    h("div", { class: "chat-empty" }, h("h2", {}, intro), suggestionButtons(suggestions, send)),
  ];
}

function composer(threadId, placeholder, send) {
  const input = h("textarea", { class: "field", rows: 1, maxlength: MAX_TEXT_CHARS, placeholder, "aria-label": placeholder });
  const submit = h("button", { class: "send", "aria-label": "Send Message" }, icon("send"));
  const update = () => {
    drafts.set(threadId, input.value);
    submit.disabled = !input.value.trim() || pending.has(threadId);
  };
  const reset = () => {
    input.value = drafts.get(threadId) ?? "";
    update();
  };
  const onsubmit = (event) => {
    event.preventDefault();
    if (!submit.disabled) send(input.value.trim());
  };
  const form = h("form", { class: "composer", onsubmit }, input, submit);
  input.addEventListener("input", update);
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    form.requestSubmit();
  });
  reset();
  return { form, reset, update };
}

/** Render a list of rows, keeping the view at the bottom unless the reader scrolled up. */
function replaceRows(log, rows) {
  const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < STICKY_PX;
  log.replaceChildren(...rows);
  if (atBottom) log.scrollTop = log.scrollHeight;
}

function failedRow(kind, retry) {
  return h("div", { class: "run-failed", role: "alert" }, h("p", {}, FAILED_TEXT[kind]), button("Try Again", retry));
}

function statusRows(runStatus, threadId, kind, retry) {
  const failure = failures.get(threadId);
  if (failure) return [h("p", { class: "error", role: "alert" }, `Message not sent. ${failure.reason}`)];
  if (pending.has(threadId) || runStatus === "running") {
    return [h("p", { class: "waiting", role: "status" }, WAITING_TEXT[kind])];
  }
  return runStatus === "failed" ? [failedRow(kind, retry)] : [];
}

async function deliver(threadId, kind, text) {
  failures.delete(threadId);
  drafts.delete(threadId);
  pending.set(threadId, text);
  try {
    await api.sendMessage(threadId, kind, text);
  } catch (error) {
    failures.set(threadId, { text, reason: error.message });
    if (!drafts.get(threadId)) drafts.set(threadId, text);
  } finally {
    pending.delete(threadId);
  }
}

/** Create a self-refreshing chat with one agent thread. */
export function chatPanel({ threadId, kind, signal, placeholder, empty, note, onSend = () => {} }) {
  const log = h("div", { class: "chat-log", role: "log", "aria-label": "Conversation", tabindex: 0 });
  let messages = [];
  let runStatus = "idle";
  const send = async (text) => {
    const delivery = deliver(threadId, kind, text);
    input.reset();
    draw();
    onSend();
    await delivery;
    if (signal.aborted) return;
    await refreshSafely();
    input.reset();
    draw();
  };
  const retry = async () => {
    await api.retry(threadId).catch((error) => console.warn(error.message));
    await refreshSafely();
  };
  const input = composer(threadId, placeholder, send);
  const redraw = onChange(({ shown }) => {
    const rows = shown.length ? shown.map((message) => messageRow(message, threadId, kind)) : emptyRows(empty, send);
    replaceRows(log, [...rows, ...statusRows(runStatus, threadId, kind, retry)]);
  });
  const draw = () => {
    const state = [pending.has(threadId), failures.get(threadId), runStatus];
    redraw({ shown: withPending(messages, threadId), state });
    input.update();
  };
  const refresh = async () => {
    const thread = (await api.threads(kind)).find((item) => item.thread_id === threadId);
    messages = await api.messages(threadId, kind);
    runStatus = thread?.run_status ?? "idle";
    if (signal.aborted) return;
    if (failures.has(threadId)) {
      clearSavedFailure(messages, threadId, runStatus);
      input.reset();
    }
    draw();
    if (messages.length) await api.markRead(threadId);
  };
  const refreshSafely = () => refresh().catch((error) => console.warn(error.message));
  poll(refresh, signal);
  return h("section", { class: "chat", "aria-label": "Chat" }, log, input.form, h("p", { class: "note" }, note));
}
