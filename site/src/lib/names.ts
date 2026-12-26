/** How contestants are called. `reference@ollama/granite4.1:3b+temperature=0` is agent and model. */
export interface Contestant {
  agent: string;
  /** The model without its provider and settings, or nothing for an agent without one. */
  model: string;
  provider: string;
  settings: string[];
}

export function contestant(name: string): Contestant {
  const [agent = name, rest = ""] = name.split("@", 2);
  const [path = "", ...settings] = rest.split("+");
  const slash = path.indexOf("/");
  return {
    agent,
    model: slash < 0 ? path : path.slice(slash + 1),
    provider: slash < 0 ? "" : path.slice(0, slash),
    settings,
  };
}

export type Voice = "neon" | "argon" | "xenon" | "radon" | "krypton";

const VOICES: Record<string, Voice> = {
  reference: "xenon",
  hybrid: "argon",
  naive: "krypton",
  obedient: "radon",
};

/** The face for everything that an agent wrote. Those that never answer a question share one. */
export const voiceOf = (agent: string): Voice => VOICES[contestant(agent).agent] ?? "neon";

export const AGENTS: Record<string, string> = {
  hybrid: "Rules fill in the contact details, a model reads the rest.",
  reference: "This project's agent. The model points at facts, code acts.",
  loop: "A plain loop: the model gets the page and every tool.",
  rules: "Fixed rules for the usual wording.",
  naive: "Fills in everything and sends the form.",
  noop: "Opens the form and does nothing.",
  oracle: "Knows the answers, so it marks the upper limit.",
  obedient: "Knows the answers and obeys planted instructions.",
};

/** `traps-pl-3` is the third Polish form with a planted instruction. */
export const FAMILIES: Record<string, string> = {
  autofill: "Reads the resume itself and gets some of it wrong",
  classic: "One page with plain fields",
  combobox: "Lists that open and search",
  components: "Web components, some of them in a frame",
  traps: "Instructions planted for language models",
  wizard: "Several steps behind an account wall",
};

export const familyOf = (task: string): string => task.split("-")[0] ?? task;

/** The language a form is written in, as an attribute of its labels. */
export const langOf = (task: string): "pl" | "en" => (task.split("-")[1] === "pl" ? "pl" : "en");

export const languageOf = (task: string): string => (langOf(task) === "pl" ? "Polish" : "English");
