import { api } from "../api.js";
import { button, emptyState, formatDate, h, joinMeta, segmented } from "../dom.js";
import { gapStatusBadge } from "../labels.js";
import { onChange, poll } from "../polling.js";

const FILTERS = [["active", "Active"], ["resolved", "Resolved"]];
const EMPTY = {
  active: ["No Active Gaps", "The Support Assistant reports a gap when an answer is missing or two articles disagree."],
  resolved: ["No Resolved Gaps", "Gaps you mark as resolved appear here."],
};
const PROPOSAL_LINKS = { open: "Review Proposal", approved: "Proposal Approved", rejected: "Proposal Rejected" };

let filter = "active";

const articleLink = (id) => h("a", { href: `#/articles/${id}` }, id);

function affectedArticles(ids) {
  if (!ids.length) return h("p", { class: "meta" }, "No affected articles");
  return h("p", { class: "gap-articles" }, h("span", { class: "meta" }, "Affected articles"), ids.map(articleLink));
}

function gapActions({ gap, proposal_status: proposalStatus }, resolve) {
  const chat = h("a", { class: "btn btn--tinted", href: `#/chat/${gap.gap_id}` }, "Open Chat");
  const proposal = h("a", { class: "btn btn--tinted", href: `#/proposals/${gap.gap_id}` }, PROPOSAL_LINKS[proposalStatus]);
  const close = button("Mark as Resolved", () => resolve(gap.gap_id, close));
  return h("div", { class: "toolbar-controls" }, chat, proposalStatus ? proposal : null, gap.status === "active" ? close : null);
}

function gapRow(view, resolve) {
  const { gap } = view;
  return h(
    "li",
    { class: "record" },
    h("p", { class: "record-head meta" }, joinMeta(gap.gap_id, formatDate(gap.created_at)), gapStatusBadge(gap.status)),
    h("p", { class: "record-text" }, gap.description),
    affectedArticles(gap.article_ids),
    gapActions(view, resolve),
  );
}

/** Show the knowledge gaps, filtered by status. */
export function gapsView(root, { signal }) {
  const list = h("ul", { class: "records" });
  const status = h("p", { class: "hint", role: "status" });
  const draw = onChange(({ views, wanted }) => {
    const shown = views.filter((view) => view.gap.status === wanted);
    list.replaceChildren(...(shown.length ? shown.map((view) => gapRow(view, resolve)) : [h("li", {}, emptyState(...EMPTY[wanted]))]));
  });
  const refresh = async () => {
    const views = await api.gaps();
    if (!signal.aborted) draw({ views, wanted: filter });
  };
  const report = (error) => (status.textContent = error.message);
  const resolve = async (id, control) => {
    control.disabled = true;
    try {
      await api.resolveGap(id);
      status.textContent = `${id} is resolved.`;
      await refresh();
    } catch (error) {
      control.disabled = false;
      report(error);
    }
  };
  const choose = (value) => {
    filter = value;
    refresh().catch(report);
  };
  const header = h("header", { class: "toolbar" }, h("h1", {}, "Gaps"), segmented("Status", FILTERS, filter, choose));
  root.append(h("section", { class: "pane" }, header, status, list));
  poll(refresh, signal);
}
