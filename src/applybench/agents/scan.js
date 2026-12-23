// Lists form controls with the label a person would read next to each.
() => {
  const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : "");
  const labelOf = (el) => {
    const ids = el.getAttribute("aria-labelledby");
    const named = ids ? ids.split(" ").map((id) => text(document.getElementById(id))).join(" ").trim() : "";
    if (named) return named;
    if (el.id) {
      const direct = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (direct) return text(direct);
    }
    const wrap = el.closest("label");
    if (wrap) return text(wrap.querySelector(".label-text") || wrap);
    return el.getAttribute("aria-label") || "";
  };
  const groupLabel = (el) => {
    const set = el.closest("fieldset");
    if (set) return text(set.querySelector("legend"));
    const group = el.closest('[role="radiogroup"]');
    return group ? labelOf(group) : "";
  };
  const isVisible = (el) => {
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return (
      box.width > 1 && box.height > 1 && box.right > 0 && box.bottom > 0 &&
      style.visibility !== "hidden" && style.display !== "none" &&
      !el.closest('[aria-hidden="true"]')
    );
  };
  const typeOf = (el) => {
    if (el.getAttribute("role") === "combobox") return "combobox";
    if (el.tagName === "SELECT") return "select";
    return el.tagName === "TEXTAREA" ? "textarea" : el.type;
  };
  const seen = new Map();
  for (const el of document.querySelectorAll("form input, form select, form textarea")) {
    const name = el.name || el.dataset.field;
    if (!name || el.type === "hidden") continue;
    const visible = isVisible(el);
    if (el.type === "radio") {
      if (!seen.has(name)) {
        const label = groupLabel(el);
        seen.set(name, { name, type: "radio", label, visible, required: false, options: [] });
      }
      seen.get(name).options.push({ value: el.value, label: text(el.closest("label")) });
      continue;
    }
    const options = [...(el.options || [])]
      .filter((option) => option.value)
      .map((option) => ({ value: option.value, label: text(option) }));
    const label = labelOf(el);
    const required =
      el.getAttribute("aria-required") === "true" || /\*|\(required\)|\(wymagane\)/.test(label);
    seen.set(name, { name, type: typeOf(el), label, visible, required, options });
  }
  return [...seen.values()];
}
