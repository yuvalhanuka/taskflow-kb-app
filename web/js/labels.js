import { h } from "./dom.js";

export const TRIGGER_LABELS = {
  manual: "Manual",
  auto: "Automatic",
  article_update: "Article update",
  gap: "Knowledge gap",
};
const CHANGE_LABELS = { create: "New", update: "Updated", delete: "Deleted" };
const PROPOSAL_STATUS_LABELS = { open: "Open", approved: "Approved", rejected: "Rejected" };
const GAP_STATUS_LABELS = { active: "Active", resolved: "Resolved" };

/** Turn an API value such as `new_feature` into readable text. */
export function readable(value) {
  if (!value) return "";
  const text = value.replaceAll("_", " ");
  return text[0].toUpperCase() + text.slice(1);
}

const badge = (state, label) => h("span", { class: `status status--${state}` }, label);

export function statusBadge({ status, conflict }) {
  return conflict ? badge("conflict", "Needs Update") : badge(status, PROPOSAL_STATUS_LABELS[status]);
}

export const gapStatusBadge = (status) => badge(status, GAP_STATUS_LABELS[status]);

/** Create the label that says what a proposal does to an article. */
export const changeBadge = (type) => h("span", { class: `change change--${type}` }, CHANGE_LABELS[type]);

/** Name a product change; gaps and manual changes have no title of their own. */
export const changeTitle = (change, id) => change?.title || (change?.source === "gap" ? "Knowledge Gap" : id);
