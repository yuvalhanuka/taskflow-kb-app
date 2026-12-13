const SVG_NS = "http://www.w3.org/2000/svg";

/** Create an element. `on*` props become listeners, the rest become attributes. */
export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) setProp(element, name, value);
  element.append(...children.flat().filter((child) => child !== null && child !== undefined));
  return element;
}

function setProp(element, name, value) {
  if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
  else if (value === true) element.setAttribute(name, "");
  else if (value !== false && value !== null && value !== undefined) element.setAttribute(name, value);
}

/** Create a decorative icon from the local sprite. */
export function icon(name) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `icons.svg#${name}`);
  svg.append(use);
  return svg;
}

export function button(label, onclick, { style = "tinted", iconName = null, ...props } = {}) {
  const content = [iconName && icon(iconName), h("span", {}, label)].filter(Boolean);
  return h("button", { type: "button", class: `btn btn--${style}`, onclick, ...props }, content);
}

/** Create a back link; `narrowOnly` hides it when the list is already on screen. */
export function backLink(label, href, narrowOnly = false) {
  return h("a", { class: narrowOnly ? "back narrow-only" : "back", href }, icon("back"), label);
}

/** Create a segmented control that keeps its own selected state and focus. */
export function segmented(label, options, selected, onselect) {
  const group = h("div", { class: "segmented", role: "group", "aria-label": label });
  const select = (value) => {
    for (const item of group.children) item.setAttribute("aria-pressed", item.value === value);
    onselect(value);
  };
  const items = options.map(([value, text]) =>
    h("button", { type: "button", value, "aria-pressed": String(value === selected), onclick: () => select(value) }, text),
  );
  group.append(...items);
  return group;
}

/** Create a message for an empty or failed view. */
export function emptyState(title, text, ...actions) {
  return h("div", { class: "empty" }, h("h2", {}, title), h("p", {}, text), actions);
}

/** Create a warning banner with an icon, so color is not the only signal. */
export function banner(text, ...actions) {
  return h("div", { class: "banner", role: "status" }, icon("warning"), h("p", {}, text), actions);
}

export function formatDate(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

/** Join the non-empty parts of a secondary text line. */
export function joinMeta(...parts) {
  return parts.filter(Boolean).join(" · ");
}
