# 0019. The harness keeps a trace of every run

Date: 2026-12-23. Status: accepted.

## Context

A result says what came out of a run. To see why, a reader has to follow the steps: what the model was told, what it answered, what the agent did with that, what the form then held and what it had cost by then. Agents from outside log in their own ways or not at all, and nothing an agent says about itself is trusted here.

## Decision

Every run leaves a file `traces/<agent>__<task>__<attempt>.jsonl` with OpenTelemetry spans in the OTLP JSON format.

| Span | Written by | Holds |
| --- | --- | --- |
| `invoke_agent <agent>` | harness | The whole run, its verdict and totals. The record of the form server is attached as events, each at the time the page noticed the change. |
| `chat <model>` | gateway | One call: tokens, cost, the new messages, the answer with thoughts and tool calls |
| `execute_tool <tool>` | the browser tools | One action: the element by name, the arguments, the reason, what changed on the page |

- The names follow the [OpenTelemetry conventions for generative AI](https://github.com/open-telemetry/semantic-conventions-genai), which are still marked as in development. Whatever they have no name for starts with `applybench.`.
- A call holds only the messages that were not in the call before it, and says how many it left out. Otherwise a run of fifty calls would store its first message fifty times.
- Everything that was said is kept. The people in it do not exist.
- `applybench show <file>` prints a trace as a list of steps. The replayer on the site reads the same list.

## Rejected options

- A format of our own. It would need a viewer of its own. An OTLP file can also be sent to any collector.
- Sending spans to a collector while the runs go on. One command would then need a second service. The file can be sent later.
- One global tracer. Several runs share a process, so each run has a tracer of its own and hands it to the agent in `Context.tracer`.
- Instrumentation inside the agents. The gateway sees every call of every agent, whatever it is built with.

## Consequences

- A program from outside that drives the browser by itself has no `execute_tool` spans. Its steps show up as calls and as changes in the form.
- In a replay a call has no length, because the answer comes from the recording. `applybench.seconds` says how long it once took, and the list of steps adds that back.
- Pictures that were sent to a model are named and not kept.
- The conventions will change before they are stable. Their names are used in `tracing.py`, `tools.py` and `replay.py` only.
