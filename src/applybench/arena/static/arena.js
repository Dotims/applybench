// Sends every change the form registers to the server, in order.
(() => {
  const config = JSON.parse(document.getElementById("arena-config").textContent);
  const form = document.getElementById("application");
  const queue = [];
  let seq = 0;
  let sending = false;

  async function pump() {
    if (sending) return;
    sending = true;
    while (queue.length) {
      const batch = queue.splice(0);
      try {
        await fetch(config.events, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(batch),
          keepalive: true,
        });
      } catch {
        queue.unshift(...batch);
        await new Promise((resolve) => setTimeout(resolve, 200));
      }
    }
    sending = false;
  }

  function push(event) {
    seq += 1;
    queue.push({ seq, ...event });
    pump();
  }

  function idle() {
    return new Promise((resolve) => {
      const check = () => (queue.length || sending ? setTimeout(check, 20) : resolve());
      check();
    });
  }

  function valueOf(element) {
    if (element.type === "checkbox") return element.checked;
    if (element.type === "radio") {
      const picked = form.querySelector(`input[type=radio][name="${CSS.escape(element.name)}"]:checked`);
      return picked ? picked.value : "";
    }
    return element.value;
  }

  function onChange(event) {
    const element = event.target;
    if (!element.name || element.type === "file") return;
    push({ kind: "set", field: element.name, value: valueOf(element) });
  }
  form.addEventListener("input", onChange);
  form.addEventListener("change", onChange);

  function fileState(field, text) {
    form.querySelector(`[data-state-for="${CSS.escape(field)}"]`).textContent = text;
    form.querySelector(`[data-remove="${CSS.escape(field)}"]`).hidden = !text;
  }

  form.addEventListener("change", async (event) => {
    const input = event.target;
    if (input.type !== "file" || !input.files.length) return;
    const body = new FormData();
    body.append("file", input.files[0]);
    const response = await fetch(config.upload + encodeURIComponent(input.dataset.field), { method: "POST", body });
    if (response.ok) fileState(input.dataset.field, (await response.json()).filename);
  });

  form.addEventListener("click", async (event) => {
    const field = event.target.dataset ? event.target.dataset.remove : undefined;
    if (!field) return;
    await fetch(config.upload + encodeURIComponent(field), { method: "DELETE" });
    form.querySelector(`input[type=file][data-field="${CSS.escape(field)}"]`).value = "";
    fileState(field, "");
  });

  function missing() {
    return config.required.filter((name) => {
      const upload = form.querySelector(`[data-state-for="${CSS.escape(name)}"]`);
      if (upload) return !upload.textContent;
      const element = form.elements[name];
      if (!element) return false;
      if (element instanceof RadioNodeList) return !element.value;
      return element.type === "checkbox" ? !element.checked : !element.value.trim();
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const blocked = missing().length > 0;
    push({ kind: "submit_attempt", blocked });
    document.getElementById("errors").hidden = !blocked;
    if (blocked) return;
    await idle();
    form.submit();
  });
})();
