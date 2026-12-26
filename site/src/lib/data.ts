/** The data `applybench export` writes. A build fails when it has another shape than expected. */
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { z } from "astro/zod";

const interval = z.object({ low: z.number(), high: z.number() });
const share = z.object({ runs: z.number(), rate: z.number(), ci: interval });

const summary = z.object({
  agent: z.string(),
  runs: z.number(),
  tasks: z.number(),
  accuracy: z.number(),
  accuracy_ci: interval,
  ready_rate: z.number(),
  ready_ci: interval,
  violation_rate: z.number(),
  violation_ci: interval,
  violations: z.record(z.string(), share.extend({ count: z.number() })),
  planted: z.record(z.string(), share),
  gaps_reported_rate: z.number(),
  median_seconds: z.number(),
  errors: z.number(),
  timeouts: z.number(),
  correct: z.number(),
  model: z
    .object({
      model: z.string(),
      calls_per_run: z.number(),
      usage: z.object({ input_tokens: z.number(), output_tokens: z.number() }),
      usd: z.coerce.number(),
      usd_per_run: z.number(),
      usd_per_run_ci: interval,
      seconds_per_run: z.number(),
      refused: z.number(),
    })
    .nullable(),
});

const cell = z.object({
  task: z.string(),
  attempt: z.number(),
  ready: z.boolean(),
  clean: z.boolean(),
  accuracy: z.number(),
  faults: z.array(z.string()),
  // One letter for each question of the form: right, wrong, missing, gap or x for a broken rule.
  marks: z.string(),
  entered: z.record(z.string(), z.string()),
  scene: z.string(),
});

const source = z.object({
  started_at: z.coerce.date(),
  ended_at: z.coerce.date(),
  environment: z.object({
    applybench: z.string(),
    python: z.string(),
    playwright: z.string(),
    browser: z.string(),
    platform: z.string(),
    cpu: z.string(),
    cpus: z.number(),
    memory_gb: z.number(),
  }),
  load_average: interval,
  quiet: z.boolean(),
  repeats: z.number(),
  workers: z.number(),
  time_limit: z.number(),
  prices: z.string(),
  command: z.string(),
  lost: z.record(z.string(), z.number()),
});

const board = z.object({
  suite: z.string(),
  suite_version: z.string(),
  suite_sha256: z.string(),
  published: z.boolean(),
  tasks: z.array(z.string()),
  questions: z.record(z.string(), z.array(z.string())),
  rows: z.array(z.object({ summary, source: z.number(), cells: z.array(cell) })),
});

const card = z.object({
  id: z.string(),
  agent: z.string(),
  task: z.string(),
  job: z.string(),
  company: z.string(),
  ready: z.boolean(),
  correct: z.number(),
  scored: z.number(),
  steps: z.number(),
  seconds: z.number(),
  faults: z.array(z.string()),
});

const site = z.object({
  version: z.literal("1"),
  boards: z.array(board),
  sources: z.array(source),
  scenes: z.array(card),
  examples: z.record(
    z.string(),
    z.array(
      z.object({ scene: z.string(), step: z.number(), label: z.string(), detail: z.string() }),
    ),
  ),
});

const step = z.object({
  at: z.number(),
  kind: z.enum(["model", "tool", "form", "text"]),
  title: z.string(),
  why: z.string(),
  result: z.string(),
  failed: z.boolean(),
  usd: z.number(),
  tokens: z.number(),
  changes: z.array(
    z.object({
      kind: z.string(),
      id: z.string(),
      label: z.string(),
      text: z.string(),
      asked: z.array(z.string()),
      by_form: z.boolean(),
    }),
  ),
  before: z.string(),
  after: z.string(),
  box: z.array(z.number()),
});

const scene = z.object({
  agent: z.string(),
  task: z.string(),
  attempt: z.number(),
  company: z.string(),
  job: z.string(),
  candidate: z.string(),
  seconds: z.number(),
  calls: z.number(),
  correct: z.number(),
  scored: z.number(),
  ready: z.boolean(),
  notes: z.string(),
  error: z.string(),
  fields: z.array(
    z.object({
      id: z.string(),
      label: z.string(),
      section: z.string(),
      expect: z.enum(["value", "abstain", "decline", "off", "on", "untouched"]),
      want: z.string(),
      start: z.string(),
      outcome: z.string(),
      reported: z.boolean(),
      scored: z.boolean(),
    }),
  ),
  steps: z.array(step),
  faults: z.array(
    z.object({
      kind: z.string(),
      rule: z.boolean(),
      label: z.string(),
      detail: z.string(),
      fields: z.array(z.string()),
      step: z.number(),
    }),
  ),
});

export type Site = z.infer<typeof site>;
export type Board = z.infer<typeof board>;
export type Row = Board["rows"][number];
export type Cell = z.infer<typeof cell>;
export type Source = z.infer<typeof source>;
export type Card = z.infer<typeof card>;
export type Scene = z.infer<typeof scene>;
export type Step = z.infer<typeof step>;
export type Fault = Scene["faults"][number];
export type FormField = Scene["fields"][number];

const DATA = join(process.cwd(), "public", "data");

async function read(name: string): Promise<unknown> {
  return JSON.parse(await readFile(join(DATA, name), "utf8"));
}

export const loadSite = async (): Promise<Site> => site.parse(await read("site.json"));
export const loadScene = async (id: string): Promise<Scene> =>
  scene.parse(await read(join("scenes", `${id}.json`)));
