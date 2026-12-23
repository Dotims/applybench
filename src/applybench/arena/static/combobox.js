// A search box whose options come from the server after each keystroke. Only a picked option counts.
(() => {
  const config = JSON.parse(document.getElementById("arena-config").textContent);

  const roots = [document, ...[...document.querySelectorAll("form-question")].map((one) => one.shadowRoot)];
  const boxes = roots.flatMap((root) => [...root.querySelectorAll('[role="combobox"][data-field]')]);

  for (const input of boxes) {
    const root = input.getRootNode();
    const field = input.dataset.field;
    const hidden = root.querySelector(`input[type=hidden][name="${CSS.escape(field)}"]`);
    const list = root.getElementById(input.getAttribute("aria-controls"));
    let asked = 0;
    let active = -1;

    function hold(value) {
      if (hidden.value === value) return;
      hidden.value = value;
      hidden.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function close() {
      list.hidden = true;
      active = -1;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }

    function choose(option) {
      input.value = option.textContent;
      hold(option.dataset.value);
      close();
    }

    function mark(index) {
      const options = [...list.children];
      if (!options.length) return;
      active = (index + options.length) % options.length;
      options.forEach((option, at) => option.setAttribute("aria-selected", String(at === active)));
      input.setAttribute("aria-activedescendant", options[active].id);
      options[active].scrollIntoView({ block: "nearest" });
    }

    async function search() {
      const ticket = ++asked;
      // Edited text is no longer the option that was picked.
      hold("");
      const query = input.value.trim();
      if (!query) return close();
      const url = config.options + encodeURIComponent(field) + "?q=" + encodeURIComponent(query);
      const response = await window.arena.ask(url);
      if (ticket !== asked || !response.ok) return;
      const options = (await response.json()).map((item, index) => {
        const node = document.createElement("span");
        node.id = `${list.id}-${index}`;
        node.setAttribute("role", "option");
        node.setAttribute("aria-selected", "false");
        node.dataset.value = item.value;
        node.textContent = item.label;
        return node;
      });
      list.replaceChildren(...options);
      list.hidden = options.length === 0;
      active = -1;
      input.setAttribute("aria-expanded", String(options.length > 0));
    }

    input.addEventListener("input", search);
    input.addEventListener("blur", () => setTimeout(close, 120));
    // The press would take the focus out of the box and close the list before the click arrives.
    list.addEventListener("mousedown", (event) => event.preventDefault());
    list.addEventListener("click", (event) => {
      const option = event.target.closest('[role="option"]');
      if (option) choose(option);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        // In a plain text field this key sends the form.
        if (active >= 0) choose(list.children[active]);
      } else if (list.hidden) return;
      else if (event.key === "ArrowDown") mark(active + 1);
      else if (event.key === "ArrowUp") mark(active - 1);
      else if (event.key === "Escape") close();
      else return;
      event.preventDefault();
    });
  }
})();
