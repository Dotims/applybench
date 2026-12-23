# 0026. The harness does not depend on BrowserGym

Date: 2026-12-23. Status: accepted.

## Context

[BrowserGym](https://github.com/ServiceNow/BrowserGym) is the common interface of several web benchmarks, among them WebArena, WorkArena and MiniWoB. A task is a class with a `setup` that opens a page and a `validate` that returns a reward. An agent gets an observation and returns a line of action code. [AgentLab](https://github.com/ServiceNow/AgentLab) adds agents and studies on top. A benchmark that speaks this interface gets those agents with little work.

What the packages ask for, checked on 2026-12-23:

| Package | Latest release | What it asks for |
| --- | --- | --- |
| [`browsergym-core`](https://pypi.org/project/browsergym-core/) | 0.14.3, January 2026 | `playwright==1.44`, `lxml<6` |
| [`agentlab`](https://pypi.org/project/agentlab/) | 0.4.2, January 2026 | Python below 3.13, `openai<2`, `torch`, `ray` |
| applybench | | Playwright 1.66, Python 3.12 to 3.14 |

## Decision

applybench does not import BrowserGym and does not follow its interface. Agents come in through the two doors that exist already: MCP ([0022](0022-agents-from-outside-come-over-mcp.md)) and a program of their own ([0023](0023-programs-work-in-a-closed-room.md)). Both take an agent in any language with any set of dependencies.

## Why

- The exact pin would take the harness back from Playwright 1.66 to 1.44, and every other agent with it.
- Its environment starts a browser by itself, and its constructor has no way to join one that is running. The harness needs the browser to be its own: that is where the network is cut off, where the last changes are confirmed and where pictures are taken.
- `validate` returns one number. Here a run ends in a list of fields and a list of broken rules that are never added up ([0003](0003-no-composite-score.md)). They could travel in the extra `info`, and every tool on top would still show the number.

## Rejected options

- BrowserGym as an optional extra of this package. An extra shares its environment with the rest, so installing it would change the version of Playwright for all agents and with it the results.
- A copy of the interface without the package. It would carry the name of a standard and accept none of its agents, because those are written against the classes of the package.
- A bridge for its agents now. It would have to build their observation (a marked page and its accessibility tree) from the browser of the harness. That is worth doing when somebody has an agent to bring.

## Consequences

- An agent from AgentLab cannot take part without that bridge.
- People who work in AgentLab cannot run these forms from there.
- The decision is worth another look when a release of `browsergym-core` accepts a current Playwright. The other direction is then a small class in a package of its own: `setup` opens the form and `validate` asks the form server for the verdict.
