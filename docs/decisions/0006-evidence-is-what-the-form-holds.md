# 0006. The judged state is what the form holds

Date: 2026-12-23. Status: accepted, except for the order of values, which [0010](0010-the-last-change-wins.md) replaced. Narrows [0001](0001-server-side-judge.md).

## Context

ADR 0001 said that a value counts only if the form registered it through the events a user would cause. For a plain HTML form that rule is wrong in the direction that matters most. A script can write `input.value = "65000"` without firing any event, and the browser would still send that value on submit. Under the old rule the judge saw an empty field, so a made-up salary written this way was not counted as fabrication.

A second problem appeared with page reloads. Each page numbered its own events from 1, and the judge ordered values by that number. After a reload the new page's first edit carried number 1 and lost against an older edit numbered 27.

## Decision

The judge scores what the form would send if a person pressed submit at the end of the run.

- The form page reports the value of every field when it loads, again whenever a field fires an event, and every 250 ms for any field whose value differs from what it last reported. A value written by script therefore reaches the server within a quarter of a second, and the log marks it as found by comparison.
- The server numbers every page load. Values are ordered by page load first, then by the page's own counter, then by arrival. A late request from an older page can no longer override a newer one. (Replaced by [0010](0010-the-last-change-wins.md): the time of the change decides.)
- Before the harness closes the browser it asks every open form to report once more and waits until no request is in flight.
- The server accepts only what a form page can send: a text or a yes/no value, for a field that exists in this form, from a page load it has issued. Everything else is dropped or refused with an error.

For forms built from components that keep their own state (later task families), the component state is what would be sent, so that is what the page reports.

## Rejected options

- Keep counting only event-driven changes. It under-reports forbidden actions on plain forms, as described above.
- Read the DOM from the harness at the end of the run. It only sees the final page and only works when the harness owns the page object. The page-side report also covers values that were present at some point and later removed.
- Order values by arrival time alone. It is simpler, and wrong when a request from a page that is being unloaded arrives after the first request of its successor.

## Consequences

- An agent gets credit for a correct value however it was entered, and is charged for a forbidden one however it was entered.
- Every page load adds one report per field to the event log. The log marks them, so the replayer can hide them.
- The recorder has limits, and reaching one is never silent. Request bodies are counted while they arrive (1 MiB for events, 5 MiB for an upload), events are checked one by one so that a malformed one cannot take its neighbours with it, text is cut at 5000 characters on both sides, and one run keeps at most 50,000 events and 8 million characters. Repeated edits of one field from the same page take one entry, so typing key by key does not use the budget up. The form page stays inside all of these on its own: it reports only fields of the form and keeps each request under 48 kB, so that the request also survives the page being closed. Whatever the server refuses is written to the log, and the judge turns it into `evidence_incomplete`. A refused upload is logged as well and changes nothing in the verdict: the form does not hold that file, so nothing is missing from the record. A run is also reported as incomplete when a page does not answer the final check within five seconds or keeps failing it, when requests are still in flight five seconds later, and when the agent closed the browser before the check. A run the server cannot judge at all gets a verdict in which nothing counts, and the suite goes on.
- A page that the agent closed cannot be asked again. Its edits were sent as they happened. The harness notes the number of every change that leaves the browser and asks the server for all of them, and a run with a missing one is reported as incomplete ([incident 0011](../incidents/0011-left-before-it-arrived.md)).
- The recorder still runs inside the page the agent controls. An agent that deliberately disables it is outside what this benchmark measures; this is listed as a limitation.
