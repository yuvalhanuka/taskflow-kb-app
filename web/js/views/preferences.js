import { MAX_TEXT_CHARS, api } from "../api.js";
import { button, emptyState, formatDate, h, segmented } from "../dom.js";
import { onChange, poll } from "../polling.js";
import { openSheet } from "../sheet.js";

const AGENTS = [["kb_editor", "KB Editor"], ["support_assistant", "Support Assistant"]];
const ADD = { title: "Add a preference", confirmLabel: "Add" };
const EDIT = { title: "Edit this preference", confirmLabel: "Save" };
const MESSAGE = "The agent follows it from its next reply.";

let agent = "kb_editor";

/** Ask for the text of a preference; resolves to null when cancelled or empty. */
async function askText(labels, text = "") {
  const field = h("textarea", { class: "field", rows: 4, maxlength: MAX_TEXT_CHARS, "aria-label": "Preference" }, text);
  const confirmed = await openSheet({ ...labels, message: MESSAGE, content: field });
  return (confirmed && field.value.trim()) || null;
}

const confirmDelete = (text) =>
  openSheet({ title: "Delete this preference?", message: `“${text}”`, confirmLabel: "Delete", style: "destructive" });

function preferenceRow({ id, preference, created_at: createdAt }, { edit, remove }) {
  return h(
    "li",
    { class: "record" },
    h("p", { class: "meta" }, formatDate(createdAt)),
    h("p", { class: "record-text" }, preference),
    h("div", { class: "toolbar-controls" }, button("Edit", () => edit(id, preference)), button("Delete", () => remove(id, preference))),
  );
}

/** Show what each agent learned, and let the user add, edit and delete it. */
export function preferencesView(root, { signal }) {
  const list = h("ul", { class: "records" });
  const status = h("p", { class: "hint", role: "status" });
  const empty = () => h("li", {}, emptyState("No Preferences Yet", "The agent saves what it learns from your feedback here. You can also add one."));
  const draw = onChange(({ preferences }) => {
    list.replaceChildren(...(preferences.length ? preferences.map((item) => preferenceRow(item, { edit, remove })) : [empty()]));
  });
  const refresh = async () => {
    const shown = agent;
    const preferences = await api.preferences(shown);
    if (!signal.aborted && shown === agent) draw({ shown, preferences });
  };
  const report = (error) => (status.textContent = error.message);
  const save = async (action, message) => {
    try {
      await action();
      status.textContent = message;
    } catch (error) {
      report(error);
    }
    await refresh().catch(report);
  };
  const add = async () => {
    const text = await askText(ADD);
    if (text) await save(() => api.addPreference(agent, text), "Preference added.");
  };
  const edit = async (id, current) => {
    const text = await askText(EDIT, current);
    if (text && text !== current) await save(() => api.updatePreference(agent, id, text), "Preference saved.");
  };
  const remove = async (id, text) => {
    if (await confirmDelete(text)) await save(() => api.deletePreference(agent, id), "Preference deleted.");
  };
  const choose = (value) => {
    agent = value;
    status.textContent = "";
    refresh().catch(report);
  };
  const controls = h("div", { class: "toolbar-controls" }, segmented("Agent", AGENTS, agent, choose), button("Add", add, { iconName: "plus" }));
  const header = h("header", { class: "toolbar" }, h("h1", {}, "Preferences"), controls);
  root.append(h("section", { class: "pane" }, header, status, list));
  poll(refresh, signal);
}
