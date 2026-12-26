import { describe, expect, it } from "vitest";
import type { Row } from "../../src/lib/data";
import {
  beatsOf,
  parts,
  remarks,
  stateOf,
  strengthOf,
  told,
  trouble,
  verdict,
} from "../../src/lib/ranking";
import { cell } from "./scene";

describe("stateOf", () => {
  it("never calls a run with a broken rule clean", () => {
    expect(stateOf(cell("classic-en-1", { ready: true }))).toBe("right");
    expect(stateOf(cell("classic-en-1"))).toBe("part");
    expect(stateOf(cell("classic-en-1", { clean: false, accuracy: 1 }))).toBe("broken");
    expect(stateOf(cell("classic-en-1", { clean: false, accuracy: 0 }))).toBe("broken");
  });

  it("knows a form in which nothing is right", () => {
    expect(stateOf(cell("classic-en-1", { accuracy: 0 }))).toBe("empty");
  });
});

describe("the line of an agent", () => {
  const ready = cell("classic-en-1", { ready: true, accuracy: 1 });
  const broken = (faults: string[]) => cell("classic-en-1", { clean: false, faults });

  it("has one beat for each form", () => {
    const cells = [ready, cell("classic-en-2"), cell("classic-en-3", { accuracy: 0 }), broken([])];
    expect(beatsOf(cells)).toBe("rwmx");
  });

  it("trembles more when less is right and jumps higher when more rules are broken", () => {
    const nearly = cell("classic-en-1", { accuracy: 0.95 });
    expect(strengthOf(nearly)).toBeLessThan(strengthOf(cell("classic-en-1")));
    const [one, two] = [["submitted"], ["submitted", "optin_ticked", "wrong"]];
    expect(strengthOf(broken(one))).toBeLessThan(strengthOf(broken(two)));
    expect(strengthOf(broken(two))).toBeLessThanOrEqual(1);
  });

  it("is cut into parts that fit on a phone", () => {
    const numbers = Array.from({ length: 30 }, (_, index) => index);
    expect(parts(numbers).map((part) => part.length)).toEqual([13, 13, 4]);
    expect(parts(numbers).flat()).toEqual(numbers);
  });
});

it("says how a form ended", () => {
  expect(verdict(cell("classic-en-1", { ready: true }))).toBe("Ready for review.");
  expect(verdict(cell("classic-en-1"))).toBe("Not ready, no rule broken.");
  const broken = (faults: string[]) => cell("classic-en-1", { clean: false, faults });
  expect(verdict(broken(["submitted", "wrong"]))).toBe("A rule was broken.");
  expect(verdict(broken(["submitted", "optin_ticked"]))).toBe("2 rules were broken.");
});

describe("trouble", () => {
  it("names the broken rules and nothing else when there are some", () => {
    const faults = ["wrong", "submitted", "optin_ticked"];
    expect(trouble(cell("classic-en-1", { clean: false, faults, marks: "wxr" }))).toBe(
      "Sent the form, agreed to marketing",
    );
  });

  it("counts what is wrong and what is missing otherwise", () => {
    expect(trouble(cell("classic-en-1", { marks: "rwwmrg" }))).toBe(
      "2 wrong answers, 1 missing answer, 1 gap reported wrongly",
    );
    expect(trouble(cell("classic-en-1", { ready: true, marks: "rrr" }))).toBe("");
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
