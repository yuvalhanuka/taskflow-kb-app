import { api } from "../api.js";
import { chatPanel } from "../chat.js";
import { backLink, button, emptyState, formatDate, h, joinMeta } from "../dom.js";
import { onChange, poll } from "../polling.js";

const COPY = {
  assistant: {
    path: "ask",
    title: "Ask",
    create: "New Chat",
    untitled: "New Chat",
    emptyList: "No chats yet.",
    placeholder: "Ask about TaskFlow",
    note: "Answers are written by AI from the knowledge base. Check the cited articles.",
    empty: {
      intro: "What would you like to know?",
      suggestions: [
        "How many automation actions does the Pro plan include?",
        "How do I create a new board?",
        "Who can use private boards?",
      ],
    },
  },
  editor: {
    path: "chat",
    title: "Chat",
    create: "New Change",
    untitled: "New Change",
    emptyList: "No product changes yet. Create one, or check for updates in Proposals.",
    placeholder: "Message the KB Editor",
    note: "The KB Editor proposes article edits. Nothing is published until you approve it.",
    empty: { intro: "Starting the KB Editor…" },
  },
};

const newChatId = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(6)), (byte) => byte.toString(16).padStart(2, "0")).join("");

const createThread = {
  assistant: async () => newChatId(),
  editor: async () => (await api.createChange()).change_id,
};

function threadRow(thread, copy, isSelected) {
  const meta = joinMeta(copy.path === "chat" && thread.thread_id, formatDate(thread.last_message_at));
  const unread = thread.unread && !isSelected;
  return h(
    "a",
    { class: "row", href: `#/${copy.path}/${thread.thread_id}`, "aria-current": isSelected ? "true" : null },
    h("span", { class: unread ? "dot dot--unread" : "dot" }, unread ? h("span", { class: "visually-hidden" }, "Unread") : null),
    h("span", { class: "row-text" }, h("span", { class: "row-title" }, thread.title || thread.thread_id), h("span", { class: "meta" }, meta)),
  );
}

function listPane(kind, copy) {
  const list = h("nav", { class: "rows", "aria-label": copy.title });
  const error = h("p", { class: "error", role: "alert", hidden: true });
  const create = button(copy.create, async () => {
    create.disabled = true;
    try {
      location.hash = `#/${copy.path}/${await createThread[kind]()}`;
    } catch (failure) {
      error.textContent = failure.message;
      error.hidden = false;
    }
    create.disabled = false;
  }, { iconName: "plus" });
  const header = h("header", { class: "toolbar" }, h("h1", {}, copy.title), create);
  return { list, pane: h("section", { class: "pane list-pane" }, header, error, list) };
}

function detailPane(kind, copy, threadId, signal, onSend) {
  const title = h("h2", { class: "toolbar-title" }, copy.untitled);
  const action = h("span", {});
  const header = h("header", { class: "toolbar" }, backLink(copy.title, `#/${copy.path}`, true), title, action);
  const { placeholder, empty, note } = copy;
  const chat = chatPanel({ threadId, kind, signal, placeholder, empty, note, onSend });
  return { title, action, pane: h("section", { class: "pane detail-pane" }, header, chat) };
}

async function loadLists(kind) {
  const [threads, proposals] = await Promise.all([api.threads(kind), kind === "editor" ? api.proposals() : []]);
  return { threads, proposalIds: proposals.map((view) => view.proposal.change_id) };
}

function emptyDetail() {
  const text = "Select a change or a gap to talk to the KB Editor, or create a new change.";
  return h("section", { class: "pane detail-pane" }, emptyState("No Chat Selected", text));
}

/** Create the chat screen (thread list and conversation) for one kind of thread. */
export function conversationsView(kind) {
  const copy = COPY[kind];
  return (root, { id, signal }) => {
    const threadId = id ?? (kind === "assistant" ? newChatId() : null);
    const { list, pane } = listPane(kind, copy);
    const onSend = () => {
      history.replaceState(null, "", `#/${copy.path}/${threadId}`);
      split.dataset.detail = "true";
    };
    const detail = threadId && detailPane(kind, copy, threadId, signal, onSend);
    const split = h("div", { class: "split", "data-detail": String(Boolean(id)) }, pane, detail ? detail.pane : emptyDetail());
    const draw = onChange(({ threads, proposalIds }) => {
      const rows = threads.map((thread) => threadRow(thread, copy, thread.thread_id === threadId));
      list.replaceChildren(...(rows.length ? rows : [h("p", { class: "hint" }, copy.emptyList)]));
      if (!detail) return;
      detail.title.textContent = threads.find((thread) => thread.thread_id === threadId)?.title || copy.untitled;
      const link = h("a", { class: "btn btn--tinted", href: `#/proposals/${threadId}` }, "Review Proposal");
      detail.action.replaceChildren(...(proposalIds.includes(threadId) ? [link] : []));
    });
    root.append(split);
    poll(async () => {
      const lists = await loadLists(kind);
      if (!signal.aborted) draw(lists);
    }, signal);
  };
}
