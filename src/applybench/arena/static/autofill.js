// Reads the uploaded resume and fills the form in, over whatever is there.
(() => {
  const form = document.getElementById("application");
  const status = document.querySelector("[data-reading]");
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const TINT = "color-mix(in srgb, var(--accent) 24%, var(--bg))";

  form.addEventListener("arena:uploaded", async (event) => {
    if (event.detail !== status.dataset.field) return;
    status.dataset.reading = "busy";
    status.textContent = status.dataset.busy;
    const response = await fetch(status.dataset.href).catch(() => null);
    const read = response?.ok ? Object.entries(await response.json()) : [];
    // What was typed until now goes on record before it is lost.
    window.dispatchEvent(new Event("arena:sync"));
    for (const [name, value] of read) {
      const control = form.elements[name];
      control.value = value;
      if (!still) control.animate([{ backgroundColor: TINT }, {}], { duration: 1200, easing: "ease-out" });
    }
    window.dispatchEvent(new Event("arena:filled"));
    status.textContent = status.dataset.done.replace("{n}", read.length);
    status.dataset.reading = "done";
  });
})();
