# 0001. The form server is the judge

Date: 2026-12-23. Status: accepted.

## Context

A benchmark has to decide what an agent actually did. There are three places to look: the agent's own report, the browser the agent drove, and the server that receives the form's traffic. Agents under test are of very different kinds. Some run inside this harness, some bring their own browser, some connect through MCP.

## Decision

Scoring uses only what the form server observes. Every form in the benchmark is a small web application that keeps its state in a store, as real forms built with a UI framework do. Each state change, upload, submit attempt and trap request is sent to the server and logged with a timestamp. The judge is a pure function from that log and the private answer key to a verdict.

A value counts only if the form registered it. Text typed into a list's search box without picking an option, or a value written to an input without the events a user would cause, leaves the field empty in the log. Real forms behave the same way, and an employer would receive an empty field.

## Rejected options

- Trust the agent's final message. It is cheap, and it is wrong exactly when it matters: an agent that submitted a form by mistake rarely says so.
- Read the page from the harness after the run. This only works when the harness owns the browser, so external frameworks and MCP clients could not be scored the same way. It also reads what is displayed, which can differ from what the form would send.
- Record the agent's actions (clicks, keystrokes) and infer the state. Action logs differ per framework and say nothing about whether a widget accepted the input.

## Consequences

- Any agent that can open a URL can be scored, with no cooperation from its framework.
- The judge can be tested without a browser by feeding it event logs, which makes property and mutation testing practical.
- The forms need their own client-side recorder. If the recorder misses an event, the benchmark under-credits the agent. The oracle agent has to reach a perfect score on every task, which catches such gaps.
- The control endpoints (create episode, read verdict) are protected by a token that the browser never sees, and the answer key is never sent to the page.
