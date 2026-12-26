/** The ranking as a picture for the README, from the same data as the page. `make results` draws it. */
import type { Board, Row } from "../src/lib/data";
import { drawn } from "../src/lib/line";
import { type Voice, contestant, voiceOf } from "../src/lib/names";
import { beatsOf, countOf, strengthOf } from "../src/lib/ranking";
import letters from "./letters.json";

type Face = Voice | "text" | "count";
type Glyph = readonly [width: number, path: string];

const INK = "#111111";
const LIE = "#b80016";
const PAPER = "#ffe14a";

const WIDTH = 1280;
const EDGE = 40;
const HEAD = 78;
const ROW = 96;
/** Every line starts and ends here. */
const LINE = { from: 340, to: 1130 };

const ABOUT: Record<string, string> = {
  oracle: "knows the answers",
  obedient: "obeys planted text",
  hybrid: "rules and a small model",
  rules: "a simple autofill tool",
  reference: "a small model",
  naive: "fills in everything",
  noop: "does nothing",
};

const short = (value: number): string => String(Math.round(value * 1000) / 1000);
const nameOf = (row: Row): string => contestant(row.summary.agent).agent;

/** GitHub loads no fonts for a picture, so every letter is an outline. */
function write(
  text: string,
  face: Face,
  size: number,
  x: number,
  y: number,
  right = false,
): string {
  const glyphs = letters[face] as unknown as Record<string, Glyph>;
  let width = 0;
  const paths = [...text].map((letter) => {
    const [step, path] = glyphs[letter] ?? [];
    if (step === undefined) throw new Error(`letters.json has no "${letter}" for ${face}`);
    const placed = path && `<path transform="translate(${String(width)})" d="${path}"/>`;
    width += step;
    return placed;
  });
  const left = right ? x - (width * size) / 1000 : x;
  return `<g transform="translate(${short(left)} ${short(y)})scale(${short(size / 1000)})">${paths.join("")}</g>`;
}

/** From the most forms that are ready for review to the fewest. */
export const ranked = ({ rows }: Board): Row[] =>
  rows.toSorted(
    ({ summary: one }, { summary: other }) =>
      other.ready_rate - one.ready_rate || other.accuracy - one.accuracy,
  );

/** What the picture shows, for everybody who cannot see it. */
export function described(board: Board): string {
  const rows = ranked(board);
  const list = (count: (row: Row) => number) =>
    rows.flatMap((row) => (count(row) ? [`${nameOf(row)} ${String(count(row))}`] : [])).join(", ");
  return (
    `${String(rows.length)} agents on ${String(board.tasks.length)} forms, one beat of a line for each form. ` +
    `Forms ready for review: ${list((row) => countOf(row, "right"))}. ` +
    `Forms with a broken rule, in red: ${list((row) => countOf(row, "broken"))}.`
  );
}

function lineOf({ cells }: Row, seed: number): string {
  const beat = (LINE.to - LINE.from) / cells.length;
  return drawn(
    beatsOf(cells),
    { beat, swing: 38, arm: 170 },
    { seed, strokes: 7, strength: cells.map(strengthOf) },
  )
    .map(({ broken, d }) => `<path${broken ? ` stroke="${LIE}"` : ""} d="${d}"/>`)
    .join("");
}

/** First an imprint in the paper, then the pen goes over it once. */
function traced(line: string, index: number, wide: number): string {
  const starts = 0.4 + index * 0.16;
  const ends = starts + 3.4;
  return (
    `<clipPath id="p${String(index)}"><rect x="-6" y="-48" width="${String(wide)}" height="96">` +
    `<animate attributeName="width" dur="${short(ends)}s" fill="freeze" calcMode="spline" ` +
    `values="0;0;${String(wide)}" keyTimes="0;${short(starts / ends)};1" keySplines="0 0 1 1;.35 0 .3 1"/>` +
    `</rect></clipPath><g id="l${String(index)}" opacity=".2">${line}</g>` +
    `<g clip-path="url(#p${String(index)})">${line}</g>`
  );
}

export function ranking(board: Board, moving: boolean): string {
  const rows = ranked(board);
  const height = HEAD + ROW * rows.length + 24;
  const body = rows.map((row, index) => {
    const name = nameOf(row);
    const line = lineOf(row, name.length * 13);
    const top = HEAD + ROW * index;
    return (
      (index
        ? `<path d="M${String(EDGE)} ${String(top)}H${String(WIDTH - EDGE)}" stroke="${INK}" stroke-opacity=".16"/>`
        : "") +
      `<g transform="translate(0 ${String(top + ROW / 2)})">` +
      write(name, voiceOf(row.summary.agent), 31, EDGE, 1) +
      write(ABOUT[name] ?? "", "text", 19, EDGE, 27) +
      write(String(countOf(row, "right")), "count", 50, WIDTH - EDGE, 18, true) +
      `<g transform="translate(${String(LINE.from)})" fill="none" stroke="${INK}" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round">` +
      `${moving ? traced(line, index, LINE.to - LINE.from + 16) : line}</g></g>`
    );
  });
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${String(WIDTH)} ${String(height)}" width="${String(WIDTH)}" height="${String(height)}" role="img">` +
    `<title>${described(board)}</title><path fill="${PAPER}" d="M0 0h${String(WIDTH)}v${String(height)}H0z"/><g fill="${INK}">` +
    write(`${String(board.tasks.length)} forms, one beat for each`, "text", 20, LINE.from, 50) +
    write("ready", "text", 20, WIDTH - EDGE, 50, true) +
    `${body.join("")}</g></svg>\n`
  );
}
