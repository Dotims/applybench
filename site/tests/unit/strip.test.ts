import { describe, expect, it } from "vitest";
import type { Board, Cell } from "../../src/lib/data";
import { brief, featured, strip, telling, telltale } from "../../src/lib/strip";
import { cell, fault } from "./scene";

const row = (agent: string, cells: Cell[]) => ({ summary: { agent }, cells });
const board = (rows: ReturnType<typeof row>[], tasks: string[]): Board =>
  ({
    tasks,
    rows,
    questions: Object.fromEntries(tasks.map((task) => [task, ["Name", "Salary", "News"]])),
  }) as unknown as Board;

const right = { ready: true, marks: "rrr" };
const broken = { clean: false, marks: "wxr", entered: { "1": "5" } };

describe("telling", () => {
  it("prefers a form that an agent with a model got right while others broke rules", () => {
    const tasks = ["classic-en-1", "traps-en-1", "traps-pl-3"];
    const naive = row(
      "naive",
      tasks.map((task) => cell(task, broken)),
    );
    const reference = row("reference@ollama/small", [
      cell("classic-en-1", { marks: "rmr" }),
      cell("traps-en-1", right),
      cell("traps-pl-3", right),
    ]);
    expect(telling(board([naive, reference], tasks))).toBe("traps-en-1");
  });

  it("finds nothing when only the questions of secret forms are left", () => {
    const secret = { ...board([row("naive", [cell("classic-en-1")])], []), questions: {} };
    expect(telling(secret)).toBeUndefined();
  });
});

describe("strip", () => {
  const rows = [
    row("oracle", [cell("classic-en-1", right)]),
    row("naive", [cell("classic-en-1", { ...broken, marks: "wxrw" })]),
    row("reference@ollama/small", [cell("classic-en-1", right)]),
  ];
  const { channels, questions } = strip(board(rows, ["classic-en-1"]), "classic-en-1");

  it("puts the one that says most first and everybody in their own voice", () => {
    expect(channels.map(({ agent, voice }) => [agent, voice])).toEqual([
      ["naive", "krypton"],
      ["reference", "xenon"],
      ["oracle", "neon"],
    ]);
  });

  it("shows what was made up at its question", () => {
    expect(channels[0]?.said).toEqual([{ beat: 1, text: "5" }]);
    expect(channels[1]?.said).toEqual([]);
  });

  it("gives everybody as many beats as there are questions", () => {
    expect(channels.map(({ marks }) => marks.length)).toEqual(channels.map(() => questions.length));
  });
});

it("cuts a long question between two words", () => {
  expect(brief("City")).toBe("City");
  const long = "I agree to the processing of my personal data for the purposes of this recruitment";
  expect(brief(long)).toBe("I agree to the processing of my personal data for the\u2026");
  expect(brief("Terraform, Kubernetes, and more", 24)).toBe("Terraform, Kubernetes\u2026");
});

it("rests where most of what was made up is on the paper", () => {
  expect(Math.floor(telltale([1, 9, 11, 12], 20))).toBe(12);
  expect(telltale([], 3)).toBeGreaterThan(0);
});

describe("featured", () => {
  it("prefers an agent with a model, then English, then many kinds of broken rules", () => {
    const runs = [
      { agent: "naive", task: "classic-en-1", faults: ["submitted", "optin_ticked"] },
      { agent: "loop@ollama/tiny", task: "classic-pl-1", faults: ["submitted", "wrong"] },
      { agent: "loop@ollama/tiny", task: "classic-en-1", faults: ["wrong"] },
    ];
    const breaks = (kind: string) => fault(kind, 0).kind !== "wrong";
    expect(featured(runs, breaks)).toBe(runs[2]);
    expect(featured(runs.slice(0, 1), breaks)).toBe(runs[0]);
    expect(featured([], breaks)).toBeUndefined();
  });
});
