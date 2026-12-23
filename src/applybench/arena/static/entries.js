// Controls a plain form has no element for: a month in two parts and blocks that repeat.
(() => {
  const clear = (control) => {
    if (control.type === "checkbox") control.checked = false;
    else control.value = "";
    control.dispatchEvent(new Event("change", { bubbles: true }));
  };

  for (const box of document.querySelectorAll("[data-month]")) {
    const month = box.querySelector("select");
    const year = box.querySelector("input[inputmode]");
    const joined = box.querySelector("input[type=hidden]");
    const join = () => {
      const written = year.value.trim();
      joined.value = month.value || written ? `${written}-${month.value}` : "";
    };
    box.addEventListener("input", join);
    box.addEventListener("change", join);
  }

  // Ticking "I currently work here" takes the end date away, with whatever was in it.
  for (const tick of document.querySelectorAll("[data-hides]")) {
    const row = document.querySelector(`[data-month="${CSS.escape(tick.dataset.hides)}"]`).closest(".row");
    const toggle = () => {
      row.hidden = tick.checked;
      if (tick.checked) row.querySelectorAll("select, input[inputmode]").forEach(clear);
    };
    tick.addEventListener("change", toggle);
    toggle();
  }

  for (const list of document.querySelectorAll("[data-entries]")) {
    const blocks = [...list.querySelectorAll("[data-entry]")];
    const add = list.querySelector("[data-add-entry]");
    const refresh = () => {
      add.hidden = blocks.every((block) => !block.hidden);
    };
    add.addEventListener("click", () => {
      const next = blocks.find((block) => block.hidden);
      next.hidden = false;
      next.dataset.fresh = "";
      next.querySelector("input, select").focus();
      refresh();
    });
    for (const block of blocks) {
      block.querySelector("[data-remove-entry]").addEventListener("click", () => {
        block.querySelectorAll("select, input:not([type=hidden])").forEach(clear);
        block.hidden = true;
        refresh();
        add.focus();
      });
    }
    refresh();
  }
})();
