import { api, MAX_TEXT_CHARS } from "../api.js";
import { articleDocument, articleForm, articleRedline } from "../article-view.js";
import { chatPanel } from "../chat.js";
import { backLink, banner, button, emptyState, formatDate, h, joinMeta, segmented } from "../dom.js";
import { changeBadge, changeTitle, readable, statusBadge, TRIGGER_LABELS } from "../labels.js";
import { renderMarkdown } from "../markdown.js";
import { onChange, poll } from "../polling.js";
import { withoutMarks } from "../redline.js";
import { openSheet } from "../sheet.js";

const MODES = [["changes", "Changes"], ["compare", "Before & After"]];
const EDIT_MODE = ["edit", "Edit"];
const CONFLICT_TEXT = "An article changed after this proposal was written. You can decide once the KB Editor has updated it.";
const STALE_TEXT = "The KB Editor updated this proposal while you were editing. Saving replaces its version of this article.";

class Review {
  constructor(changeId, signal) {
    this.changeId = changeId;
    this.signal = signal;
    this.mode = "changes";
    this.dirty = false;
    this.roots = new Map();
    this.header = h("header", { class: "toolbar" });
    this.notice = h("div", { class: "notice" });
    this.why = h("div", {});
    this.items = h("div", { class: "rows" });
    this.tabs = h("div", { class: "document-tabs" });
    this.document = h("div", {});
    this.decision = h("footer", { class: "decision" });
    this.update = onChange((view) => this.show(view));
  }

  get proposal() {
    return this.view.proposal;
  }

  get isOpen() {
    return this.proposal.status === "open";
  }

  get item() {
    return this.proposal.items.find((item) => item.article_id === this.itemId) ?? this.proposal.items[0];
  }

  async refresh() {
    const view = await api.proposal(this.changeId);
    if (!this.signal.aborted) this.update(view);
  }

  show(view) {
    this.view = view;
    this.drawHeader();
    this.drawDecision();
    this.drawNotice();
    this.why.replaceChildren(renderMarkdown(this.proposal.rationale));
    if (this.dirty && this.isOpen) return;
    this.dirty = false;
    if (!this.isOpen && this.mode === "edit") this.mode = "changes";
    this.drawItems();
    this.drawTabs();
    this.drawDocument();
  }

  drawHeader() {
    const title = h("h1", { class: "toolbar-title" }, changeTitle(this.view.change, this.changeId));
    this.header.replaceChildren(backLink("Proposals", "#/proposals"), title, statusBadge(this.proposal));
  }

  get decisionText() {
    if (this.dirty) return "Save or cancel your edit first.";
    if (this.proposal.conflict) return "Waiting for the KB Editor to update this proposal.";
    return approvalText(this.proposal.items);
  }

  drawDecision() {
    this.decision.hidden = !this.isOpen;
    const disabled = this.proposal.conflict || this.dirty;
    const reject = button("Reject…", () => this.reject(), { disabled });
    const approve = button("Approve", () => this.approve(), { style: "approve", disabled });
    this.decision.replaceChildren(h("p", {}, this.decisionText), reject, approve);
  }

  drawNotice(message = null) {
    const rows = [];
    if (message) rows.push(h("p", { class: "result", role: "status" }, message));
    if (this.isOpen && this.proposal.conflict) rows.push(banner(CONFLICT_TEXT));
    if (this.isOpen && this.dirty && this.view !== this.editedView) {
      rows.push(banner(STALE_TEXT, button("Discard My Edit", () => this.closeEdit())));
    }
    this.notice.replaceChildren(...rows);
  }

  drawItems() {
    const rows = this.proposal.items.map((item) =>
      h(
        "button",
        { type: "button", class: "row", value: item.article_id, "aria-current": item === this.item ? "true" : null, onclick: () => this.select(item) },
        h("span", { class: "row-text" }, h("span", { class: "row-title" }, item.article_title), h("span", { class: "meta" }, item.article_id)),
        changeBadge(item.change_type),
      ),
    );
    this.items.replaceChildren(...rows);
  }

  async select(item) {
    if (item.article_id === this.item.article_id || !(await this.confirmDiscard())) return;
    this.itemId = item.article_id;
    for (const row of this.items.children) row.toggleAttribute("aria-current", false);
    this.items.querySelector(`[value="${CSS.escape(item.article_id)}"]`).setAttribute("aria-current", "true");
    this.drawTabs();
    this.drawDocument();
  }

  async confirmDiscard() {
    if (!this.dirty) return true;
    const confirmed = await openSheet({
      title: "Discard your edit?",
      message: "Your changes to this article haven’t been saved.",
      confirmLabel: "Discard Edit",
      style: "destructive",
    });
    if (confirmed) this.setDirty(false);
    return confirmed;
  }

  setDirty(dirty) {
    if (dirty === this.dirty) return;
    this.dirty = dirty;
    this.editedView = this.view;
    this.drawDecision();
    this.drawNotice();
  }

  drawTabs() {
    if (!this.item) {
      this.tabs.replaceChildren();
      return;
    }
    const isDeleted = this.item.change_type === "delete";
    if (isDeleted && this.mode === "edit") this.mode = "changes";
    const modes = this.isOpen && !isDeleted ? [...MODES, EDIT_MODE] : MODES;
    const control = segmented("Article view", modes, this.mode, (mode) => this.chooseMode(mode));
    this.tabs.replaceChildren(changeBadge(this.item.change_type), control);
  }

  async chooseMode(mode) {
    if (mode === this.mode) return;
    if (await this.confirmDiscard()) this.mode = mode;
    else this.drawTabs();
    if (!this.dirty) this.drawDocument();
  }

