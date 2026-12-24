/** A run as the replayer shows it: everything here is worked out from the steps of a scene. */
import type { Fault, FormField, Scene, Step } from "./data";

/** What a field holds after some of the steps. */
export interface Held {
  text: string;
  /** The step that wrote it, or -1 for what the form started with. */
  step: number;
  byForm: boolean;
}

export type Mark = "right" | "wrong" | "broken" | "gap" | "later";

const WRITES = new Set(["set", "upload"]);

/** The answers after step `now`. A field that was never touched is not in the map. */
export function answersAt(scene: Scene, now: number): Map<string, Held> {
  const held = new Map<string, Held>();
  for (const field of scene.fields) {
    if (field.start) held.set(field.id, { text: field.start, step: -1, byForm: true });
  }
  scene.steps.slice(0, now + 1).forEach((step, index) => {
    for (const change of step.changes) {
      if (!WRITES.has(change.kind) || !change.id) continue;
      held.set(change.id, { text: change.text, step: index, byForm: change.by_form });
    }
  });
  return held;
}

export interface Shot {
  file: string;
  /** The step this picture belongs to, which is an earlier one when the step has none. */
  step: number;
}

/** The window as it was after step `now`. */
export function shotAt(steps: readonly Step[], now: number): Shot | null {
  for (let index = now; index >= 0; index -= 1) {
    const file = steps[index]?.after;
    if (file) return { file, step: index };
  }
  const next = steps.findIndex((step) => step.before || step.after);
  const first = steps[next];
  return first ? { file: first.before || first.after, step: next } : null;
}

const TURNS = new Set(["opened", "external_opened", "submitted"]);

/** Whether another page came up in this step, so a place on the old one means nothing any more. */
export const turnsPage = (step: Step): boolean => step.changes.some(({ kind }) => TURNS.has(kind));

export interface Spent {
  usd: number;
  tokens: number;
}

/** Money and tokens up to each step, the step included. A step brings the money as a total. */
export function spending(steps: readonly Step[]): Spent[] {
  let usd = 0;
  let tokens = 0;
  return steps.map((step) => {
    usd = Math.max(usd, step.usd);
    tokens += step.tokens;
    return { usd, tokens };
  });
}

export const faultsByStep = (faults: readonly Fault[]): Map<number, Fault[]> =>
  Map.groupBy(faults, (fault) => fault.step);

const SLIPS = new Set(["wrong", "missing", "repeated"]);

/** How a field stands after step `now`. `later` means that its last word has not been said. */
export function markAt(scene: Scene, field: FormField, now: number): Mark {
  const about = scene.faults.filter((fault) => fault.fields.includes(field.id));
  const known = about.filter((fault) => fault.step <= now);
  if (known.some((fault) => fault.rule)) return "broken";
  if (known.some((fault) => SLIPS.has(fault.kind))) return "wrong";
  if (known.length > 0) return "gap";
  const last = scene.steps.findLastIndex((step) =>
    step.changes.some((change) => change.id === field.id),
  );
  const over = now >= scene.steps.length - 1;
  return about.length === 0 && (over || (last >= 0 && last <= now)) ? "right" : "later";
}

export interface Tally {
  /** Fields whose right answer is in place, of those that are scored. */
  right: number;
  broken: number;
}

/** What the judge would have counted by step `now`. At the end this is the published result. */
export function tallyAt(scene: Scene, now: number): Tally {
  const settled = scene.fields.filter(
    (field) => field.scored && ["right", "gap"].includes(markAt(scene, field, now)),
  );
  return {
    right: settled.length,
    broken: scene.faults.filter((fault) => fault.rule && fault.step <= now).length,
  };
}

export interface Section {
  title: string;
  fields: FormField[];
}

/** Fields in the order of the form, under the headings of the form. */
export function sections(fields: readonly FormField[]): Section[] {
  const found: Section[] = [];
  for (const field of fields) {
    const last = found.at(-1);
    if (last?.title === field.section) last.fields.push(field);
    else found.push({ title: field.section, fields: [field] });
  }
  return found;
}

/** Where the replay opens: `#step=14` counts from one, as people do. */
export function stepFromHash(hash: string, steps: number): number {
  const asked = Number(new URLSearchParams(hash.replace(/^#/, "")).get("step"));
  return Number.isInteger(asked) && asked >= 1 ? Math.min(asked, steps) - 1 : 0;
}

/** The next step with a fault before or after `now`, or nothing. */
export function nearestFault(
  faults: ReadonlyMap<number, unknown>,
  now: number,
  direction: 1 | -1,
): number | null {
  const steps = [...faults.keys()].sort((one, other) => one - other);
  const ahead = steps.filter((step) => (direction > 0 ? step > now : step < now));
  return (direction > 0 ? ahead[0] : ahead.at(-1)) ?? null;
}

/** Milliseconds a step stays on screen while the replay runs. Reading takes time. */
export const pause = (step: Step, faults: number): number =>
  1000 + Math.min(step.why.length * 14, 2600) + (faults ? 1800 : 0);
