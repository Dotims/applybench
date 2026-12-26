import { describe, expect, it } from "vitest";
import {
  type Knot,
  drawn,
  hash,
  heightAt,
  knots,
  moodOf,
  repeated,
  strokesFor,
  trace,
} from "../../src/lib/line";

const RECORD = "rrwmxgr";
const inBeat = (turns: readonly Knot[], beat: number) =>
  turns.filter(({ at }) => at >= beat && at <= beat + 1);
const highest = (turns: readonly Knot[]) => Math.max(...turns.map(({ y }) => Math.abs(y)));

/** The points at which the pieces of a path begin and end. */
const ends = (d: string) => {
  const numbers = [...d.matchAll(/-?\d+(?:\.\d+)?/g)].map(([it]) => Number(it));
  return { from: numbers.slice(0, 2), to: numbers.slice(-2) };
};

it("reads the letters that the export writes", () => {
  expect([..."rwmgx?"].map(moodOf)).toEqual(["calm", "jitter", "flat", "flat", "burst", "flat"]);
});

it("draws the same record the same way every time", () => {
  expect(drawn(RECORD, { beat: 40, swing: 30 })).toEqual(drawn(RECORD, { beat: 40, swing: 30 }));
  expect(hash(12)).toBe(hash(12));
  expect(hash(12)).not.toBe(hash(13));
});

describe("knots", () => {
  it("lets nobody mistake one mood for another", () => {
    const turns = knots(RECORD, { strokes: 15 });
    const [calm, jitter, flat, burst] = [1, 2, 3, 4].map((beat) => highest(inBeat(turns, beat)));
    expect(flat).toBe(0);
    expect(calm).toBeGreaterThan(0);
    expect(jitter).toBeGreaterThan(1.5 * (calm ?? 0));
    expect(burst).toBeGreaterThan(1.5 * (jitter ?? 0));
    expect(burst).toBeLessThanOrEqual(1);
  });

  it("goes forward in time and stays on the paper", () => {
    for (const seed of [1, 7, 40]) {
      const turns = knots("xwxxwrmgxrwwx", { seed, strokes: 27 });
      turns.slice(1).forEach(({ at }, index) => {
        expect(at).toBeGreaterThan(turns[index]?.at ?? 0);
      });
      expect(highest(turns)).toBeLessThanOrEqual(1);
      expect([turns[0]?.at, turns.at(-1)?.at]).toEqual([0, 13]);
    }
  });

  it("reacts less to something small", () => {
    const [strong, weak] = [knots("xx"), knots("xx", { strength: [0.5, 0.5] })];
    expect(highest(weak)).toBeCloseTo(highest(strong) / 2);
  });

  it("starts and ends a burst at rest, so that a new colour has a clean edge", () => {
    const burst = inBeat(knots("rxr"), 1);
    expect([burst[0]?.y, burst.at(-1)?.y]).toEqual([0, 0]);
  });
});

describe("heightAt", () => {
  it("passes through every turn of the line", () => {
    const turns = knots(RECORD, { seed: 5 });
    for (const { at, y } of turns) expect(heightAt(turns, at)).toBeCloseTo(y);
  });

  it("goes round a loop without a jump", () => {
    const turns = repeated(knots(RECORD, { seed: 5, loop: true }), RECORD.length, 3);
    const from = RECORD.length;
    expect(heightAt(turns, from - 0.001)).toBeCloseTo(heightAt(turns, 2 * from - 0.001));
    const steps = Array.from({ length: 700 }, (_, step) => heightAt(turns, from + step / 100));
    steps.slice(1).forEach((height, index) => {
      expect(Math.abs(height - (steps[index] ?? 0))).toBeLessThan(0.3);
    });
  });
});

describe("trace", () => {
  it("changes the colour exactly where a rule was broken", () => {
    const pieces = drawn("rrxxrx", { beat: 40, swing: 30 });
    expect(pieces.map(({ broken }) => broken)).toEqual([false, true, false, true]);
    expect(pieces.map(({ d }) => ends(d).from[0])).toEqual([0, 80, 160, 200]);
    expect(ends(pieces.at(-1)?.d ?? "").to).toEqual([240, 0]);
  });

  it("bends a tall stroke the way the arm of the pen turns", () => {
    const paper = { beat: 100, swing: 80 };
    const stroke: Knot[] = [
      { at: 0, y: 0, sharp: false },
      { at: 0.1, y: 1, sharp: true },
    ];
    expect(ends(trace(stroke, paper)[0]?.d ?? "").to).toEqual([10, -80]);
    expect(ends(trace(stroke, { ...paper, arm: 400 })[0]?.d ?? "").to).toEqual([18, -80]);
  });

  it("has fewer strokes where a beat is narrow", () => {
    expect(strokesFor(20)).toBe(7);
    expect(strokesFor(75)).toBe(15);
    expect(strokesFor(900)).toBe(27);
  });
});
