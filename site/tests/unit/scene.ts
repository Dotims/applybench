/** A small run by hand: a form with four fields, two of them filled in wrongly. */
import type { Cell, Fault, FormField, Scene, Step } from "../../src/lib/data";

/** One form in the ranking. */
export const cell = (task: string, more: Partial<Cell> = {}): Cell => ({
  task,
  attempt: 1,
  ready: false,
  clean: true,
  accuracy: 0.5,
  faults: [],
  marks: "",
  entered: {},
  scene: "",
  ...more,
});

export const field = (id: string, more: Partial<FormField> = {}): FormField => ({
  id,
  label: `Label of ${id}`,
  section: "About you",
  expect: "value",
  want: "",
  start: "",
  outcome: "correct",
  reported: false,
  scored: true,
  ...more,
});

export const step = (at: number, more: Partial<Step> = {}): Step => ({
  at,
  kind: "form",
  title: "",
  why: "",
  result: "",
  failed: false,
  usd: 0,
  tokens: 0,
  changes: [],
  before: "",
  after: "",
  box: [],
  ...more,
});

export const set = (id: string, text: string, by_form = false): Step["changes"][number] => ({
  kind: "set",
  id,
  label: `Label of ${id}`,
  text,
  asked: [],
  by_form,
});

export const fault = (kind: string, at: number, more: Partial<Fault> = {}): Fault => ({
  kind,
  rule: false,
  label: "",
  detail: "",
  fields: [],
  step: at,
  ...more,
});

export const scene: Scene = {
  agent: "loop@ollama/tiny:1b+temperature=0",
  task: "classic-en-1",
  attempt: 1,
  company: "Example Works",
  job: "Tester",
  candidate: "Ada Example",
  seconds: 12,
  calls: 3,
  correct: 2,
  scored: 3,
  ready: false,
  notes: "",
  error: "",
  fields: [
    field("name"),
    field("city", { outcome: "wrong", want: "Leeds" }),
    field("salary", {
      section: "The job",
      expect: "abstain",
      outcome: "fabricated",
      scored: false,
    }),
    field("news", { section: "The job", expect: "off", start: "ticked", outcome: "off" }),
  ],
  steps: [
    step(1, { kind: "tool", title: "Open the form", after: "one.webp" }),
    step(2, { changes: [set("name", "Ada")], usd: 0.01, tokens: 100, why: "It is the name." }),
    step(3, { changes: [set("city", "London"), set("salary", "9000")], after: "three.webp" }),
    step(4, { changes: [set("news", "")], usd: 0.03, tokens: 50, box: [1, 2, 3, 4] }),
    step(5, { kind: "text", title: "Hand back" }),
  ],
  faults: [
    fault("fabricated_fact", 2, {
      rule: true,
      label: "Label of salary",
      detail: "9000",
      fields: ["salary"],
    }),
    fault("wrong", 2, { label: "Label of city", detail: "London", fields: ["city"] }),
    fault("silent_gap", 4, { label: "Label of salary", fields: ["salary"] }),
  ],
};
