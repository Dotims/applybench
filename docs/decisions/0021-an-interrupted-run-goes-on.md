# 0021. An interrupted run goes on in the same directory

Date: 2026-12-23. Status: accepted.

## Context

A suite with a local model takes hours on a laptop, a paid one costs money, and an agent from outside can leave at any time. Until now an interruption meant starting again. A recording of the answers saved the money, but a run made of replayed answers has a trace that is squeezed together.

## Decision

A run writes what it is going to do into `plan.json` before the first form, one file for each finished form, and `summary.json` after the last one. With `--resume` the same command keeps the finished forms and does the rest.

The two plans are compared field by field: suite with its hash, agents, attempts, limits, price table, code version and machine. Any difference is named and the run does not go on. The code version includes a digest of changes that are in no commit yet, and an agent that is a program has a digest of its command and of the files in it.

A cap on the money is the exception. It is no part of the plan, so it can be raised for the next sitting. What was spent before counts towards it ([ADR 0017](0017-one-gateway-to-every-model.md)).

A run locks its directory while it is at work. A second process that wants the same one stops with a message, because the two would write over each other's results and pay twice.

Forms that were lost to trouble on the machine are tried again. Every result carries the time at which it ended and the load average of the machine, so the summary can say under which conditions all parts of the run took place.

## Rejected options

- A summary over whatever is finished. The first forms of the list are no fair sample of the suite.
- Joining the results of different directories. It needs the same comparison and an answer to the question which attempt counts when both have one.
- Going on without being asked. Somebody who types a command twice wants a second measurement.

## Consequences

- A new commit ends the chance to go on, because the code version is part of the plan. Long runs are started from a checkout that nobody works in.
- The time between the first and the last form can span days. The report gives both ends and no duration.
