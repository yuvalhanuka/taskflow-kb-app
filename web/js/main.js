import { api } from "./api.js";
import { h, icon } from "./dom.js";
import { onChange, poll } from "./polling.js";
import { articlesView } from "./views/articles.js";
import { conversationsView } from "./views/conversations.js";
import { gapsView } from "./views/gaps.js";
import { preferencesView } from "./views/preferences.js";
import { proposalsView } from "./views/proposals.js";
import { reviewView } from "./views/review.js";

const ASK = { id: "ask", label: "Ask", view: conversationsView("assistant") };
const MANAGE = [
  { id: "chat", label: "Chat", view: conversationsView("editor") },
  { id: "proposals", label: "Proposals", view: (root, route) => (route.id ? reviewView : proposalsView)(root, route) },
  { id: "gaps", label: "Gaps", view: gapsView },
  { id: "articles", label: "Articles", view: articlesView },
  { id: "preferences", label: "Preferences", view: preferencesView },
];
const SECTIONS = [ASK, ...MANAGE];

const root = document.getElementById("view");
const sidebar = document.getElementById("sidebar");
const askLink = document.getElementById("ask-link");
const manageLink = document.getElementById("manage-link");
const badge = h("span", { class: "badge", hidden: true });
let current = new AbortController();

function navLink({ id, label }) {
  const link = h("a", { class: "nav-item", href: `#/${id}` }, icon(id), h("span", {}, label));
  if (id === "chat") link.append(badge);
  return link;
}

function parseRoute() {
  const [section, id] = location.hash.replace(/^#\/?/, "").split("/");
  return { section: SECTIONS.find((item) => item.id === section) ?? ASK, id: id && decodeURIComponent(id) };
}

function setCurrent(link, isCurrent) {
  if (isCurrent) link.setAttribute("aria-current", "page");
  else link.removeAttribute("aria-current");
}

function showLocation(section) {
  const managing = MANAGE.includes(section);
  setCurrent(askLink, section === ASK);
  setCurrent(manageLink, managing);
  MANAGE.forEach((item, index) => setCurrent(sidebar.children[index], item === section));
  sidebar.hidden = !managing;
  document.title = `${section.label} – Knowledge Brain`;
}

function navigate() {
  current.abort();
  current = new AbortController();
  const { section, id } = parseRoute();
  showLocation(section);
  root.replaceChildren();
  section.view(root, { id, signal: current.signal });
}

const showUnread = onChange((count) => {
  badge.hidden = count === 0;
  badge.replaceChildren(String(count), h("span", { class: "visually-hidden" }, " unread"));
});

async function refreshUnread() {
  const threads = await api.threads("editor");
  showUnread(threads.filter((thread) => thread.unread).length);
}

sidebar.append(...MANAGE.map(navLink));
window.addEventListener("hashchange", navigate);
window.addEventListener("connection", (event) => {
  document.getElementById("offline").hidden = event.detail;
});
navigate();
poll(refreshUnread, new AbortController().signal);
