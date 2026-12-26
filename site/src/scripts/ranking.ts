/** The ranking under the pointer, a finger or the keyboard, and its pens when it comes into view. */
import { stripName } from "../lib/format";
import { type Piece, drawn } from "../lib/line";

const LONG = 1500;

function start(ranking: HTMLElement): void {
  const slip = ranking.querySelector<HTMLElement>("[data-slip]");
  if (!slip) return;
  const rows = [...ranking.querySelectorAll<HTMLElement>(".row")].map((row) => ({
    row,
    cells: [...row.querySelectorAll<HTMLElement>(".cell")],
  }));
  const part = (name: string) => slip.querySelector<HTMLElement>(`[data-${name}]`);
  const line = slip.querySelector<SVGSVGElement>(".line");
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  let shown: HTMLElement | undefined;

  function write(name: string, text = ""): void {
    const place = part(name);
    if (place) place.textContent = text;
  }

  function paint(marks: string): void {
    if (!line) return;
    const beat = 40;
    const paper = { beat, swing: 24 };
    line.setAttribute("viewBox", `0 -26 ${String(marks.length * beat)} 52`);
    line.replaceChildren(
      ...drawn(marks, paper, { seed: 9, calm: 0.24, strokes: 7 }).map(({ broken, d }: Piece) => {
        const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
        path.setAttribute("d", d);
        if (broken) path.classList.add("lie");
        return path;
      }),
    );
    if (calm.matches) return;
    line.animate([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 -2% 0 0)" }], {
      duration: 420,
      easing: "cubic-bezier(0.23, 1, 0.32, 1)",
    });
  }

  function show(cell: HTMLElement): void {
    if (cell === shown) return;
    const row = rows.find(({ cells }) => cells.includes(cell));
    if (!row || !slip) return;
    shown = cell;
    const { form = "", task, marks = "", verdict, trouble, asked, said, lang } = cell.dataset;
    for (const { cells } of rows) {
      for (const it of cells) it.toggleAttribute("data-same", it.dataset["form"] === form);
    }
    const agent = part("agent");
    const voice = row.row.dataset["voiceOf"] ?? "neon";
    agent?.setAttribute("data-voice", voice);
    part("said")?.setAttribute("data-voice", voice);
    for (const name of ["asked", "said"]) part(name)?.setAttribute("lang", lang ?? "en");
    write("agent", row.row.dataset["agent"]);
    write("task", task);
    write("verdict", verdict);
    write("trouble", trouble ? `${trouble}.` : "");
    write("asked", asked);
    write("said", said);
    const replay = part("replay");
    const address = cell.getAttribute("href");
    if (address) replay?.setAttribute("href", address);
    else replay?.removeAttribute("href");
    // On the way to the replay the slip turns into its timeline.
    const scene = address?.split("/").at(-2);
    slip.style.viewTransitionName = scene ? stripName(scene) : "none";
    paint(marks);
  }

  // One stop for the Tab key in each row, the arrows do the rest.
  for (const { cells } of rows) {
    cells.forEach((cell, index) => {
      cell.tabIndex = index === 0 ? 0 : -1;
      if (cell.matches("a")) return;
      cell.setAttribute("role", "button");
      cell.setAttribute("aria-label", cell.dataset["told"] ?? "");
      cell.removeAttribute("aria-hidden");
    });
  }

  const under = (event: Event) =>
    event.target instanceof Element ? event.target.closest<HTMLElement>(".cell") : null;

  ranking.addEventListener("pointerover", (event) => {
    const cell = event.pointerType === "mouse" && under(event);
    if (cell) show(cell);
  });
  ranking.addEventListener("focusin", (event) => {
    const cell = under(event);
    if (!cell) return;
    for (const { cells } of rows) {
      if (cells.includes(cell)) for (const it of cells) it.tabIndex = it === cell ? 0 : -1;
    }
    show(cell);
  });

  // A finger first has to see what it is on. The slip has the link.
  let finger = false;
  ranking.addEventListener("pointerdown", (event) => {
    finger = event.pointerType === "touch";
  });
  ranking.addEventListener("click", (event) => {
    const cell = under(event);
    if (!cell) return;
    if (finger) event.preventDefault();
    show(cell);
  });

  ranking.addEventListener("keydown", (event) => {
    const cell = under(event);
    const place = rows.findIndex(({ cells }) => cell && cells.includes(cell));
    const own = rows[place]?.cells;
    if (!cell || !own || event.altKey || event.ctrlKey || event.metaKey) return;
    const index = own.indexOf(cell);
    const next = {
      ArrowLeft: own[index - 1],
      ArrowRight: own[index + 1],
      ArrowUp: rows[place - 1]?.cells[index],
      ArrowDown: rows[place + 1]?.cells[index],
      Home: own[0],
      End: own.at(-1),
    }[event.key];
    if (!next) return;
    event.preventDefault();
    next.focus();
  });

  const telling =
    rows.flatMap(({ cells }) => cells).find((it) => it.dataset["said"] && it.matches("a")) ??
    rows[0]?.cells[0];
  slip.hidden = false;
  if (telling) show(telling);

  if (calm.matches) return;
  for (const { row, cells } of rows) {
    const lines = [...row.querySelectorAll<SVGSVGElement>(".comb .line")];
    const count = row.querySelector<HTMLElement>("[data-count]");
    const whole = count?.dataset["count"] ?? "";
    // A pen that has not started yet has written nothing.
    for (const it of lines) it.style.clipPath = "inset(0 100% 0 0)";
    if (count) count.textContent = "0";
    new IntersectionObserver(
      ([entry], watch) => {
        if (!entry?.isIntersecting) return;
        watch.disconnect();
        lines.forEach((it, index) => {
          it.style.clipPath = "";
          it.animate([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" }], {
            duration: LONG / lines.length,
            delay: (LONG / lines.length) * index,
            fill: "backwards",
          });
        });
        let ready = 0;
        cells.forEach((cell, index) => {
          if (cell.dataset["state"] !== "right") return;
          setTimeout(
            () => {
              ready += 1;
              if (count) count.textContent = String(ready);
            },
            (LONG * (index + 1)) / cells.length,
          );
        });
        setTimeout(() => {
          if (count) count.textContent = whole;
        }, LONG + 60);
      },
      { threshold: 0.35 },
    ).observe(row);
  }
}

const ranking = document.querySelector<HTMLElement>("[data-ranking]");
if (ranking) start(ranking);
