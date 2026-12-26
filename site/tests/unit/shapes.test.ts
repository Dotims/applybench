import { describe, expect, it } from "vitest";
import { FAULTS } from "../../src/lib/faults";
import { SIGN, signOf } from "../../src/lib/shapes";

const kinds = Object.keys(FAULTS);
const drawing = (kind: string) =>
  signOf(kind)
    .map(({ d }) => d)
    .join("");

describe("the movement of an error", () => {
  it("is another one for every kind", () => {
    expect(new Set(kinds.map(drawing)).size).toBe(kinds.length);
  });

  it.each(kinds)("is red for %s only when that breaks a rule", (kind) => {
    const pieces = signOf(kind);
    expect(pieces.length).toBeGreaterThan(0);
    expect(pieces.every(({ broken }) => broken === FAULTS[kind]?.rule)).toBe(true);
  });

  it.each(kinds)("stays on its paper for %s", (kind) => {
    const { d } = { d: drawing(kind) };
    expect(d).not.toMatch(/NaN|undefined/);
    // Upright and level strokes have one number, every other command has pairs.
    for (const [, command = "", numbers = ""] of d.matchAll(/([A-Z])([^A-Z]*)/g)) {
      const all = (numbers.match(/-?[\d.]+/g) ?? []).map(Number);
      all.forEach((value, index) => {
        const across = command === "H" || (command !== "V" && index % 2 === 0);
        if (across) expect(value).toBeGreaterThanOrEqual(0);
        expect(Math.abs(value)).toBeLessThanOrEqual(across ? SIGN.beat : SIGN.swing + 5);
      });
    }
  });

  it("is a flat line for something that nobody has named", () => {
    expect(signOf("unheard_of")).toEqual(signOf("missing"));
  });
});
