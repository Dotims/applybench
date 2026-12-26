/** The README shows the runs in `results/`. After new runs `make results` draws the picture again. */
import { readFile } from "node:fs/promises";
import { describe, expect, it } from "vitest";
import { described, ranking } from "../../readme/ranking";
import { loadSite } from "../../src/lib/data";

const [board] = (await loadSite()).boards;
if (!board) throw new Error("there are no results, run `make site-data`");

describe("the ranking in the README", () => {
  it.each([
    ["ranking.svg", true],
    ["ranking-still.svg", false],
  ])("%s is drawn from the results", async (file, moving) => {
    await expect(ranking(board, moving)).toMatchFileSnapshot(`../../../docs/images/${file}`);
  });

  it("says the same in words", async () => {
    const readme = await readFile("../README.md", "utf8");
    expect(/ranking\.svg"[^>]* alt="([^"]*)"/.exec(readme)?.[1]).toBe(described(board));
  });
});
