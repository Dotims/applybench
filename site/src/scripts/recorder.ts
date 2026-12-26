/** Moves the paper on the start page. The pens stay where they are and follow their own lines. */
import { heightAt, repeated } from "../lib/line";
import { turnsOf } from "../lib/strip";

/** One question every 3 seconds. */
const PACE = 1 / 3;

function start(paper: HTMLElement): void {
  const beats = Number(paper.dataset["beats"]);
  const rolls = [...paper.querySelectorAll<HTMLElement>(".roll")];
  const words = [...paper.querySelectorAll<HTMLElement>(".questions > li, .says > span")].map(
    (it) => ({ it, at: Number(it.style.getPropertyValue("--at")), late: it.matches("span") }),
  );
  const pens = [...paper.querySelectorAll<HTMLElement>(".pen")].map((it, index) => ({
    it,
    turns: repeated(
      turnsOf(it.dataset["marks"] ?? "", Number(it.dataset["seed"]), index === 0),
      beats,
      3,
    ),
  }));
  const button = document.querySelector<HTMLButtonElement>("[data-pause]");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");

  let now = beats + Number(paper.dataset["still"]);
  let speed = 0;
  let last = 0;
  let frame = 0;
  let stopped = calm.matches;
  let looked = false;
  let seen = false;
  let held: { x: number; from: number } | undefined;

  const width = () => Number(getComputedStyle(paper).getPropertyValue("--beat"));

  function draw(): void {
    for (const roll of rolls) roll.style.setProperty("--u", now.toFixed(4));
    for (const { it, turns } of pens) it.style.setProperty("--y", heightAt(turns, now).toFixed(4));
    for (const { it, at, late } of words) {
      it.toggleAttribute("data-on", now > at + (late ? 0.3 : 0.02));
    }
  }

  function step(time: number): void {
    const passed = Math.min(50, time - last) / 1000;
    last = time;
    const wanted = stopped || looked || held || !seen ? 0 : PACE;
    speed += (wanted - speed) * Math.min(1, passed * 6);
    if (!held) now += speed * passed;
    now = beats + ((((now - beats) % beats) + beats) % beats);
    draw();
    frame = wanted || held || speed > 0.001 ? requestAnimationFrame(step) : 0;
  }

  function wake(): void {
    if (frame) return;
    last = performance.now();
    frame = requestAnimationFrame(step);
  }

  function say(): void {
    if (!button) return;
    button.hidden = false;
    button.dataset["state"] = stopped ? "still" : "moving";
    button.setAttribute("aria-label", stopped ? "Move the paper" : "Stop the paper");
    document.dispatchEvent(new CustomEvent("paper", { detail: { moving: !stopped } }));
  }

  button?.addEventListener("click", () => {
    stopped = !stopped;
    say();
    wake();
  });
  paper.addEventListener("pointerenter", ({ pointerType }) => {
    looked = pointerType === "mouse";
  });
  paper.addEventListener("pointerleave", () => {
    looked = false;
    wake();
  });
  paper.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || (event.target instanceof Element && event.target.closest("a")))
      return;
    held = { x: event.clientX, from: now };
    paper.toggleAttribute("data-held", true);
    paper.setPointerCapture(event.pointerId);
    wake();
  });
  paper.addEventListener("pointermove", (event) => {
    if (held) now = held.from - (event.clientX - held.x) / width();
  });
  for (const end of ["pointerup", "pointercancel"]) {
    paper.addEventListener(end, () => {
      held = undefined;
      paper.toggleAttribute("data-held", false);
    });
  }
  new IntersectionObserver(([entry]) => {
    seen = entry?.isIntersecting ?? false;
    if (seen) wake();
  }).observe(paper);
  say();
}

const paper = document.querySelector<HTMLElement>("[data-recorder]");
if (paper) start(paper);
