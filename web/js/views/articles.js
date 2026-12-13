import { api } from "../api.js";
import { articleDocument, articleForm, tagChip } from "../article-view.js";
import { backLink, banner, button, emptyState, formatDate, h, joinMeta } from "../dom.js";
import { readable } from "../labels.js";
import { openSheet } from "../sheet.js";

let query = "";

function articleRow(article, selectedId) {
  return h(
    "a",
    { class: "row", href: `#/articles/${article.id}`, "aria-current": article.id === selectedId ? "true" : null },
    h(
      "span",
      { class: "row-text" },
      h("span", { class: "row-title" }, article.title),
      h("span", { class: "meta" }, joinMeta(article.category, article.id)),
      h("ul", { class: "chips", "aria-label": "Tags" }, article.tags.map((tag) => tagChip(tag))),
    ),
  );
}

function searchForm(search) {
  const input = h("input", { class: "field", type: "search", placeholder: "Search articles", "aria-label": "Search articles" });
  input.value = query;
  const run = () => {
    if (input.value.trim() === query) return;
    query = input.value.trim();
    search();
  };
  input.addEventListener("input", () => input.value || run());
  const onsubmit = (event) => {
    event.preventDefault();
    run();
  };
  return h("form", { class: "search", role: "search", onsubmit }, input);
}

function listPane(selectedId, signal) {
  const list = h("nav", { class: "rows", "aria-label": "Articles" });
  const load = async () => {
    const wanted = query;
    const articles = await api.articles(wanted).catch((error) => error);
    if (signal.aborted || wanted !== query) return;
    if (articles instanceof Error) list.replaceChildren(h("p", { class: "error", role: "alert" }, articles.message));
    else list.replaceChildren(...articles.map((article) => articleRow(article, selectedId)));
    list.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest" });
  };
  load();
  const header = h("header", { class: "toolbar" }, h("h1", {}, "Articles"), searchForm(load));
  return { load, pane: h("section", { class: "pane list-pane" }, header, list) };
}

function versionPicker(versions, onselect) {
  const latest = versions.at(-1);
  const options = versions.toReversed().map((item) => {
    const label = joinMeta(`Version ${item.version}`, readable(item.source), item === latest && "Latest");
    return h("option", { value: item.version }, label);
  });
  const select = h("select", { class: "select", "aria-label": "Version" }, options);
  select.addEventListener("change", () => onselect(Number(select.value)));
  return select;
}

function openProposals(proposals) {
  if (!proposals.length) return [];
  const rows = proposals.map((proposal) =>
    h(
      "a",
      { class: "row", href: `#/proposals/${proposal.change_id}` },
      h("span", { class: "row-text" }, h("span", { class: "row-title" }, proposal.change_id), h("span", { class: "row-description" }, proposal.rationale)),
    ),
  );
  return [h("section", { class: "open-proposals" }, h("h3", {}, "Open Proposals"), h("div", { class: "rows" }, rows))];
}

function gapBanner({ gap_id: id, description }) {
  return banner(`${id}: ${description}`, h("a", { class: "btn btn--tinted", href: "#/gaps" }, "Show Gaps"));
}

async function confirmOverride(articleId) {
  const { length } = await api.articleProposals(articleId);
  if (length === 0) return true;
  const subject = length === 1 ? "1 open proposal touches" : `${length} open proposals touch`;
  return openSheet({
    title: "Save this article?",
    message: `${subject} this article and may be overridden. The KB Editor will update ${length === 1 ? "it" : "them"}.`,
    confirmLabel: "Save Anyway",
  });
}

class ArticlePage {
  constructor(articleId, signal, onSaved) {
    Object.assign(this, { articleId, signal, onSaved });
    this.header = h("header", { class: "toolbar" });
    this.content = h("div", { class: "article-page" });
    this.pane = h("section", { class: "pane detail-pane" }, this.header, this.content);
  }

  async load() {
    try {
      [this.versions, this.article, this.proposals, this.gaps] = await Promise.all(
        [api.articleVersions, api.article, api.articleProposals, api.articleGaps].map((load) => load(this.articleId)),
      );
      if (!this.signal.aborted) this.showReader();
    } catch (error) {
      this.header.replaceChildren(backLink("Articles", "#/articles", true));
      this.content.replaceChildren(emptyState("Can’t Open This Article", error.message));
    }
  }

  showReader() {
    this.edit = button("Edit", () => this.showEditor());
    const picker = versionPicker(this.versions, (version) => this.showVersion(version));
    const meta = h("p", { class: "toolbar-title meta" }, this.articleId);
    this.header.replaceChildren(backLink("Articles", "#/articles", true), meta, h("div", { class: "toolbar-controls" }, picker, this.edit));
    this.drawArticle(this.article);
  }

  async showVersion(version) {
    this.edit.hidden = version !== this.versions.at(-1).version;
    try {
      this.drawArticle(await api.article(this.articleId, version));
    } catch (error) {
      this.content.replaceChildren(h("p", { class: "error", role: "alert" }, error.message));
    }
  }

  drawArticle(article) {
    const updated = h("p", { class: "meta" }, `Updated ${formatDate(article.updated_at)}`);
    this.content.replaceChildren(...this.gaps.map(gapBanner), articleDocument(article), updated, ...openProposals(this.proposals));
  }

  showEditor() {
    this.header.replaceChildren(h("h2", { class: "toolbar-title" }, `Edit ${this.articleId}`));
    const form = articleForm(this.article, { onCancel: () => this.showReader(), onSave: (fields) => this.save(fields) });
    this.content.replaceChildren(form);
  }

  async save(fields) {
    if (!(await confirmOverride(this.articleId))) return;
    await api.saveArticle(this.articleId, fields);
    this.onSaved();
    await this.load();
  }
}

/** Show the searchable article list and the selected article. */
export function articlesView(root, { id, signal }) {
  const { load, pane } = listPane(id, signal);
  const page = id && new ArticlePage(id, signal, load);
  const placeholder = emptyState("No Article Selected", "Select an article to read or edit it.");
  const detail = page ? page.pane : h("section", { class: "pane detail-pane" }, placeholder);
  root.append(h("div", { class: "split", "data-detail": String(Boolean(id)) }, pane, detail));
  page?.load();
}
