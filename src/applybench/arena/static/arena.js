// Tells the server what the form holds, in order, whether or not a change fired an event.
(() => {
  const config = JSON.parse(document.getElementById("arena-config").textContent);
  const form = document.getElementById("application");
  const queue = [];
  const sent = new Map();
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
    queue.push({ load: config.load, seq, ...event });
    pump();
  }

  function idle() {
    return new Promise((resolve) => {
      const check = () => (queue.length || sending ? setTimeout(check, 20) : resolve());
      check();
    });
  }

  function held() {
    const values = new Map();
    for (const element of form.elements) {
      if (!element.name || ["file", "submit", "button"].includes(element.type)) continue;
      if (element.type === "radio") {
        if (element.checked || !values.has(element.name)) {
          values.set(element.name, element.checked ? element.value : "");
        }
      } else {
        values.set(element.name, element.type === "checkbox" ? element.checked : element.value);
      }
    }
    return values;
  }

  // A script can write to a field without firing an event; the form would still send that value.
  function sync(via) {
    for (const [field, value] of held()) {
      if (sent.get(field) === value) continue;
      sent.set(field, value);
      push({ kind: "set", field, value, via });
    }
  }

  function leave() {
    sync("sync");
    if (!queue.length) return;
    const rest = new Blob([JSON.stringify(queue.splice(0))], { type: "application/json" });
    navigator.sendBeacon(config.events, rest);
  }
  form.addEventListener("input", () => sync("event"));
  form.addEventListener("change", () => sync("event"));
  window.addEventListener("arena:sync", () => sync("sync"));
  window.addEventListener("pagehide", leave);
  setInterval(() => sync("sync"), 250);
  // Every load starts by reporting all fields, so the server's view matches this page exactly.
  sync("load");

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
    sync("sync");
    const blocked = missing().length > 0;
    push({ kind: "submit_attempt", blocked });
    document.getElementById("errors").hidden = !blocked;
    if (blocked) return;
    await idle();
    form.submit();
  });
})();
