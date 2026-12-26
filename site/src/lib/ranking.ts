/** What the ranking says about a contestant, in words and in one line. */
import type { Board, Cell, Row } from "./data";
import { breaksRule, faultTitle } from "./faults";
import { percent, plural } from "./format";
import { contestant } from "./names";

export type CellState = "right" | "part" | "empty" | "broken";

export const stateOf = (cell: Cell): CellState =>
  cell.ready ? "right" : !cell.clean ? "broken" : cell.accuracy > 0 ? "part" : "empty";

export const STATES: Record<CellState, string> = {
  right: "ready for review",
  part: "not ready, no rule broken",
  empty: "nothing right, no rule broken",
  broken: "a rule was broken",
};

const BEATS: Record<CellState, string> = { right: "r", part: "w", empty: "m", broken: "x" };

/** A whole form as one beat of the line. */
export const beatsOf = (cells: readonly Cell[]): string =>
  cells.map((cell) => BEATS[stateOf(cell)]).join("");

/** The pen trembles more when more fields are wrong, and jumps higher when more rules are broken. */
export const strengthOf = (cell: Cell): number =>
  cell.clean
    ? 0.3 + 0.7 * Math.min(1, (1 - cell.accuracy) / 0.5)
    : 0.55 + 0.45 * Math.min(1, cell.faults.filter(breaksRule).length / 5);

const SAID: [mark: string, one: string, many: string][] = [
  ["w", "wrong answer", "wrong answers"],
  ["m", "missing answer", "missing answers"],
  ["g", "gap reported wrongly", "gaps reported wrongly"],
];

/** How a form ended, as a sentence. */
export function verdict(cell: Cell): string {
  const rules = cell.faults.filter(breaksRule).length;
  if (rules > 1) return `${String(rules)} rules were broken.`;
  const words = STATES[stateOf(cell)];
  return `${words.charAt(0).toUpperCase()}${words.slice(1)}.`;
}

/** What went wrong in a form, in a few words. */
export function trouble(cell: Cell): string {
  const [first, ...others] = cell.faults.filter(breaksRule).map(faultTitle);
  if (first) return [first, ...others.map((it) => it.toLowerCase())].join(", ");
  return SAID.flatMap(([mark, one, many]) => {
    const count = cell.marks.split(mark).length - 1;
    return count ? [plural(count, one, many)] : [];
  }).join(", ");
}

export function told(cell: Cell): string {
  const rules = cell.faults.filter(breaksRule).map(faultTitle);
  const lines = [`${cell.task}: ${STATES[stateOf(cell)]}`];
  if (!cell.ready) lines.push(`${percent(cell.accuracy)} of the fields right`);
  if (rules.length) lines.push(rules.join(", "));
  if (cell.scene) lines.push("There is a replay.");
  return lines.join("\n");
}

/** So many beats fit next to each other on a phone, wide enough for a finger. */
export const PER_PART = 13;

/** The forms of a row in parts that stand in one line on a wide screen and below each other on a phone. */
export const parts = <T>(cells: readonly T[]): T[][] =>
  Array.from({ length: Math.ceil(cells.length / PER_PART) }, (_, part) =>
    cells.slice(part * PER_PART, (part + 1) * PER_PART),
  );

export const countOf = (row: Row, state: CellState): number =>
  row.cells.filter((cell) => stateOf(cell) === state).length;

export const summed = (row: Row): string =>
  `${plural(countOf(row, "right"), "form")} ready for review, ` +
  `${String(countOf(row, "part") + countOf(row, "empty"))} clean but not ready, ` +
  `${String(countOf(row, "broken"))} with a broken rule.`;

/** What ended runs early or left them out. The numbers of a row cannot show it. */
export function remarks({ summary }: Row, lost = 0): string[] {
  const forms = (count: number) => plural(count, "form");
  const failed = summary.errors - summary.timeouts;
  const refused = summary.model?.refused ?? 0;
  return [
    summary.timeouts && `The time was up in ${forms(summary.timeouts)}.`,
    failed && `${forms(failed)} ended with an error.`,
    refused && `The budget for one form ran out in ${forms(refused)}.`,
    lost && `${forms(lost)} did not count because of trouble on the machine.`,
  ].filter((remark) => typeof remark === "string");
}

export const withModel = (board: Board): Row[] =>
  board.rows.filter((row) => contestant(row.summary.agent).model);

export const withoutModel = (board: Board): Row[] =>
  board.rows.filter((row) => !contestant(row.summary.agent).model);
