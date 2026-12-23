# 0024. Pictures show the window and are taken on request

Date: 2026-12-23. Status: accepted.

## Context

A trace says what an agent did in words. Whoever looks at a run later wants to see the form as well: which field was meant, what it held before and what it holds now.

A picture must not change the run. Chromium can also capture the part of a page that is outside of the window. Measured on three of the forms, that fired two `resize` events in the page for each picture, while a picture of the window fired none.

## Decision

`applybench run --film` and `applybench mcp --film` take pictures of what the window shows, as WebP.

- An action through the tools of the harness gets a picture from before and one from after, and the place of the element it was aimed at. The element is scrolled into view first, which the action would do a moment later anyway.
- Agents with tools of their own, programs among them, get a picture whenever the form reports a change or receives a file, with the place of that field when the window shows it.
- A picture that was being taken while the form changed again is thrown away, because it may show either state. The harness's own agents without a model fill in a field in a few milliseconds, so they wait 700 ms before every action while they are filmed.
- The names of the pictures and the places are attributes in the trace. A picture is stored under the hash of its content, so a view that did not change is stored once.
- A run goes on without a picture when one takes longer than three seconds.

One picture of a form is about 17 KB and took 120 to 200 ms on a busy laptop. That adds to the time of a run, so the plan and the report say when pictures were taken.

## Rejected options

- The screenshot function of Playwright. It hides the caret and stops animations before it takes the picture, which a page can notice.
- A video. It is several times larger, and a reader wants to jump from step to step.
- Pictures of the whole page, for the reason above.
- Replaying the recorded changes on a copy of the form. It would show what the form should have looked like and not what was there.

## Consequences

- A tab that a program opened for itself is not filmed, because the connection of the harness does not see it ([ADR 0023](0023-programs-work-in-a-closed-room.md)). The trace still has every change of the form. Typing in one field counts as one change as long as less than a second lies between two keys. An answer that was replaced later stays in the record.
- Pictures of a hidden suite show hidden forms, so they stay where the traces of such a run stay.
