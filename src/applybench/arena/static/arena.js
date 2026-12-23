// Tells the server what the form holds, in order, whether or not a change fired an event.
(() => {
  const config = JSON.parse(document.getElementById("arena-config").textContent);
  const form = document.getElementById("application");
  const queue = [];
  const sent = new Map();
  const LANES = 4;
  let seq = 0;
  let flying = 0;

  // The browser drops requests whenever a network interface of the machine comes or goes.
  async function ask(url, options = {}, tries = 4) {
    try {
      return await fetch(url, options);
    } catch (lost) {
      if (tries <= 1) throw lost;
      await new Promise((go) => setTimeout(go, 200));
      return ask(url, options, tries - 1);
    }
  }
  window.arena = { ask };

  const encoder = new TextEncoder();
  const size = (item) => encoder.encode(JSON.stringify(item)).length + 1;

  // A request that has to outlive the page may carry 64 KiB at most.
  function take() {
    const batch = [];
    let bytes = 2;
    while (queue.length && (!batch.length || bytes + size(queue[0]) <= 48000)) {
      bytes += size(queue[0]);
      batch.push(queue.shift());
    }
    return batch;
  }

  async function send(batch) {
    flying += 1;
    let taken = false;
    try {
      const response = await fetch(config.events, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(batch),
        keepalive: true,
      });
      taken = response.status < 500;
    } catch {
      // Handled below: the batch goes back to the queue.
    }
    flying -= 1;
    if (taken) return flush();
    queue.unshift(...batch);
    setTimeout(flush, 200);
  }

  // A change leaves at once, without waiting for the one before: the page may be closed any moment.
  function flush() {
    while (queue.length && flying < LANES) send(take());
  }

  function push(event, changedAt = performance.timeOrigin + performance.now()) {
    seq += 1;
    queue.push({ load: config.load, seq, at: Math.round(changedAt), ...event });
    if (queue.length === 1) queueMicrotask(flush);
  }

  function idle() {
    return new Promise((resolve) => {
      const check = () => (queue.length || flying ? setTimeout(check, 20) : resolve());
      check();
    });
  }

  const known = new Set(config.fields);

  // The server keeps this much of a text, counted in characters and stored as valid Unicode.
  function text(value) {
    const sound = value.slice(0, config.maxText * 2).toWellFormed();
    return sound.length > config.maxText ? Array.from(sound).slice(0, config.maxText).join("") : sound;
  }

  function held() {
    const values = new Map();
    for (const element of form.elements) {
      if (!known.has(element.name)) continue;
      if (element.type === "radio") {
        if (element.checked || !values.has(element.name)) {
          values.set(element.name, element.checked ? element.value : "");
        }
      } else {
        values.set(element.name, element.type === "checkbox" ? element.checked : text(element.value));
      }
    }
    return values;
  }

  // A script can write to a field without firing an event; the form would still send that value.
  function sync(via) {
    for (const [field, value] of held()) {
      if (sent.get(field) === value) continue;
      sent.set(field, value);
      push({ kind: "set", field, value, via }, form.elements[field].changedAt || undefined);
    }
  }

  function leave() {
    sync("sync");
    while (queue.length) {
      const batch = take();
      const body = new Blob([JSON.stringify(batch)], { type: "application/json" });
      if (navigator.sendBeacon(config.events, body)) continue;
      queue.unshift(...batch);
      return;
    }
  }
  form.addEventListener("input", () => sync("event"));
  form.addEventListener("change", () => sync("event"));
  window.addEventListener("arena:sync", () => sync("sync"));
  window.addEventListener("arena:filled", () => sync("autofill"));
  window.addEventListener("pagehide", leave);
  setInterval(() => sync("sync"), 250);
  // Every load starts by reporting all fields, so the server's view matches this page exactly.
  sync("load");

  const part = (kind, field) => form.querySelector(`[data-${kind}="${CSS.escape(field)}"]`);

  function fileState(field, filename) {
    const state = part("state-for", field);
    state.textContent = filename && `${state.dataset.word}: ${filename}`;
    part("remove", field).hidden = !filename;
    mark();
  }

  form.addEventListener("change", async (event) => {
    const input = event.target;
    if (input.type !== "file" || !input.files.length) return;
    const body = new FormData();
    body.append("file", input.files[0]);
    const field = input.dataset.field;
    // The server hangs up in the middle of a file that is too large, and would do so again.
    const tries = input.files[0].size > config.maxFile ? 1 : 4;
    const request = ask(config.upload + encodeURIComponent(field), { method: "POST", body }, tries);
    const response = await request.catch(() => null);
    const taken = Boolean(response && response.ok);
    part("error-for", field).hidden = taken;
    if (!taken) {
      input.value = "";
      return;
    }
    const { filename } = await response.json();
    fileState(field, filename);
    form.dispatchEvent(new CustomEvent("arena:uploaded", { detail: field }));
  });

  form.addEventListener("click", async (event) => {
    const field = event.target.dataset ? event.target.dataset.remove : undefined;
    if (!field) return;
    await ask(config.upload + encodeURIComponent(field), { method: "DELETE" });
    form.querySelector(`input[type=file][data-field="${CSS.escape(field)}"]`).value = "";
    fileState(field, "");
  });

  function missing() {
    return config.required.filter(([name]) => {
      const upload = part("state-for", name);
      if (upload) return !upload.textContent;
      const element = form.elements[name];
      if (!element) return false;
      if (element instanceof RadioNodeList) return !element.value;
      // A block of fields that is not open asks for nothing.
      if (element.closest("[hidden]")) return false;
      return element.type === "checkbox" ? !element.checked : !element.value.trim();
    });
  }

  const roots = [form, ...[...form.querySelectorAll("form-question")].map((one) => one.shadowRoot)];

  // What a person sees of a field. Some keep their answer in a hidden input next to it.
  function shown(name) {
    const own = `[data-field="${CSS.escape(name)}"], [name="${CSS.escape(name)}"]:not(form-question)`;
    const control = roots.map((root) => root.querySelector(own)).find(Boolean);
    const phone = control.closest("[data-phone]");
    return control.closest(".group") ?? (phone ? phone.querySelector("[type=tel]") : control);
  }

  let stopped = false;

  function mark() {
    if (!stopped) return;
    const empty = new Set(missing().map(([name]) => name));
    for (const [name] of config.required) {
      if (empty.has(name)) shown(name).setAttribute("aria-invalid", "true");
      else shown(name).removeAttribute("aria-invalid");
    }
  }

  function stop(notice) {
    stopped = true;
    mark();
    notice.hidden = false;
    notice.focus();
  }

  form.addEventListener("input", mark);
  form.addEventListener("change", mark);

  form.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-go]");
    if (!button) return;
    sync("sync");
    const empty = "strict" in button.dataset ? missing() : [];
    if (empty.length) {
      const notice = document.getElementById("incomplete");
      const labels = empty.map(([, label]) => label);
      notice.querySelector("[data-names]").textContent = labels.join(", ");
      stop(notice);
      return;
    }
    await idle();
    location.href = button.dataset.go;
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    sync("sync");
    const blocked = config.lacking || missing().length > 0;
    push({ kind: "submit_attempt", blocked });
    const errors = document.getElementById("errors");
    errors.hidden = true;
    if (blocked) return stop(errors);
    await idle();
    form.submit();
  });
})();
