/** What the pages were built from, so that no test depends on one particular set of runs. */
import { readFileSync } from "node:fs";
import type { Scene, Site } from "../../src/lib/data";

const read = (name: string): unknown => JSON.parse(readFileSync(`public/data/${name}`, "utf8"));

export const site = read("site.json") as Site;
export const sceneOf = (id: string) => read(`scenes/${id}.json`) as Scene;

const worst = [...site.scenes].sort((one, other) => other.faults.length - one.faults.length)[0];
if (!worst) throw new Error("the site has no replay to test");

/** The replay with the most kinds of errors. */
export const replay = worst;

export const PAGES = [
  "/",
  "/replays/",
  "/errors/",
  "/method/",
  "/why-agents-fail/",
  "/404/",
  `/replays/${replay.id}/`,
];
