import { defineConfig, devices } from "@playwright/test";

const address = "http://127.0.0.1:19301";

export default defineConfig({
  testDir: "tests/pages",
  fullyParallel: true,
  forbidOnly: Boolean(process.env["CI"]),
  workers: 3,
  reporter: [["list"]],
  use: { baseURL: address, trace: "retain-on-failure" },
  webServer: {
    // Without the flag Astro may put the server into the background and end at once.
    command: "pnpm preview --host 127.0.0.1 --ignore-lock",
    url: address,
    reuseExistingServer: false,
  },
  projects: [
    { name: "wide", use: { ...devices["Desktop Chrome"] } },
    {
      name: "phone",
      use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 }, hasTouch: true },
    },
  ],
});
