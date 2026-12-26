/** The voices of the headline. They pass through it from left to right while the paper moves. */
const VOICES = ["krypton", "xenon", "radon", "argon", "neon"];

function start(headline: HTMLElement): void {
  const letters = [...headline.querySelectorAll<HTMLElement>("[data-voice]")];
  let turn = 0;
  let front = letters.length;
  let voice = "neon";
  let sweep = 0;
  let round = 0;

  /** The three letters at the front have not found their voice yet. */
  function step(): void {
    const looking = VOICES[(front * 3 + turn) % VOICES.length] ?? voice;
    letters[front]?.setAttribute("data-voice", looking);
    letters[front - 3]?.setAttribute("data-voice", voice);
    front += 1;
    if (front - 3 >= letters.length) {
      clearInterval(sweep);
      sweep = 0;
    }
  }

  function speak(next: string, pace: number): void {
    clearInterval(sweep);
    voice = next;
    front = 0;
    sweep = window.setInterval(step, pace);
  }

  function goOn(moving: boolean): void {
    clearInterval(round);
    if (!moving) return;
    round = window.setInterval(() => {
      if (document.hidden) return;
      speak(VOICES[turn % VOICES.length] ?? "neon", 34);
      turn += 1;
    }, 5200);
  }

  let moving = false;
  document.addEventListener("paper", (event) => {
    moving = (event as CustomEvent<{ moving: boolean }>).detail.moving;
    goOn(moving);
  });
  for (const pen of document.querySelectorAll<HTMLElement>(".pen")) {
    const own = pen.dataset["voice"] ?? "neon";
    for (const kind of ["pointerenter", "focus"]) {
      pen.addEventListener(kind, () => {
        goOn(false);
        speak(own, 9);
      });
    }
    for (const kind of ["pointerleave", "blur"]) {
      pen.addEventListener(kind, () => {
        goOn(moving);
      });
    }
  }
}

const headline = document.querySelector<HTMLElement>("[data-headline]");
if (headline) start(headline);
