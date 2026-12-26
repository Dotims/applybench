import { expect, test } from "@playwright/test";
import { barriers } from "./access";
import { PAGES, replay } from "./data";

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
      expect(await barriers(page)).toEqual([]);
    });
  }
}

for (const path of ["/", "/why-agents-fail/", `/replays/${replay.id}/`]) {
  test(`the strip at the bottom of ${path} never covers what has the focus`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto(path, { waitUntil: "networkidle" });
    const covered: string[] = [];
    let stops = 0;
    for (; stops < 200; stops += 1) {
      await page.keyboard.press("Tab");
      const now = await page.evaluate(() => {
        const it = document.activeElement;
        if (!it || it === document.body) return null;
        const strip = document.querySelector(".low:not([hidden])");
        const { top, bottom } = it.getBoundingClientRect();
        const over = strip?.getBoundingClientRect();
        const hidden = over && !strip?.contains(it) && top >= over.top && bottom <= over.bottom;
        return hidden ? it.outerHTML.slice(0, 120) : "";
      });
      if (now === null) break;
      if (now) covered.push(now);
    }
    expect(covered).toEqual([]);
    expect(stops).toBeGreaterThan(10);
  });
}

test("the bar of the browser has the colour of the chosen theme", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/");
  const bar = page.locator('meta[name="theme-color"]');
  await page.getByRole("button", { name: "Switch between light and dark" }).click();
  await expect(bar.first()).toHaveAttribute("content", "rgb(14, 14, 14)");
  await page.goto("/errors/");
  await expect(bar.first()).toHaveAttribute("content", "rgb(14, 14, 14)");
});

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