  closeEdit() {
    this.setDirty(false);
    this.mode = "changes";
    this.drawItems();
    this.drawTabs();
    this.drawDocument();
  }

  async rootArticle(item) {
    if (item.change_type === "create") return null;
    const key = `${item.article_id}@${item.root_version}`;
    if (!this.roots.has(key)) this.roots.set(key, await api.article(item.article_id, item.root_version));
    return this.roots.get(key);
  }

  async drawDocument() {
    const { item, mode } = this;
    if (!item) {
      this.document.replaceChildren(h("p", { class: "hint" }, "This proposal has no article edits."));
      return;
    }
    try {
      const root = await this.rootArticle(item);
      if (item === this.item && mode === this.mode) this.document.replaceChildren(...this.content(item, root));
    } catch (error) {
      this.document.replaceChildren(h("p", { class: "error", role: "alert" }, error.message));
    }
  }

  content(item, root) {
    if (this.mode === "edit") return [this.editForm(item)];
    if (this.mode === "compare") return [compare(item, root)];
    if (!item.new_article) return [banner("This article will be deleted."), articleDocument(root)];
    if (!root) return [h("p", { class: "hint" }, "New article. All of its text is new."), articleDocument(item.new_article)];
    return [articleRedline(root, item.new_article)];
  }

  editForm(item) {
    return articleForm(item.new_article, {
      onDirty: () => this.setDirty(true),
      onCancel: () => this.closeEdit(),
      onSave: async (fields) => {
        await api.editItem(this.changeId, item.article_id, fields);
        this.closeEdit();
        await this.refresh();
        this.drawNotice("Edit saved. The KB Editor will learn from it.");
      },
    });
  }

  async decide(action, message) {
    for (const control of this.decision.querySelectorAll("button")) control.disabled = true;
    try {
      const result = await action();
      await this.refresh();
      this.drawNotice(message(result));
    } catch (error) {
      await this.refresh().catch(() => {});
      this.drawDecision();
      this.drawNotice(`Not saved. ${error.message}`);
    }
  }

  approve() {
    const message = (kb) => `Approved. The knowledge base is now version ${kb.kb_version}.`;
    return this.decide(() => api.approve(this.changeId), message);
  }

  async reject() {
    const reason = h("textarea", { class: "field", rows: 3, maxlength: MAX_TEXT_CHARS, placeholder: "Reason (optional)", "aria-label": "Reason (optional)" });
    const confirmed = await openSheet({
      title: "Reject this proposal?",
      message: "The KB Editor uses your reason to improve this and future proposals.",
      content: reason,
      confirmLabel: "Reject",
      style: "destructive",
    });
    if (!confirmed) return;
    await this.decide(() => api.reject(this.changeId, reason.value.trim() || null), () => "Rejected. The KB Editor was told.");
  }
}

const count = (total, one, many) => total && `${total} ${total === 1 ? one : many}`;

/** Say what approving does, such as "Approving publishes 2 updates and 1 new article." */
function approvalText(items) {
  const total = (type) => items.filter((item) => item.change_type === type).length;
  const published = [count(total("update"), "update", "updates"), count(total("create"), "new article", "new articles")].filter(Boolean);
  const deleted = count(total("delete"), "article", "articles");
  const effects = [published.length && `publishes ${published.join(" and ")}`, deleted && `deletes ${deleted}`].filter(Boolean);
  return effects.length ? `Approving ${effects.join(", and ")}.` : "This proposal has no article edits.";
}

const NO_ARTICLE = { title: "", category: "", tags: [], body: "" };

function compareSide(title, article, otherTag, content) {
  const body = article ? withoutMarks(content, otherTag) : h("p", { class: "hint" }, "No article");
  return h("section", {}, h("h3", {}, title), body);
}

/** Show an article before and after: removed text on the left, added text on the right. */
function compare({ new_article: after, root_version: version }, before) {
  const redline = () => articleRedline(before ?? NO_ARTICLE, after ?? NO_ARTICLE);
  return h(
    "div",
    { class: "compare" },
    compareSide(before ? `Before (Version ${version})` : "Before", before, "ins", redline()),
    compareSide("After", after, "del", redline()),
  );
}

function summary({ proposal, change }) {
  const plans = change?.plans_affected.join(", ");
  const meta = joinMeta(
    proposal.change_id, readable(change?.change_type), plans, formatDate(change?.published_at), TRIGGER_LABELS[proposal.trigger],
  );
  return [h("p", { class: "meta" }, meta), h("p", {}, change?.description ?? "")];
}

function layout(review) {
  const chat = chatPanel({
    threadId: review.changeId,
    kind: "editor",
    signal: review.signal,
    placeholder: "Ask the KB Editor for an edit",
    empty: { intro: "No messages yet." },
    note: "Edits the KB Editor makes appear in the proposal.",
  });
  const side = h("aside", { class: "review-side" }, h("h2", {}, "Affected Articles"), review.items);
  const why = h("section", { class: "why" }, ...summary(review.view), h("h2", {}, "Why"), review.why);
  const main = h("div", { class: "review-main" }, review.notice, why, review.tabs, review.document);
  return h("section", { class: "pane review" }, review.header, h("div", { class: "review-body" }, side, main, review.decision, chat));
}

/** Show one proposal: affected articles, edits, agent chat and the decision. */
export async function reviewView(root, { id, signal }) {
  const review = new Review(id, signal);
  try {
    await review.refresh();
  } catch (error) {
    root.append(emptyState("Can’t Open This Proposal", error.message, h("a", { class: "btn btn--tinted", href: "#/proposals" }, "Show All Proposals")));
    return;
  }
  if (signal.aborted) return;
  root.append(layout(review));
  poll(() => review.refresh(), signal);
}
