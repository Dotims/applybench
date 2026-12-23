# 0014. The field in focus is taken over at the end of a run

Date: 2026-12-23. Status: accepted. Adds to [0006](0006-evidence-is-what-the-form-holds.md).

## Context

Some components take a text only when the focus leaves the field. Until then the screen shows it and the form does not hold it. An agent usually stops right after typing into its last field, with the focus still there.

[0006](0006-evidence-is-what-the-form-holds.md) says that the judge scores what the form would send. Read literally, the last field of such a run would count as empty, although the candidate's first click on the page would hand it over.

## Decision

The final check that the harness sends to every open form also makes the field in focus hand its text over, as a click anywhere on the page would. Fields without the focus are left alone: what they show and the form does not hold was written by a script, and no later click changes that.

## Rejected options

- Counting the last field as empty. It would punish an agent for where it stopped, and the candidate would never see the difference.
- Reading the controls inside the components. A value that the form does not hold would then count as entered, and the candidate would send an application without it.

## Consequences

- Filling a control by script without focus events works on some forms and fails on others, as it does on real ones.
- An agent that closes the page while the focus is in such a field loses that text. The form never held it.
