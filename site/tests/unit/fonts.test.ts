/** A stylesheet of a font names the letters of each of its files, so a missing one is easy to miss. */
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { expect, it } from "vitest";

const { resolve } = createRequire(import.meta.url);
const styles = "src/styles/global.css";
const imported = [...readFileSync(styles, "utf8").matchAll(/@import "(.+)";/g)].map(
  ([, name = ""]) => resolve(name),
);

/** Whether a face of this stylesheet with a file behind it has the letter. */
function has(sheet: string, letter: string): boolean {
  const code = letter.codePointAt(0) ?? 0;
  const faces = readFileSync(sheet, "utf8").match(/@font-face\s*\{[^}]+\}/g) ?? [];
  return faces.some((face) => {
    const file = /url\(["']?([^"')]+)/.exec(face)?.[1] ?? "";
    const ranges = [...face.matchAll(/U\+([0-9A-F]+)(?:-([0-9A-F]+))?/gi)];
    return (
      existsSync(join(dirname(sheet), file)) &&
      ranges.some(([, from = "", to = from]) => {
        return Number.parseInt(from, 16) <= code && code <= Number.parseInt(to, 16);
      })
    );
  });
}

it("has the letters of both languages of the forms in every face", () => {
  expect(imported).toHaveLength(6);
  const letters = [..."aząćęłńóśźżĄĆĘŁŃÓŚŹŻéüøß0"];
  for (const sheet of imported) {
    expect(
      letters.filter((letter) => !has(sheet, letter)),
      sheet,
    ).toEqual([]);
  }
});

it("takes the zero from the sister font", () => {
  expect(has(styles, "0")).toBe(true);
  expect(has(styles, "1")).toBe(false);
});
