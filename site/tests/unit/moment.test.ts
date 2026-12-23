import { describe, expect, test } from "vitest";
import { cutout } from "../../src/lib/moment";

/** The style as numbers: `inline-size: 50.00%` is 50. */
const numbers = (style: string): number[] =>
  style.split("; ").map((part) => Number.parseFloat(part.split(": ")[1] ?? ""));

describe("a cutout of the recorded window", () => {
  test("puts the field in the middle of the height with its frame around it", () => {
    const cut = cutout([321, 400, 638, 72]);
    const [width, left, top] = numbers(cut.picture);
    expect(width).toBeCloseTo((100 * 1280) / 480, 1);
    expect(left).toBeCloseTo((-100 * 297) / 480, 1);
    expect(top).toBeCloseTo((-100 * 336) / 200, 1);
    const [aimLeft, aimTop, , aimHeight] = numbers(cut.aim);
    expect(aimLeft).toBeCloseTo((100 * 19) / 480, 1);
    expect((aimTop ?? 0) + (aimHeight ?? 0) / 2).toBeCloseTo(50, 1);
  });

  test("never shows anything outside of the window", () => {
    for (const box of [
      [2, 1, 300, 40],
      [321, 690, 638, 72],
      [1200, 710, 60, 20],
    ]) {
      const [, left, top] = numbers(cutout(box).picture);
      expect(left).toBeLessThanOrEqual(0);
      expect(top).toBeLessThanOrEqual(0);
      expect(left).toBeGreaterThanOrEqual((-100 * (1280 - 480)) / 480 - 0.01);
      expect(top).toBeGreaterThanOrEqual((-100 * (720 - 200)) / 200 - 0.01);
    }
  });

  test("shows the start of the page when no field is involved", () => {
    const cut = cutout([]);
    expect(numbers(cut.picture)[2]).toBeCloseTo(0);
    expect(cut.aim).toBe("");
  });
});
