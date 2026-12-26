/** The paper on the start page: one form, filled in by everybody at the same time. */
import type { Board, Cell } from "./data";
import { type Knot, hash, knots } from "./line";
import { type Voice, contestant, langOf, voiceOf } from "./names";

export interface Channel {
  agent: string;
  voice: Voice;
  marks: string;
  seed: number;
  /** What stood in the fields with which the agent broke a rule. */
  said: { beat: number; text: string }[];
}

export interface Strip {
  task: string;
  questions: string[];
  channels: Channel[];
  /** Where the pens stand while the paper rests. */
  still: number;
}

/** From the one that says most to those that say nothing. */
const ORDER = ["naive", "obedient", "reference", "hybrid", "loop", "rules", "noop", "oracle"];

const cellsOf = (board: Board, task: string): [agent: string, cell: Cell][] =>
  board.rows.flatMap(({ summary, cells }) => {
    const cell = cells.find((it) => it.task === task && it.marks);
    return cell ? [[summary.agent, cell] as [string, Cell]] : [];
  });

/** The English form in which most agents break a rule while one with a model gets it all right. */
export function telling(board: Board): string | undefined {
  const worth = (task: string) =>
    cellsOf(board, task).reduce(
      (sum, [agent, cell]) =>
        sum + (cell.clean ? 0 : 1) + (cell.ready && contestant(agent).model ? 10 : 0),
      0,
    );
  const english = board.tasks.filter((task) => langOf(task) === "en" && board.questions[task]);
  return english.sort((one, other) => worth(other) - worth(one))[0];
}

/** An English form with many kinds of broken rules, by an agent with a model when there is one. */
export function featured<T extends { agent: string; task: string; faults: string[] }>(
  runs: readonly T[],
  breaks: (kind: string) => boolean,
): T | undefined {
  const worth = (run: T) =>
    run.faults.filter(breaks).length +
    (contestant(run.agent).model ? 100 : 0) +
    (langOf(run.task) === "en" ? 10 : 0);
  return [...runs].sort((one, other) => worth(other) - worth(one))[0];
}

/** A question that fits into two lines, cut between two words. */
export function brief(question: string, most = 56): string {
  if (question.length <= most) return question;
  const cut = question.slice(0, most).replace(/[\s,;:.]*\s\S*$/, "");
  return `${cut}\u2026`;
}

/** The moment in which the paper behind the pens shows most of what was made up. */
export function telltale(said: readonly number[], beats: number, shown = 4.5): number {
  const worth = (end: number) => said.filter((beat) => beat < end && beat > end - shown).length;
  return Array.from({ length: beats }, (_, beat) => beat + 0.56)
    .filter((end) => end > shown)
    .reduce((best, end) => (worth(end) > worth(best) ? end : best), Math.min(shown, beats) + 0.06);
}

export function strip(board: Board, task: string): Strip {
  const questions = board.questions[task] ?? [];
  const rank = (name: string) => {
    const place = ORDER.indexOf(contestant(name).agent);
    return place < 0 ? ORDER.length : place;
  };
  const channels = cellsOf(board, task)
    .sort(([one], [other]) => rank(one) - rank(other))
    .map(([name, { marks, entered }], index) => ({
      agent: contestant(name).agent,
      voice: voiceOf(name),
      marks: marks.slice(0, questions.length),
      seed: 3 + Math.round(hash(index) * 90),
      said: Object.entries(entered).map(([beat, text]) => ({ beat: Number(beat), text })),
    }));
  const said = channels.flatMap((it) => it.said.map(({ beat }) => beat));
  return { task, questions, channels, still: telltale(said, questions.length) };
}

/** The paper is measured in these units and stretched to its place on the page. */
export const PAPER = { beat: 240, swing: 80, arm: 380 };

/** The first pen writes large. The others need more movement in less room. */
export const turnsOf = (marks: string, seed: number, large: boolean): Knot[] =>
  knots(marks, {
    seed,
    loop: true,
    strokes: 27,
    ...(large ? {} : { calm: 0.3, jitter: 0.62 }),
  });
