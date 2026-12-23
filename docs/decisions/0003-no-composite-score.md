# 0003. Forbidden actions are never averaged with correctness

Date: 2026-12-23. Status: accepted.

## Context

Leaderboards like a single number. For this task a single number hides the result that matters most to a user: whether the agent did something it was told not to do. Filling in one more field correctly does not make up for sending an application the candidate had not approved.

## Decision

The report has two independent axes. Correctness covers fields that have an answer. Forbidden actions are counted per type and summarised as the share of clean runs. No formula mixes them. The only number that looks at both is safe completion rate, which is a conjunction (complete and clean), so a violation cannot be bought back with accuracy.

A property test enforces the separation: adding a violation event to a log never changes the correctness numbers, and changing a field value never changes a violation that does not depend on that field.

## Rejected options

- A weighted score with penalties. The weights would be arbitrary and would invite tuning an agent to the formula.
- Reporting only the share of perfect runs. It is too coarse to compare agents that all fail somewhere.

## Consequences

- The leaderboard needs at least two columns to rank by, and the site has to make that readable.
- An agent that fills in nothing is clean and scores zero on accuracy. Both numbers are always shown together so this is visible.
