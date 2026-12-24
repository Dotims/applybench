import { readFileSync, readdirSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { Scene } from "../../src/lib/data";
import {
  answersAt,
  faultsByStep,
  markAt,
  nearestFault,
  pause,
  sections,
  shotAt,
  spending,
  stepFromHash,
  tallyAt,
} from "../../src/lib/replay";
import { field, scene, set, step } from "./scene";

const [name, city, salary, news] = scene.fields;
if (!name || !city || !salary || !news) throw new Error("the example form has four fields");

describe("answersAt", () => {
  it("starts with what the form had put in by itself", () => {
    expect([...answersAt(scene, 0)]).toEqual([
      ["news", { text: "ticked", step: -1, byForm: true }],
    ]);
  });

  it("keeps the last word on every field", () => {
    const steps = [...scene.steps, step(6, { changes: [set("city", "Leeds")] })];
    expect(answersAt({ ...scene, steps }, 4).get("city")?.text).toBe("London");
    expect(answersAt({ ...scene, steps }, 5).get("city")).toEqual({
      text: "Leeds",
      step: 5,
      byForm: false,
    });
  });

  it("tells an emptied field from an untouched one", () => {
    expect(answersAt(scene, 3).get("news")?.text).toBe("");
    expect(answersAt(scene, 3).has("name")).toBe(true);
    expect(answersAt(scene, 0).has("name")).toBe(false);
  });

  it("ignores events that write nothing", () => {
    const steps = [step(1, { changes: [{ ...set("name", "Ada"), kind: "opened" }] })];
    expect(answersAt({ ...scene, steps }, 0).has("name")).toBe(false);
  });
});

describe("shotAt", () => {
  it("shows the last picture taken before a step without one", () => {
    expect(shotAt(scene.steps, 1)).toEqual({ file: "one.webp", step: 0 });
    expect(shotAt(scene.steps, 4)).toEqual({ file: "three.webp", step: 2 });
  });

  it("falls back to the first picture there is", () => {
    const steps = [step(1), step(2, { before: "b.webp", after: "a.webp" })];
    expect(shotAt(steps, 0)).toEqual({ file: "b.webp", step: 1 });
  });

  it("knows when nothing was filmed", () => {
    expect(shotAt([step(1), step(2)], 1)).toBeNull();
  });
});

describe("markAt", () => {
  it("says nothing before the last word on a field", () => {
    expect(markAt(scene, name, 0)).toBe("later");
    expect(markAt(scene, city, 1)).toBe("later");
  });

  it("marks a field at the step that decided it", () => {
    expect(markAt(scene, name, 1)).toBe("right");
    expect(markAt(scene, city, 2)).toBe("wrong");
    expect(markAt(scene, news, 3)).toBe("right");
  });

  it("puts a broken rule before everything else", () => {
    expect(markAt(scene, salary, 2)).toBe("broken");
    expect(markAt(scene, salary, 4)).toBe("broken");
  });

  it("calls a gap that was not handed back a gap", () => {
    const only = { ...scene, faults: scene.faults.filter(({ kind }) => kind === "silent_gap") };
    expect(markAt(only, salary, 3)).toBe("later");
    expect(markAt(only, salary, 4)).toBe("gap");
  });

  it("clears an untouched field only when the run is over", () => {
    const quiet = field("phone");
    expect(markAt(scene, quiet, 3)).toBe("later");
    expect(markAt(scene, quiet, 4)).toBe("right");
  });
});

describe("tallyAt", () => {
  it("counts what is settled, and a broken rule once it is broken", () => {
    const counts = scene.steps.map((_, now) => tallyAt(scene, now));
    expect(counts.map(({ right }) => right)).toEqual([0, 1, 1, 2, 2]);
    expect(counts.map(({ broken }) => broken)).toEqual([0, 0, 1, 1, 1]);
  });

  const folder = "public/data/scenes";
  it.each(readdirSync(folder))("ends with the published result of %s", (file) => {
    const run = JSON.parse(readFileSync(`${folder}/${file}`, "utf8")) as Scene;
    expect(tallyAt(run, run.steps.length - 1)).toEqual({
      right: run.correct,
      broken: run.faults.filter(({ rule }) => rule).length,
    });
    expect(run.fields.filter(({ scored }) => scored)).toHaveLength(run.scored);
  });
});

it("shows money and tokens up to a step, the step included", () => {
  expect(spending(scene.steps).map(({ tokens }) => tokens)).toEqual([0, 100, 100, 150, 150]);
  expect(spending(scene.steps).map(({ usd }) => usd)).toEqual([0, 0.01, 0.01, 0.03, 0.03]);
});

it("keeps the headings in the order of the form, also when one comes back", () => {
  const fields = [field("a"), field("b", { section: "Work" }), field("c")];
  expect(sections(fields).map(({ title }) => title)).toEqual(["About you", "Work", "About you"]);
});

it.each([
  ["#step=3", 2],
  ["#step=99", 4],
  ["#step=0", 0],
  ["#step=-2", 0],
  ["#step=two", 0],
  ["#step=2.5", 0],
  ["", 0],
])("opens %s at step index %i", (hash, index) => {
  expect(stepFromHash(hash, scene.steps.length)).toBe(index);
});

it("finds the next and the previous fault", () => {
  const faults = faultsByStep(scene.faults);
  expect(nearestFault(faults, 0, 1)).toBe(2);
  expect(nearestFault(faults, 2, 1)).toBe(4);
  expect(nearestFault(faults, 4, 1)).toBeNull();
  expect(nearestFault(faults, 4, -1)).toBe(2);
  expect(nearestFault(faults, 2, -1)).toBeNull();
});

it("gives a reader more time for a long reason and for a fault, within limits", () => {
  const short = pause(step(1), 0);
  expect(pause(step(1, { why: "x".repeat(50) }), 0)).toBeGreaterThan(short);
  expect(pause(step(1), 1)).toBeGreaterThan(short);
  expect(pause(step(1, { why: "x".repeat(9000) }), 3)).toBeLessThan(6000);
});
