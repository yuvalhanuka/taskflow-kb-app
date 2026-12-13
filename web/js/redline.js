import { h } from "./dom.js";
import { renderMarkdown } from "./markdown.js";

const LINE_PREFIX = /^(\s*(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+|>\s+)?)(.*)$/;
const TOKENS = /\*\*[^*]+\*\*|\[[^\]]*\]\([^)]*\)|`[^`]+`|\s+|[^\s*`[]+|./g;
const MIN_SIMILARITY = 0.4;

const mark = (tag, text) => (text.trim() ? `<${tag}>${text}</${tag}>` : text);
const linesOf = (part) => part.value.replace(/\n$/, "").split("\n");
const splitPrefix = (line) => LINE_PREFIX.exec(line).slice(1);
const textLength = (parts) => parts.reduce((sum, part) => sum + part.value.join("").trim().length, 0);

function markLine(tag, line) {
  const [prefix, text] = splitPrefix(line);
  return prefix + mark(tag, text);
}

function diffTokens(before, after) {
  return Diff.diffArrays(before.match(TOKENS) ?? [], after.match(TOKENS) ?? []);
}

function isSimilar(parts) {
  const kept = textLength(parts.filter((part) => !part.added && !part.removed));
  return kept >= MIN_SIMILARITY * textLength(parts.filter((part) => !part.added));
}

function markToken(part) {
  const text = part.value.join("");
  if (part.removed) return mark("del", text);
  return part.added ? mark("ins", text) : text;
}

/** Merge one edited line, marking words when the lines are alike and whole lines otherwise. */
function mergeLine(before, after) {
  const [beforePrefix, beforeText] = splitPrefix(before);
  const [afterPrefix, afterText] = splitPrefix(after);
  const parts = diffTokens(beforeText, afterText);
  if (beforePrefix === afterPrefix && isSimilar(parts)) return afterPrefix + parts.map(markToken).join("");
  return `${markLine("del", before)}\n${markLine("ins", after)}`;
}

function mergeBlocks(removed, added) {
  if (removed.length === added.length) return removed.map((line, i) => mergeLine(line, added[i]));
  return [...removed.map((line) => markLine("del", line)), ...added.map((line) => markLine("ins", line))];
}

/** Merge two Markdown texts into one, with removed and added text marked in place. */
export function mergeMarkdown(before, after) {
  const parts = Diff.diffLines(`${before}\n`, `${after}\n`);
  const lines = [];
  for (let i = 0; i < parts.length; i += 1) {
    const [part, next] = [parts[i], parts[i + 1]];
    if (part.removed && next?.added) {
      lines.push(...mergeBlocks(linesOf(part), linesOf(next)));
      i += 1;
    } else if (part.removed) lines.push(...linesOf(part).map((line) => markLine("del", line)));
    else if (part.added) lines.push(...linesOf(part).map((line) => markLine("ins", line)));
    else lines.push(...linesOf(part));
  }
  return lines.join("\n");
}

export const redlineBody = (before, after) => renderMarkdown(mergeMarkdown(before, after));

/** Remove every `tag` mark, and the parts it leaves empty, so one side of an edit remains. */
export function withoutMarks(element, tag) {
  for (const marked of element.querySelectorAll(tag)) {
    const text = marked.textContent.trim();
    let empty = marked;
    while (empty.parentElement !== element && empty.parentElement.textContent.trim() === text) empty = empty.parentElement;
    empty.remove();
  }
  return element;
}

/** Mark the changed words of a short plain text, such as a title. */
export function redlineText(before, after) {
  const parts = diffTokens(before, after);
  return parts.map((part) => {
    const tag = part.removed ? "del" : part.added ? "ins" : "span";
    return h(tag, {}, part.value.join(""));
  });
}
