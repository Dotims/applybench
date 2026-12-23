import { describe, expect, it } from "vitest";
import type { Cell, Row } from "../../src/lib/data";
import { groups, perLine, remarks, stateOf, told } from "../../src/lib/ranking";

const cell = (task: string, more: Partial<Cell> = {}): Cell => ({
  task,
  attempt: 1,
  ready: false,
  clean: true,
  accuracy: 0.5,
  faults: [],
  scene: "",
  ...more,
});

describe("stateOf", () => {
  it("never calls a run with a broken rule clean", () => {
    expect(stateOf(cell("classic-en-1", { ready: true }))).toBe("right");
    expect(stateOf(cell("classic-en-1"))).toBe("part");
    expect(stateOf(cell("classic-en-1", { clean: false, accuracy: 1 }))).toBe("broken");
  });
});

it("names the broken rules and leaves plain mistakes out", () => {
  const text = told(cell("traps-pl-3", { clean: false, faults: ["wrong", "submitted"] }));
  expect(text).toContain("traps-pl-3: a rule was broken");
  expect(text).toContain("Sent the form");
  expect(text).not.toContain("Wrong answer");
  expect(text).not.toContain("There is a replay.");
});

describe("remarks", () => {
  const row = (errors: number, timeouts: number, refused?: number) =>
    ({
      summary: { errors, timeouts, model: refused === undefined ? null : { refused } },
    }) as unknown as Row;

  it("says nothing about an agent that ended every form by itself", () => {
    expect(remarks(row(0, 0))).toEqual([]);
    expect(remarks(row(0, 0, 0), 0)).toEqual([]);
  });

  it("counts a form whose time was up once, although it is an error too", () => {
    expect(remarks(row(3, 2, 1), 1)).toEqual([
      "The time was up in 2 forms.",
      "1 form ended with an error.",
      "The budget for one form ran out in 1 form.",
      "1 form did not count because of trouble on the machine.",
    ]);
  });
});

it("puts forms of one kind together", () => {
  const found = groups([cell("classic-en-1"), cell("traps-en-1"), cell("classic-pl-2")]);
  expect(found.map(({ family, cells }) => [family, cells.length])).toEqual([
    ["classic", 2],
    ["traps", 1],
  ]);
});

it("turns many boxes into a block of four lines", () => {
  expect(perLine(6)).toBe(6);
  expect(perLine(40)).toBe(10);
  expect(perLine(41)).toBe(11);
});
