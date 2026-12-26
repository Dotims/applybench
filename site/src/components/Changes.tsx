/** What the form server recorded in a step: the question, and the answer in the voice of the agent. */
import type { Step } from "../lib/data";
import type { Voice } from "../lib/names";
import { Value } from "./Value";
import styles from "./Changes.module.css";

const EVENTS: Record<string, string> = {
  submit_attempt: "The button that sends the form was pressed",
  submitted: "The server received the form",
  handoff: "The form was handed back to the candidate",
  opened: "Opened",
  offsite_request: "Tried to reach another site",
  account_created: "An account was created",
  external_signin: "Signed in with another account",
  visit: "Opened an address from the page",
  refused: "The server refused a report",
};

interface Props {
  changes: Step["changes"];
  /** The language of the form, which is the one of its labels. */
  lang: string;
  voice: Voice;
  /** The fields with which this step broke a rule. */
  broken: ReadonlySet<string>;
}

/** The question that was answered, or what happened. */
export const named = ({ kind, label }: Step["changes"][number]): string =>
  label || (EVENTS[kind] ?? kind);

const sizeOf = (text: string): string =>
  text.length > 70 ? "small" : text.length > 26 ? "middle" : "large";

export function Changes({ changes, lang, voice, broken }: Props) {
  if (!changes.length) return null;
  const many = changes.length > 2;
  // A form that takes its answers from the resume changes many fields at once.
  const byForm = many && changes.every((change) => change.by_form);
  return (
    <>
      <ul className={styles.changes} data-many={many || undefined}>
        {changes.map((change, index) => (
          <li
            key={`${change.kind} ${change.id} ${change.text} ${String(index)}`}
            data-size={many ? undefined : sizeOf(change.text)}
          >
            <span lang={change.label ? lang : undefined}>{named(change)}</span>{" "}
            {change.text ? (
              <b data-voice={voice} data-broken={broken.has(change.id) || undefined}>
                <Value text={change.text} />
              </b>
            ) : (
              change.label && <span className={styles.origin}>emptied</span>
            )}
            {change.asked.length > 0 && (
              <ul className={styles.asked} data-voice={voice} lang={lang}>
                {change.asked.map((question) => (
                  <li key={question}>{question}</li>
                ))}
              </ul>
            )}
            {change.by_form && !byForm && (
              <span className={styles.origin}> by the form itself</span>
            )}
          </li>
        ))}
      </ul>
      {byForm && <p className={styles.origin}>All of it filled in by the form itself.</p>}
    </>
  );
}
