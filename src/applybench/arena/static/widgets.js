// Controls HTML has no element for. Each one keeps its answer in a hidden input.
(() => {
  const roots = [document, ...[...document.querySelectorAll("form-question")].map((one) => one.shadowRoot)];
  const everywhere = (selector) => roots.flatMap((root) => [...root.querySelectorAll(selector)]);

  const clear = (control) => {
    if (control.type === "checkbox") control.checked = false;
    else control.value = "";
    control.dispatchEvent(new Event("change", { bubbles: true }));
  };

  for (const box of everywhere("[data-month]")) {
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

  for (const box of everywhere("[data-phone]")) {
    const country = box.querySelector("select");
    const number = box.querySelector("input[type=tel]");
    const joined = box.querySelector("input[type=hidden]");
    const countries = [...country.options];

    // Some of these widgets understand a number typed with its country code, others drop the plus.
    const tidy = () => {
      let kept = number.value;
      if (kept.trimStart().startsWith("+") && "readsCode" in box.dataset) {
        const plain = kept.replace(/[^+\d]/g, "");
        const sharing = countries.filter((option) => plain.startsWith(option.dataset.dial));
        const named = sharing.find((option) => "leads" in option.dataset) ?? sharing[0];
        if (!named) return;
        if (!plain.startsWith(country.selectedOptions[0].dataset.dial)) country.value = named.value;
        const digits = [...named.dataset.dial.slice(1)].join("\\D*");
        kept = kept.replace(new RegExp(`^\\s*\\+\\D*${digits}\\D*`), "");
      } else {
        kept = kept.replace(/[^\d ]/g, "").trimStart();
      }
      // Setting a value moves the caret, even when the text stays the same.
      if (kept !== number.value) number.value = kept;
    };
    const join = () => {
      tidy();
      const written = number.value.trim();
      joined.value = written ? `${country.selectedOptions[0].dataset.dial} ${written}` : "";
    };
    box.addEventListener("input", join);
    box.addEventListener("change", join);
  }

  for (const row of everywhere("[data-buttons]")) {
    const held = row.querySelector("input[type=hidden]");
    const buttons = [...row.querySelectorAll("button")];
    for (const button of buttons) {
      button.addEventListener("click", () => {
        // Pressing the chosen button again takes the answer back.
        held.value = held.value === button.value ? "" : button.value;
        for (const one of buttons) one.setAttribute("aria-pressed", String(one.value === held.value));
        held.dispatchEvent(new Event("change", { bubbles: true }));
      });
    }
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
