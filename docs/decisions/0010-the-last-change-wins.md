# 0010. The last change wins, whichever page it was made in

Date: 2026-12-23. Status: accepted. Replaces the ordering rule of [0006](0006-evidence-is-what-the-form-holds.md).

## Context

ADR 0006 ordered the values of a field by page load. That settled what happens after a reload, and it assumed that only one page of a form is open at a time. An agent can open the form twice. If it goes back to the first tab and ticks the marketing consent there, the change belongs to load 1. The second tab has already reported an unticked box under load 2, so the judge kept the unticked value and the run came out clean ([incident 0002](../incidents/0002-edit-in-the-first-tab.md)).

## Decision

Every event carries the time at which the page noticed the change, read from the browser's clock. For each field the judge keeps the value with the latest time. Page load, the page's own counter and the order of arrival only break ties.

The server converts that time to seconds since the start of the run and limits it to the span between the start and the arrival of the event. A page with a wrong clock therefore cannot place a change ahead of everything that follows it.

Since the order of requests no longer matters, the page sends every change at once, with up to four requests under way. An agent may close the page right after its last edit, and a page closed that way runs no handlers that could send the rest.

## Rejected options

- Order by arrival. A request from a page that is being closed can arrive after the first report of the page that follows it.
- Keep the order of page loads. This is the rule that hid the edit in the first tab.
- One counter shared by all tabs through `localStorage`. It needs no clock. Two browser contexts do not share storage, so a form opened in both would be counted from 1 twice.
- Server time minus the age of the event at the moment it was sent. It helps when two clocks disagree. Here the browser and the server run on one machine and share a clock.

## Consequences

- The harness has to start the browser and the form server on the same machine. A remote browser would need a clock check first.
- Two tabs hold two versions of the form, and a real submit would send one of them. The judge treats them as one draft that is saved after every change.
- A page does not wait for its reports before it is loaded again, so on a slow machine the new page can be drawn without the last change. The new page says in its first report what it shows, and that counts. The late report stays in the log and replaces nothing.
