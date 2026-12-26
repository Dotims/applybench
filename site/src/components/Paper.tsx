/** The form as the server recorded it, up to one step, with a beat where an answer is final. */
import { useEffect, useRef } from "react";
import type { FormField } from "../lib/data";
import type { Voice } from "../lib/names";
import { type Held, LETTERS, type Mark, type Section, type Tally } from "../lib/replay";
import { Beat } from "./Beat";
import { Value } from "./Value";
import styles from "./Paper.module.css";

interface Props {
  parts: Section[];
  held: ReadonlyMap<string, Held>;
  now: number;
  moving: boolean;
  /** The language of the form, which is the one of its labels. */
  lang: string;
  /** The face of the agent. */
  voice: Voice;
  mark: (field: FormField) => Mark;
  tally: Tally;
  scored: number;
  /** Whether the form is ready for review, once the run is over. */
  ready: boolean | null;
}

const WORDS: Record<Mark, string> = {
  right: "right",
  wrong: "wrong",
  missing: "missing",
  broken: "breaks a rule",
  gap: "not handed back as it should be",
  later: "",
};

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

export function Paper(props: Props) {
  const { parts, held, now, moving, lang, voice, mark, tally, scored, ready } = props;
  const list = useRef<HTMLDivElement>(null);

  // Scrolls the form itself, down to the field before. The page stays where the reader left it.
  useEffect(() => {
    const paper = list.current;
    const row = paper?.querySelector<HTMLElement>("[data-now]");
    if (!paper || !row || paper.scrollHeight <= paper.clientHeight) return;
    const above = row.previousElementSibling ?? row.closest("section");
    const top = above instanceof HTMLElement ? above.offsetTop : row.offsetTop;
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
              {fields.map((field, index) => {
                const answer = held.get(field.id);
                const state = mark(field);
                const off = state !== "right" && state !== "later";
                const written = answer?.step === now;
                return (
                  <div
                    key={field.id}
                    className={`${styles.field ?? ""} ${written ? "sheet" : ""}`}
                    data-mark={state}
                    data-now={written || undefined}
                  >
                    <dt lang={lang}>{field.label}</dt>
                    <dd>
                      {answer?.text ? (
                        <b data-voice={voice} key={answer.text}>
                          <Value text={answer.text} />
                        </b>
                      ) : (
                        <span className={styles.empty}>empty</span>
                      )}
                      {answer?.text && answer.byForm && (
                        <span className={styles.origin}>filled in by the form</span>
                      )}
                      {off && (
                        <span className={styles.origin}>
                          Right: <Value text={wanted(field)} />
                        </span>
                      )}
                      {state !== "later" && (
                        <span className={styles.mark}>
                          <Beat record={LETTERS[state]} seed={5 + index} />
                          <span className="visually-hidden">{WORDS[state]}</span>
                        </span>
                      )}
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
