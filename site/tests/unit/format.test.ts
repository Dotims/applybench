import { describe, expect, it } from "vitest";
import {
  amount,
  dollars,
  duration,
  percent,
  plural,
  replayPath,
  roughly,
} from "../../src/lib/format";
import { FAULTS, evidence } from "../../src/lib/faults";
import { contestant, familyOf, languageOf } from "../../src/lib/names";
import { featured, specimen } from "../../src/lib/specimen";
import { fault, scene } from "./scene";

describe("contestant", () => {
  it("splits a name into agent, provider, model and settings", () => {
    expect(contestant("reference@ollama/granite4.1:3b+temperature=0")).toEqual({
      agent: "reference",
      provider: "ollama",
      model: "granite4.1:3b",
      settings: ["temperature=0"],
    });
  });

  it("keeps the path of a model that has one of its own", () => {
    expect(contestant("loop@openrouter/maker/model-1").model).toBe("maker/model-1");
  });

  it("has no model for an agent without one", () => {
    expect(contestant("rules")).toEqual({ agent: "rules", provider: "", model: "", settings: [] });
  });
});

it("reads kind and language from the name of a form", () => {
  expect(familyOf("traps-pl-3")).toBe("traps");
  expect(languageOf("traps-pl-3")).toBe("Polish");
  expect(languageOf("classic-en-1")).toBe("English");
});

it.each([
  [0.34, "0.3 s"],
  [12.6, "13 s"],
  [60, "1 min"],
  [119.7, "2 min"],
  [754, "12 min 34 s"],
])("writes %f seconds as %s", (seconds, text) => {
  expect(duration(seconds)).toBe(text);
});

it.each([
  [0.34, "under 1 s"],
  [3.8, "about 4 s"],
  [58, "about 1 min"],
  [247, "about 4 min"],
])("is not exact about %f seconds on a busy machine", (seconds, text) => {
  expect(roughly(seconds)).toBe(text);
});

it("keeps two digits that say something in small sums", () => {
  expect(amount(0)).toBe("0");
  expect(amount(0.00123)).toBe("0.0012");
  expect(amount(1.234)).toBe("1.23");
  expect(dollars(0.5)).toBe("$0.50");
  expect(dollars(0)).toBe("$0.00");
});

it("writes numbers for people", () => {
  expect(percent(0.8264, 1)).toBe("82.6%");
  expect(plural(1, "form")).toBe("1 form");
  expect(plural(1200, "form")).toBe("1,200 forms");
});

it("counts steps from one in an address", () => {
  expect(replayPath("naive--classic-en-1", 13)).toBe("/replays/naive--classic-en-1/#step=14");
  expect(replayPath("naive--classic-en-1")).toBe("/replays/naive--classic-en-1/");
});

it("says what happened when a fault has no text of its own", () => {
  expect(evidence({ label: "City", detail: "London" }, "wrong")).toBe("London");
  expect(evidence({ label: "City", detail: "" }, "missing")).toBe("left empty");
  expect(evidence({ label: "", detail: "" }, "account_created")).toBe("created an account");
});

describe("the first thing a visitor sees", () => {
  it("shows right answers first and then what broke a rule", () => {
    expect(specimen(scene)).toEqual([
      { label: "Label of name", text: "Ada", fault: "", step: 0 },
      {
        label: "Label of salary",
        text: "9000",
        fault: FAULTS["fabricated_fact"]?.title,
        step: 2,
      },
    ]);
  });

  it("prefers an agent with a model, then English, then many kinds of broken rules", () => {
    const runs = [
      { agent: "naive", task: "classic-en-1", faults: ["submitted", "optin_ticked"] },
      { agent: "loop@ollama/tiny", task: "classic-pl-1", faults: ["submitted", "wrong"] },
      { agent: "loop@ollama/tiny", task: "classic-en-1", faults: ["wrong"] },
    ];
    const breaks = (kind: string) => fault(kind, 0).kind !== "wrong";
    expect(featured(runs, breaks)).toBe(runs[2]);
    expect(featured(runs.slice(0, 1), breaks)).toBe(runs[0]);
    expect(featured([], breaks)).toBeUndefined();
  });
});
