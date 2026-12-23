/** What the form server recorded in a step, as labels and answers. */
import type { Step } from "../lib/data";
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

export function Changes({ changes }: { changes: Step["changes"] }) {
  if (!changes.length) return null;
  return (
    <ul className={styles.changes}>
      {changes.map((change, index) => (
        <li key={`${change.kind} ${change.id} ${String(index)}`}>
          <span>{change.label || (EVENTS[change.kind] ?? change.kind)}</span>
          {(change.text || change.label) && (
            <span className={change.text ? "typed" : undefined}>{change.text || "emptied"}</span>
          )}
          {change.by_form && <span className={styles.origin}>by the form itself</span>}
        </li>
      ))}
    </ul>
  );
}
