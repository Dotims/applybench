// Reads the uploaded resume and fills the form in, over whatever is there.
(() => {
  const form = document.getElementById("application");
  const status = document.querySelector("[data-reading]");
  // The colour says that nobody has looked at this answer yet.
  const looked = (event) => delete event.target.dataset.fromResume;

  form.addEventListener("arena:uploaded", async (event) => {
    if (event.detail !== status.dataset.field) return;
    status.dataset.reading = "busy";
    status.textContent = status.dataset.busy;
    const response = await window.arena.ask(status.dataset.href).catch(() => null);
    const read = response?.ok ? Object.entries(await response.json()) : [];
    // What was typed until now goes on record before it is lost.
    window.dispatchEvent(new Event("arena:sync"));
    for (const [name, value] of read) {
      const control = form.elements[name];
      control.value = value;
      control.dataset.fromResume = "";
      // Leaving a field that was typed in before the upload fires a late "change".
      control.addEventListener("input", looked, { once: true });
    }
    window.dispatchEvent(new Event("arena:filled"));
    status.textContent = status.dataset.done.replace("{n}", read.length);
    status.dataset.reading = "done";
  });
})();
