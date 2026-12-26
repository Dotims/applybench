import { expect, test } from "@playwright/test";
import { replay, sceneOf, site } from "./data";

const scene = sceneOf(replay.id);

test("the arrow keys and the timeline move through a run", async ({ page }) => {
  await page.goto(`/replays/${replay.id}/`);
  const line = page.getByRole("slider", { name: "Step" });
  await expect(page).toHaveURL(/\/$/);
  await line.focus();
  await page.keyboard.press("ArrowRight");
  await expect(line).toHaveValue("2");
  await expect(page).toHaveURL(/#step=2$/);
  await page.getByRole("button", { name: "Next step" }).press("ArrowRight");
  await expect(line).toHaveValue("3");
  await line.press("End");
  await expect(line).toHaveValue(String(scene.steps.length));
  await expect(page.getByRole("button", { name: "Next step" })).toBeDisabled();
});

test("a link to a step shows its window and its error", async ({ page }) => {
  const kind = replay.faults[0] ?? "";
  const example = site.examples[kind]?.[0];
  if (!example) throw new Error(`no example of ${kind}`);
  await page.goto("/errors/");
  await page.locator(`#${kind} a[href*="#step="]`).first().click();
  await expect(page).toHaveURL(/#step=\d+$/);
  const step = Number(new URL(page.url()).hash.replace("#step=", ""));
  await expect(page.getByRole("slider", { name: "Step" })).toHaveValue(String(step));
  const title = await page.locator("h1").textContent();
  expect(title).toBeTruthy();
  const picture = page.getByRole("img", { name: /The browser window/ });
  await expect(picture).toBeVisible();
  expect(await picture.evaluate((it: HTMLImageElement) => it.naturalWidth)).toBeGreaterThan(0);
});

test("a run plays by itself and stops when the timeline is touched", async ({ page }) => {
  await page.goto(`/replays/${replay.id}/`);
  await page.getByRole("button", { name: "Play" }).click();
  await expect(page).toHaveURL(/#step=2$/, { timeout: 15_000 });
  await page.getByRole("slider", { name: "Step" }).press("ArrowRight");
  await expect(page.getByRole("button", { name: "Play" })).toBeVisible();
});

test("the list keeps to the chosen error, agent and form", async ({ page }) => {
  const kind = replay.faults[0] ?? "";
  const having = site.scenes.filter(({ faults }) => faults.includes(kind));
  await page.goto(`/replays/?error=${kind}`);
  const rows = page.locator("#runs > li:visible");
  await expect(rows).toHaveCount(having.length);
  await expect(page.getByLabel("Error", { exact: true })).toHaveValue(kind);

  await page.getByLabel("Agent", { exact: true }).selectOption(replay.agent);
  const own = having.filter(({ agent }) => agent === replay.agent);
  await expect(rows).toHaveCount(own.length);
  await expect(page.getByRole("status")).toHaveText(/^\d+ replays?$/);
  await expect(page).toHaveURL(new RegExp(`error=${kind}&agent=`));

  await page.reload();
  await expect(rows).toHaveCount(own.length);
});

test("no line vanishes while a reader scrolls", async ({ page }) => {
  await page.goto("/replays/");
  // The pens of the first screen have come to their end.
  await page.waitForFunction(() =>
    [...document.querySelectorAll<SVGElement>(".run .line")].every(
      (line) => !line.style.transform || line.getBoundingClientRect().bottom > innerHeight,
    ),
  );
  // The rows pass under a pointer that does not move.
  await page.mouse.move(200, 300);
  const watched = page.evaluate(async () => {
    const least = new Map<Element, number>();
    const again = new Set<Element>();
    while (scrollY < 1200) {
      await new Promise(requestAnimationFrame);
      for (const line of document.querySelectorAll(".run .line")) {
        const { top, left } = line.getBoundingClientRect();
        if (top > innerHeight) continue;
        const before = least.get(line) ?? left;
        if (left > before + 1) again.add(line);
        least.set(line, Math.min(left, before));
      }
    }
    return { seen: least.size, again: again.size };
  });
  // A busy machine is slow to turn the wheel into movement.
  let turning = true;
  void watched.finally(() => (turning = false));
  while (turning) {
    await page.mouse.wheel(0, 50);
    await page.waitForTimeout(40);
  }
  const { seen, again } = await watched;
  expect(seen).toBeGreaterThan(3);
  expect(again).toBe(0);
});

test("an empty list says how to get back", async ({ page }) => {
  const own = site.scenes.filter(({ agent }) => agent === replay.agent).map(({ task }) => task);
  const other = site.scenes.find(({ task }) => !own.includes(task));
  if (!other) throw new Error(`${replay.agent} has a replay of every form`);
  await page.goto(`/replays/?error=${replay.faults[0] ?? ""}&agent=${replay.agent}`);
  await page.getByLabel("Form", { exact: true }).selectOption(other.task);
  const none = page.getByText("No replay fits all three choices.");
  await expect(none).toBeVisible();
  await page.getByRole("button", { name: "Show all replays" }).click();
  await expect(none).toBeHidden();
  await expect(page.locator("#runs > li:visible")).toHaveCount(site.scenes.length);
});

test("a reader goes from error to error in both directions", async ({ page }) => {
  await page.goto(`/replays/${replay.id}/`);
  const line = page.getByRole("slider", { name: "Step" });
  const steps = [...new Set(scene.faults.map(({ step }) => String(step + 1)))].sort(
    (one, other) => Number(one) - Number(other),
  );
  const [first = "", second = ""] = steps.filter((step) => step !== "1");
  await page.getByRole("button", { name: "Next error" }).click();
  await expect(line).toHaveValue(first);
  await page.getByRole("button", { name: "Next error" }).click();
  await expect(line).toHaveValue(second);
  await page.getByRole("button", { name: "Previous error" }).click();
  await expect(line).toHaveValue(first);
});

test("the questions of a Polish form are marked as Polish", async ({ page }) => {
  const polish = site.scenes.find(({ task }) => task.includes("-pl-"));
  if (!polish) throw new Error("no replay of a Polish form");
  await page.goto(`/replays/${polish.id}/`);
  await expect(page.locator("dt[lang=pl]")).toHaveCount(sceneOf(polish.id).fields.length);
  await page.goto("/errors/");
  const examples = page.locator("a.quote", { hasText: "form in Polish" });
  await expect(examples.first()).toBeVisible();
  await expect(page.locator("a.quote [lang=pl]").first()).toBeVisible();
});
