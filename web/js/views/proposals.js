import { api } from "../api.js";
import { button, emptyState, formatDate, h, icon, joinMeta, segmented } from "../dom.js";
import { changeTitle, readable, statusBadge, TRIGGER_LABELS } from "../labels.js";
import { onChange, poll } from "../polling.js";

const FILTERS = [["", "All"], ["open", "Open"], ["approved", "Approved"], ["rejected", "Rejected"]];

let filter = "";

function proposalRow({ proposal, change }) {
  const meta = joinMeta(
    proposal.change_id,
    readable(change?.change_type),
    change?.plans_affected.join(", "),
    formatDate(change?.published_at),
    TRIGGER_LABELS[proposal.trigger],
  );
  return h(
    "a",
    { class: "row", href: `#/proposals/${proposal.change_id}` },
    h(
      "span",
      { class: "row-text" },
      h("span", { class: "row-title" }, changeTitle(change, proposal.change_id)),
      h("span", { class: "meta" }, meta),
      h("span", { class: "row-description" }, change?.description ?? ""),
    ),
    statusBadge(proposal),
    icon("forward"),
  );
}

function feedMessage(count) {
  if (count === 0) return "No new product changes.";
  const changes = count === 1 ? "1 new product change" : `${count} new product changes`;
  return `Found ${changes}. Proposals appear here when the KB Editor finishes.`;
}

function feedButton(status) {
  const check = button("Check for Updates", async () => {
    check.disabled = true;
    status.textContent = "Checking for product changes…";
    status.textContent = await api.pollFeed().then((ids) => feedMessage(ids.length), (error) => error.message);
    check.disabled = false;
  }, { iconName: "refresh" });
  return check;
}

function drawRows(list, views) {
  const empty = emptyState("No Proposals", "Check for updates, or describe a product change in Chat.");
  list.replaceChildren(...(views.length ? views.map(proposalRow) : [empty]));
}

/** Show the filterable list of proposals. */
export function proposalsView(root, { signal }) {
  const list = h("div", { class: "rows rows--wide" });
  const status = h("p", { class: "hint", role: "status" });
  const draw = onChange((views) => drawRows(list, views));
  const refresh = async () => {
    const wanted = filter;
    const views = await api.proposals(wanted);
    if (!signal.aborted && wanted === filter) draw(views);
  };
  const choose = (value) => {
    filter = value;
    refresh().catch((error) => (status.textContent = error.message));
  };
  const controls = h("div", { class: "toolbar-controls" }, segmented("Status", FILTERS, filter, choose), feedButton(status));
  root.append(h("section", { class: "pane" }, h("header", { class: "toolbar" }, h("h1", {}, "Proposals"), controls), status, list));
  poll(refresh, signal);
}
