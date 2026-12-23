import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { PAGES } from "./data";

const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

for (const path of PAGES) {
  test(`${path} fits the screen and says nothing on the console`, async ({ page }) => {
    const said: string[] = [];
    page.on("console", (message) => {
      if (["error", "warning"].includes(message.type())) said.push(message.text());
    });
    page.on("pageerror", (error) => said.push(String(error)));
    page.on("requestfailed", (request) => said.push(`${request.url()} failed`));
    await page.goto(path, { waitUntil: "networkidle" });
    const height = page.viewportSize()?.height ?? 0;
    // 320 px is the width of a small phone, and of a wide window at 400% zoom.
    for (const width of [page.viewportSize()?.width ?? 0, 320]) {
      await page.setViewportSize({ width, height });
      const wide = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(wide, `at ${String(width)} px`).toBe(0);
    }
    expect(said).toEqual([]);
  });

  for (const colorScheme of ["light", "dark"] as const) {
    test(`${path} is accessible in the ${colorScheme} theme`, async ({ page }) => {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await page.goto(path, { waitUntil: "networkidle" });
      const { violations } = await new AxeBuilder({ page }).withTags(WCAG).analyze();
      const found = violations.flatMap(({ id, nodes }) =>
        nodes
          // The small boxes of the ranking have a second link in the table of words below it.
          .filter(({ html }) => id !== "target-size" || !html.includes('class="cell"'))
          .map(
            ({ target, failureSummary }) => `${id}: ${target.join(" ")}: ${failureSummary ?? ""}`,
          ),
      );
      expect(found).toEqual([]);
    });
  }
}

test("every link inside the site leads somewhere", async ({ request }) => {
  test.skip(test.info().project.name !== "wide", "the links are the same on every screen");
  const seen = new Map<string, string>();
  const links = (path: string) =>
    [...(seen.get(path) ?? "").matchAll(/<a\b[^>]*?\shref="([^"]+)"/g)]
      .map(([, href = ""]) => new URL(href, `http://site${path}`))
      .filter(({ origin }) => origin === "http://site");
  const broken: string[] = [];
  const queue = ["/"];
  for (const path of queue) {
    if (seen.has(path)) continue;
    const answer = await request.get(path);
    if (!answer.ok()) broken.push(path);
    seen.set(path, await answer.text());
    queue.push(...links(path).map(({ pathname }) => pathname));
  }
  for (const path of seen.keys()) {
    for (const { pathname, hash } of links(path)) {
      if (!hash || hash.startsWith("#step=")) continue;
      if (!seen.get(pathname)?.includes(`id="${hash.slice(1)}"`)) broken.push(pathname + hash);
    }
  }
  expect(broken).toEqual([]);
  expect(seen.size).toBeGreaterThan(4);
});
