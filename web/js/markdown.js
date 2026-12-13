import { h } from "./dom.js";

const ARTICLE_LINK = /\/articles\/(kb-[0-9a-z]+)/;

/** Point help-center links at the article inside the app; open other links in a new tab. */
function rewriteLink(link) {
  const article = ARTICLE_LINK.exec(link.getAttribute("href") ?? "");
  if (article) {
    link.setAttribute("href", `#/articles/${article[1]}`);
    return;
  }
  link.setAttribute("target", "_blank");
  link.setAttribute("rel", "noopener noreferrer");
}

/** Render untrusted Markdown to sanitized HTML. */
export function renderMarkdown(text) {
  const html = DOMPurify.sanitize(marked.parse(text, { breaks: true }), {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ["style", "form", "input", "button", "textarea", "select"],
    FORBID_ATTR: ["style", "id", "class"],
  });
  const element = h("div", { class: "prose" });
  element.innerHTML = html;
  element.querySelectorAll("a[href]").forEach(rewriteLink);
  return element;
}
