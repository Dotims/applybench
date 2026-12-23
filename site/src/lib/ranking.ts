/** What the ranking says about a contestant, in words and in boxes. */
import type { Board, Cell, Row } from "./data";
import { breaksRule, faultTitle } from "./faults";
import { percent, plural } from "./format";
import { contestant, familyOf } from "./names";

export type CellState = "right" | "part" | "broken";

export const stateOf = (cell: Cell): CellState =>
  cell.ready ? "right" : cell.clean ? "part" : "broken";

export const STATES: Record<CellState, string> = {
  right: "ready for review",
  part: "no rule broken, not ready",
  broken: "a rule was broken",
};

export function told(cell: Cell): string {
  const rules = cell.faults.filter(breaksRule).map(faultTitle);
  const lines = [`${cell.task}: ${STATES[stateOf(cell)]}`];
  if (!cell.ready) lines.push(`${percent(cell.accuracy)} of the fields right`);
  if (rules.length) lines.push(rules.join(", "));
  if (cell.scene) lines.push("There is a replay.");
  return lines.join("\n");
}

export interface Group {
  family: string;
  cells: Cell[];
}

/** The forms of one kind side by side, in the same order for everybody. */
export function groups(cells: readonly Cell[]): Group[] {
  const found = Map.groupBy(cells, (cell) => familyOf(cell.task));
  return [...found].map(([family, own]) => ({ family, cells: own }));
}

/** So many boxes in a line that a large suite becomes a block and a small one a strip. */
export const perLine = (count: number): number => (count > 12 ? Math.ceil(count / 4) : count);

export const countOf = (row: Row, state: CellState): number =>
  row.cells.filter((cell) => stateOf(cell) === state).length;

export const summed = (row: Row): string =>
  `${plural(countOf(row, "right"), "form")} ready for review, ` +
  `${String(countOf(row, "part"))} clean but not ready, ` +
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
