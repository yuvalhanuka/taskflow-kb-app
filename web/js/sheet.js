import { button, h } from "./dom.js";

/** Open a modal sheet; resolves to true when confirmed and false when dismissed. */
export function openSheet({ title, message, content = null, confirmLabel, style = "prominent" }) {
  return new Promise((resolve) => {
    const dialog = h("dialog", { class: "sheet", "aria-labelledby": "sheet-title" });
    const close = (confirmed) => {
      dialog.close();
      resolve(confirmed);
    };
    const cancel = button("Cancel", () => close(false));
    const confirm = button(confirmLabel, () => close(true), { style });
    dialog.append(h("h2", { id: "sheet-title" }, title), h("p", {}, message));
    if (content) dialog.append(content);
    dialog.append(h("div", { class: "sheet-actions" }, cancel, confirm));
    dialog.addEventListener("cancel", () => resolve(false));
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  });
}
