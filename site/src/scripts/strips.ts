/** Lets the paper of each strip run under its pen once it comes into view, and again on a visit. */
import { heightAt, knots } from "../lib/line";

const RUNS = 1300;

function prepare(strip: HTMLElement): () => void {
  const record = strip.dataset["record"] ?? "";
  const turns = knots(record, { seed: Number(strip.dataset["seed"]), calm: 0.2, jitter: 0.46 });
  const line = strip.querySelector<SVGSVGElement>(".line");
  const pen = strip.querySelector<HTMLElement>(".pen");
  let frame = 0;
  // A pen that has not started yet has written nothing.
  if (line) line.style.transform = "translateX(100%)";
  return () => {
    if (frame || !line || !pen) return;
    const start = performance.now();
    const step = (time: number) => {
      const part = Math.min(1, Math.max(0, (time - start) / RUNS));
      const way = 1 - (1 - part) ** 2.2;
      line.style.transform = part < 1 ? `translateX(${((1 - way) * 100).toFixed(3)}%)` : "";
      pen.style.setProperty("--y", heightAt(turns, way * record.length).toFixed(3));
      frame = part < 1 ? requestAnimationFrame(step) : 0;
    };
    step(start);
  };
}

if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const runs = new Map<Element, () => void>();
  const seen = new IntersectionObserver(
    (entries) => {
      for (const { isIntersecting, target } of entries) {
        if (!isIntersecting) continue;
        seen.unobserve(target);
        runs.get(target)?.();
      }
    },
    { threshold: 0.25 },
  );
  // When the page scrolls, the strips pass under a pointer that nobody has moved.
  let pointer = { x: -1, y: -1 };
  addEventListener("pointermove", ({ clientX, clientY }) => {
    pointer = { x: clientX, y: clientY };
  });
  for (const strip of document.querySelectorAll<HTMLElement>(".run")) {
    const run = prepare(strip);
    const ink = strip.querySelector(".ink");
    if (ink) {
      runs.set(ink, run);
      seen.observe(ink);
    }
    strip.addEventListener("pointerenter", ({ pointerType, clientX, clientY }) => {
      const moved = clientX !== pointer.x || clientY !== pointer.y;
      if (pointerType === "mouse" && moved) run();
    });
  }
}
