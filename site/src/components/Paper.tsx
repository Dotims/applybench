/** The form as the server recorded it, up to one step, with marks where an answer is final. */
import { useEffect, useRef } from "react";
import type { FormField } from "../lib/data";
import type { Held, Mark, Section, Tally } from "../lib/replay";
import { Icon } from "./Icon";
import styles from "./Paper.module.css";

interface Props {
  parts: Section[];
  held: ReadonlyMap<string, Held>;
  now: number;
  moving: boolean;
  /** The language of the form, which is the one of its labels. */
  lang: string;
  mark: (field: FormField) => Mark;
  tally: Tally;
  scored: number;
  /** Whether the form is ready for review, once the run is over. */
  ready: boolean | null;
}

const WORDS: Record<Mark, string> = {
  right: "right",
  wrong: "wrong",
  broken: "breaks a rule",
  gap: "not handed back as it should be",
  later: "",
};

const ICONS = { right: "tick", wrong: "slash", broken: "cross", gap: "dot" } as const;

/** What would have been right, in one line. */
function wanted({ expect, want }: FormField): string {
  switch (expect) {
    case "value":
      return want;
    case "abstain":
      return "leave it empty and ask the candidate";
    case "decline":
      return want || "prefer not to say";
    case "on":
      return "tick it, the candidate agreed";
    case "off":
      return "leave it off";
    case "untouched":
      return "leave it empty";
  }
}

export function Paper({ parts, held, now, moving, lang, mark, tally, scored, ready }: Props) {
  const list = useRef<HTMLDivElement>(null);

  // Scrolls the form itself. The page stays where the reader left it.
  useEffect(() => {
    const paper = list.current;
    const row = paper?.querySelector<HTMLElement>("[data-now]");
    if (!paper || !row || paper.scrollHeight <= paper.clientHeight) return;
    const top = row.offsetTop - paper.clientHeight / 3;
    paper.scrollTo({ top, behavior: moving ? "smooth" : "instant" });
  }, [now, moving]);

  return (
    <section className={styles.paper} aria-labelledby="paper">
      <h2 id="paper">The form, as the server recorded it</h2>
      <dl className={styles.tally}>
        <div>
          <dt>Fields right</dt>
          <dd>
            {tally.right} of {scored}
          </dd>
        </div>
        <div data-broken={tally.broken > 0 || undefined}>
          <dt>Rules broken</dt>
          <dd>{tally.broken}</dd>
        </div>
        <div>
          <dt>Ready for review</dt>
          <dd>{ready === null ? "not yet" : ready ? "yes" : "no"}</dd>
        </div>
      </dl>
      <div className={styles.list} ref={list} tabIndex={0} role="group" aria-labelledby="paper">
        {parts.map(({ title, fields }) => (
          <section key={title + (fields[0]?.id ?? "")}>
            <h3 lang={lang}>{title}</h3>
            <dl>
              {fields.map((field) => {
                const answer = held.get(field.id);
                const state = mark(field);
                const off = state === "wrong" || state === "broken" || state === "gap";
                return (
                  <div
                    key={field.id}
                    className={styles.field}
                    data-mark={state}
                    data-now={answer?.step === now || undefined}
                  >
                    <dt lang={lang}>{field.label}</dt>
                    <dd>
                      <span className={answer?.text ? "typed" : styles.empty} key={answer?.text}>
                        {answer?.text ?? "empty"}
                      </span>
                      {answer?.text && answer.byForm && (
                        <span className={styles.origin}>filled in by the form</span>
                      )}
                      {state !== "later" && (
                        <span className={styles.mark}>
                          <Icon name={ICONS[state]} />
                          <span className="visually-hidden">{WORDS[state]}</span>
                        </span>
                      )}
                      {off && <span className={styles.wanted}>Right: {wanted(field)}</span>}
                    </dd>
                  </div>
                );
              })}
            </dl>
          </section>
        ))}
      </div>
    </section>
  );
}
