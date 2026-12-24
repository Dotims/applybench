import { expect, test } from "@playwright/test";
import { site } from "./data";

const [board] = site.boards;
if (!board) throw new Error("no ranking to test");

test("the theme can be switched and stays", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  const paper = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const light = await paper();
  await page.getByRole("button", { name: "Switch between light and dark" }).click();
  await expect.poll(paper).not.toBe(light);
  const dark = await paper();
  await page.goto("/method/");
  await expect.poll(paper).toBe(dark);
});

test("nothing moves for people who asked for less motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const running = await page.evaluate(() => document.getAnimations().length);
  expect(running).toBe(0);
});

test("the keyboard reaches the content without the menu", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#content$/);
});

test("the ranking has a row for every contestant and a box for every form", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".ranking .row")).toHaveCount(board.rows.length);
  for (const { cells } of board.rows.slice(0, 2)) {
    expect(cells.length).toBeGreaterThanOrEqual(board.tasks.length);
  }
  await expect(page.locator(".ranking .row").first().locator(".comb .cell")).toHaveCount(
    board.rows[0]?.cells.length ?? 0,
  );
});

test("an unknown address leads back to the ranking", async ({ page }) => {
  const answer = await page.goto("/nothing-here/");
  expect(answer?.status()).toBe(404);
  await page.getByRole("main").getByRole("link", { name: "ranking" }).click();
  await expect(page.locator(".ranking .row")).toHaveCount(board.rows.length);
});

test("a box with a replay opens it", async ({ page }) => {
  await page.goto("/");
  await page.locator(".comb a.cell").first().click();
  await expect(page).toHaveURL(/\/replays\/[^/]+\/$/);
  await expect(page.getByRole("slider", { name: "Step" })).toBeVisible();
});

test("every broken rule can be read without scrolling sideways", async ({ page }) => {
  await page.goto("/");
  const table = page.getByRole("region", { name: "Broken rules by agent" });
  const width = page.viewportSize()?.width ?? 0;
  const found = board.rows.flatMap(({ summary }) =>
    Object.values(summary.violations).filter(({ count }) => count > 0),
  );
  const cells = table.locator("td:not([data-none])");
  await expect(cells).toHaveCount(found.length);
  for (const cell of await cells.all()) {
    const box = await cell.boundingBox();
    expect((box?.x ?? width) + (box?.width ?? 0)).toBeLessThanOrEqual(width);
  }
});
