/** What every page needs: the switch between light and dark, and one tooltip for all marks. */
const root = document.documentElement;

/** The bar of a phone's browser follows the system by itself, but not a reader. */
function paintBar(): void {
  const { backgroundColor } = getComputedStyle(document.body);
  for (const bar of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
    bar.content = backgroundColor;
  }
}
if (root.dataset["theme"]) paintBar();

document.getElementById("theme")?.addEventListener("click", () => {
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const now = root.dataset["theme"] ?? (dark ? "dark" : "light");
  const next = now === "dark" ? "light" : "dark";
  root.dataset["theme"] = next;
  paintBar();
  try {
    localStorage.setItem("theme", next);
  } catch {
    // A browser that keeps nothing still gets the switch for this page.
  }
});

const tip = document.getElementById("tip");

function show(mark: HTMLElement): void {
  if (!tip) return;
  tip.textContent = mark.dataset["tip"] ?? "";
  tip.hidden = false;
  const place = mark.getBoundingClientRect();
  const half = tip.offsetWidth / 2;
  const middle = place.left + place.width / 2;
  const left = Math.min(Math.max(middle, half + 8), root.clientWidth - half - 8);
  const above = place.top > tip.offsetHeight + 12;
  const top = above ? place.top - tip.offsetHeight - 8 : place.bottom + 8;
  tip.style.transform = `translate(${String(left - half)}px, ${String(top)}px)`;
}

function hide(): void {
  if (tip) tip.hidden = true;
}

const marked = (event: Event): HTMLElement | null =>
  event.target instanceof Element ? event.target.closest<HTMLElement>("[data-tip]") : null;

for (const kind of ["pointerover", "focusin"]) {
  document.addEventListener(kind, (event) => {
    const mark = marked(event);
    if (mark) show(mark);
    else hide();
  });
}
document.addEventListener("focusout", hide);
document.addEventListener("scroll", hide, { capture: true, passive: true });
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") hide();
});
