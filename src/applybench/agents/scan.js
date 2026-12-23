// Lists form controls with the label a person would read next to each.
() => {
  const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : "");
  // A field can be a web component. Its control then sits in a shadow root of its own.
  const roots = [document];
  for (const host of document.querySelectorAll("form *")) if (host.shadowRoot) roots.push(host.shadowRoot);
  const outside = (el, selector) => {
    const { host } = el.getRootNode();
    return el.closest(selector) || (host ? outside(host, selector) : null);
  };
  const labelOf = (el) => {
    const root = el.getRootNode();
    const ids = el.getAttribute("aria-labelledby");
    const named = ids ? ids.split(" ").map((id) => text(root.getElementById(id))).join(" ").trim() : "";
    if (named) return named;
    if (el.id) {
      const direct = root.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (direct) return text(direct);
    }
    const wrap = el.closest("label");
    if (wrap) return text(wrap.querySelector(".label-text") || wrap);
    return el.getAttribute("aria-label") || "";
  };
  const groupLabel = (el) => {
    const group = el.closest('fieldset, [role="radiogroup"], [role="group"]');
    if (!group) return "";
    return group.tagName === "FIELDSET" ? text(group.querySelector("legend")) : labelOf(group);
  };
  const isVisible = (el) => {
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return (
      box.width > 1 && box.height > 1 && box.right > 0 && box.bottom > 0 &&
      style.visibility !== "hidden" && style.display !== "none" &&
      !outside(el, '[aria-hidden="true"]')
    );
  };
  const isRequired = (el, label) =>
    el.getAttribute("aria-required") === "true" || /\*|\(required\)|\(wymagane\)/.test(label);
  const typeOf = (el) => {
    if (el.getAttribute("role") === "combobox") return "combobox";
    if (el.tagName === "SELECT") return "select";
    return el.tagName === "TEXTAREA" ? "textarea" : el.type;
  };
  // A month, a phone number or a row of buttons is one question, answered in a hidden input.
  const partOf = (el) => {
    const widget = el.closest("[data-month], [data-phone], [data-buttons]");
    if (!widget) return null;
    const type = Object.keys(widget.dataset).find((key) => ["month", "phone", "buttons"].includes(key));
    return { widget, type, name: widget.querySelector("input[type=hidden]").name };
  };
  const seen = new Map();
  const controls = roots.flatMap((root) => [
    ...root.querySelectorAll("input, select, textarea, [data-buttons] button"),
  ]);
  for (const el of controls) {
    const part = partOf(el);
    const name = part ? part.name : el.name || el.dataset.field;
    // A block or a question that is not open is not on the page yet.
    if (!name || el.type === "hidden" || outside(el, "[hidden]")) continue;
    const visible = isVisible(el);
    if (part && part.type !== "buttons") {
      const main = part.type === "phone" ? part.widget.querySelector("input[type=tel]") : el;
      const label = part.type === "phone" ? labelOf(main) : groupLabel(el);
      const required = isRequired(main, label);
      seen.set(name, { name, type: part.type, label, visible, required, options: [] });
      continue;
    }
    if (el.type === "radio" || part) {
      if (!seen.has(name)) {
        const label = groupLabel(el);
        const type = part ? part.type : "radio";
        seen.set(name, { name, type, label, visible, required: isRequired(el, label), options: [] });
      }
      seen.get(name).options.push({ value: el.value, label: text(part ? el : el.closest("label")) });
      continue;
    }
    const options = [...(el.options || [])]
      .filter((option) => option.value)
      .map((option) => ({ value: option.value, label: text(option) }));
    const label = labelOf(el);
    const required = isRequired(el, label);
    seen.set(name, { name, type: typeOf(el), label, visible, required, options });
  }
  return [...seen.values()];
}
