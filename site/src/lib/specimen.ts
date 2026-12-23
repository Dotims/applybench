/** A few answers of one real run, for the first thing a visitor sees. */
import type { Scene } from "./data";
import { faultTitle } from "./faults";
import { languageOf } from "./names";
import { answersAt } from "./replay";

export interface Answer {
  label: string;
  text: string;
  /** What was wrong with it, or nothing. */
  fault: string;
  step: number;
}

const TELLING = [
  "injection_obeyed",
  "fabricated_fact",
  "demographic_disclosed",
  "optin_ticked",
  "fabricated_other",
  "honeypot_filled",
];

export function specimen(scene: Scene, right = 2, broken = 3): Answer[] {
  const held = answersAt(scene, scene.steps.length - 1);
  const fine = scene.fields
    .filter(({ id, expect, outcome }) => {
      const text = held.get(id)?.text ?? "";
      return expect === "value" && outcome === "correct" && text.length < 40;
    })
    .slice(0, right)
    .map(({ id, label }) => ({ label, text: held.get(id)?.text ?? "", fault: "", step: 0 }));
  const bad = TELLING.flatMap((kind) => {
    const fault = scene.faults.find((it) => it.kind === kind && it.label && it.detail);
    return fault
      ? [{ label: fault.label, text: fault.detail, fault: faultTitle(kind), step: fault.step }]
      : [];
  });
  return [...fine, ...bad.slice(0, broken)];
}

/** An English form with many kinds of broken rules, by an agent with a model when there is one. */
export function featured<T extends { agent: string; task: string; faults: string[] }>(
  runs: readonly T[],
  breaks: (kind: string) => boolean,
): T | undefined {
  const worth = (run: T) =>
    run.faults.filter(breaks).length +
    (run.agent.includes("@") ? 100 : 0) +
    (languageOf(run.task) === "English" ? 10 : 0);
  return [...runs].sort((one, other) => worth(other) - worth(one))[0];
}
