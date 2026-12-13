import { button, h, joinMeta } from "./dom.js";
import { renderMarkdown } from "./markdown.js";
import { redlineBody, redlineText } from "./redline.js";

const tagsToText = (tags) => tags.join(", ");
const textToTags = (text) => text.split(",").map((tag) => tag.trim()).filter(Boolean);

export const tagChip = (...content) => h("li", { class: "chip" }, content);

/** Lay out an article: title, labelled category and tags, then the text. */
function articleLayout(title, category, tags, body) {
  return h(
    "article",
    { class: "document" },
    h("h2", {}, title),
    h("div", { class: "facts" }, h("span", { class: "meta" }, "Category"), h("span", {}, category)),
    h("div", { class: "facts" }, h("span", { class: "meta" }, "Tags"), h("ul", { class: "chips" }, tags)),
    body,
  );
}

/** Show an article as it reads. */
export function articleDocument(article) {
  const tags = article.tags.map((tag) => tagChip(tag));
  return articleLayout(article.title, article.category, tags, renderMarkdown(article.body));
}

function redlineTags(before, after) {
  const removed = before.filter((tag) => !after.includes(tag)).map((tag) => tagChip(h("del", {}, tag)));
  const current = after.map((tag) => tagChip(before.includes(tag) ? tag : h("ins", {}, tag)));
  return [...removed, ...current];
}

/** Show one article with the edits between two versions marked in place. */
export function articleRedline(before, after) {
  return articleLayout(
    redlineText(before.title, after.title),
    redlineText(before.category, after.category),
    redlineTags(before.tags, after.tags),
    redlineBody(before.body, after.body),
  );
}

function labeled(label, control) {
  return h("label", { class: "labeled" }, h("span", {}, label), control);
}

function textInput(value, props = {}) {
  const input = h("input", { class: "field", type: "text", ...props });
  input.value = value;
  return input;
}

/** Create the article edit form; `onSave` receives the edited fields. */
export function articleForm(article, { onSave, onCancel, onDirty = () => {} }) {
  const title = textInput(article.title, { required: true });
  const category = textInput(article.category);
  const tags = textInput(tagsToText(article.tags));
  const body = h("textarea", { class: "field body-field", rows: 20 });
  body.value = article.body;
  const error = h("p", { class: "error", role: "alert", hidden: true });
  const save = button("Save", null, { style: "prominent", type: "submit" });
  const onsubmit = async (event) => {
    event.preventDefault();
    save.disabled = true;
    const fields = { title: title.value.trim(), category: category.value.trim(), tags: textToTags(tags.value), body: body.value };
    await onSave(fields).catch((failure) => {
      error.textContent = `Not saved. ${failure.message}`;
      error.hidden = false;
    });
    save.disabled = false;
  };
  return h(
    "form",
    { class: "article-form", onsubmit, oninput: onDirty },
    labeled("Title", title),
    labeled("Category", category),
    labeled("Tags (separated by commas)", tags),
    labeled("Body (Markdown)", body),
    error,
    h("div", { class: "form-actions" }, button("Cancel", onCancel), save),
  );
}
