/** Numbers and addresses as the pages show them. */
import type { Source } from "./data";

const base = import.meta.env.BASE_URL.replace(/\/$/, "");

/** An address inside the site, wherever it is hosted. */
export const to = (path: string): string => `${base}${path}`;

export const replayPath = (scene: string, step?: number): string =>
  to(`/replays/${scene}/${step === undefined ? "" : `#step=${String(step + 1)}`}`);

/** The strip of a run has the same name on every page, so that one page can hand it to the next. */
export const stripName = (scene: string): string => `strip-${scene.replace(/[^\w-]/g, "-")}`;

/** A value in the pieces between which a narrow column may break it: after an @, a slash or an underline. */
export const pieces = (value: string): string[] => value.match(/[^@/_]*[@/_]+|[^@/_]+/g) ?? [];

export const REPOSITORY = "https://github.com/Dotims/applybench";

export const inRepository = (path: string): string => `${REPOSITORY}/blob/main/${path}`;

export const percent = (share: number, digits = 0): string => `${(share * 100).toFixed(digits)}%`;

export function duration(seconds: number): string {
  if (seconds < 10) return `${seconds.toFixed(1)} s`;
  if (seconds < 60) return `${seconds.toFixed(0)} s`;
  const whole = Math.round(seconds);
  const rest = whole % 60;
  return `${String(Math.floor(whole / 60))} min${rest ? ` ${String(rest)} s` : ""}`;
}

/** A time from a busy machine, as exact as it deserves. */
export function roughly(seconds: number): string {
  if (seconds < 1) return "under 1 s";
  if (seconds < 55) return `about ${String(Math.round(seconds))} s`;
  return `about ${String(Math.round(seconds / 60))} min`;
}

export const whole = (count: number): string => count.toLocaleString("en-GB");

/** Small sums keep two digits that say something. */
export function amount(sum: number): string {
  if (sum === 0) return "0";
  if (sum >= 0.1) return sum.toFixed(2);
  return sum.toPrecision(2).replace(/0+$/, "");
}

export const dollars = (usd: number): string => (usd ? `$${amount(usd)}` : "$0.00");

export const day = (date: Date): string =>
  date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

/** "Intel(R) Core(TM) i7-8850H CPU @ 2.60GHz" without the ornaments. */
export const machine = ({ environment: it }: Source): string =>
  `${it.cpu.replace(/\((R|TM)\)/g, "").replace(/ CPU.*$/, "")}, ${String(it.cpus)} threads, ${it.memory_gb.toFixed(0)} GB`;

export const plural = (count: number, one: string, many = `${one}s`): string =>
  `${whole(count)} ${count === 1 ? one : many}`;
