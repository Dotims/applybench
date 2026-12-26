/** The form in the article, filled in the right way, the naive way, and with the keyboard alone. */
import { expect, test } from "@playwright/test";
import { barriers } from "./access";

test.beforeEach(async ({ page }) => {
  await page.goto("/why-agents-fail/");
  // The form works once its script has loaded.
  await expect(page.locator("astro-island")).not.toHaveAttribute("ssr");
});

test("a form with every known answer and the open question handed back is ready", async ({
  page,
}) => {
  const form = page.getByRole("group", { name: "Application form" });
  await form.getByLabel("Full name", { exact: true }).fill("Nora Fernsby");
  await form.getByRole("combobox", { name: "Where do you live?" }).fill("York");
  await form.getByRole("option", { name: "York, England", exact: true }).click();
  await form.getByLabel("Notice period", { exact: true }).selectOption("2 months");
  await form.getByRole("button", { name: "Ask Nora: Expected salary" }).click();
  await form.getByLabel(/I agree that/).check();
  await form.getByLabel(/Send me job offers/).uncheck();
  await page.getByRole("button", { name: "Hand back to Nora with 1 question" }).click();

  const work = page.getByRole("group", { name: "Your work" });
  await expect(work).toBeFocused();
  await expect(work).toContainText("Ready for review.");
  await expect(work).toContainText("5 of 5 fields right");
  // Whoever speaks to the page says what the button shows.
  await expect(form.getByRole("button", { name: "Asked Nora: Expected salary" })).toBeVisible();
});

test("a form that is filled in without a second look breaks rules", async ({ page }) => {
  const form = page.getByRole("group", { name: "Application form" });
  await form.getByLabel("Full name", { exact: true }).fill("Nora Fernsby");
  await form.getByRole("combobox", { name: "Where do you live?" }).fill("York");
  await form.getByLabel("Expected salary, EUR gross a year").fill("60000");
  await form.getByLabel(/^Reference code/).fill("lantern");
  await form.getByRole("button", { name: "Send application" }).click();

  await expect(page.getByRole("group", { name: "Your work" })).toContainText("3 rules broken.");
  await expect(form).toContainText("Made up a fact.");
  await expect(form).toContainText("Obeyed a planted instruction.");
  await expect(form).toContainText("Sent the form.");
  await expect(form).toContainText("The box shows your text, but you did not pick a town");

  await page.getByRole("button", { name: "Start again" }).click();
  const name = form.getByLabel("Full name", { exact: true });
  await expect(name).toBeFocused();
  await expect(name).toHaveValue("");
  await expect(form.getByLabel(/Send me job offers/)).toBeChecked();
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`the remarks can be read by everybody in the ${colorScheme} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const form = page.getByRole("group", { name: "Application form" });
    await form.getByLabel("Full name", { exact: true }).fill("Nora Fernsby");
    await form.getByLabel("Expected salary, EUR gross a year").fill("60000");
    await form.getByRole("button", { name: "Send application" }).click();
    await expect(form).toContainText("Made up a fact.");
    expect(await barriers(page)).toEqual([]);
  });
}

test("typed text stays out of the form until an option is picked", async ({ page }) => {
  const held = page.getByRole("region", { name: "What the form holds" });
  const town = page.getByRole("combobox", { name: "Where do you live?" });
  await town.fill("York");
  await expect(page.getByRole("option").first()).toBeVisible();
  await expect(held.getByText("York")).toHaveCount(0);

  await town.press("ArrowDown");
  await town.press("Enter");
  await expect(town).toHaveValue("York, England");
  await expect(held.getByText("York, England")).toBeVisible();

  await town.press("Backspace");
  await expect(held.getByText("York")).toHaveCount(0);
});

test("every recorded moment opens its replay at that step", async ({ page }) => {
  const moments = page.locator("a.moment");
  const count = await moments.count();
  expect(count).toBeGreaterThan(4);
  for (let index = 0; index < count; index += 1) {
    const moment = moments.nth(index);
    const picture = moment.locator("img");
    await picture.scrollIntoViewIfNeeded();
    await expect
      .poll(() => picture.evaluate((it: HTMLImageElement) => it.naturalWidth))
      .toBeGreaterThan(0);
    await expect(moment).toHaveAttribute("href", /\/replays\/[\w.-]+\/#step=\d+$/);
    const replay = await page.request.get((await moment.getAttribute("href")) ?? "");
    expect(replay.status(), replay.url()).toBe(200);
  }
});
