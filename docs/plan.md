# Build plan

Each stage ends with something that runs from one command and with `main` in a state that can be shown. A stage is merged only when the gates pass: format, lint, type check, tests, and a live check of the behaviour the stage adds.

| Stage | What gets built | Done when |
| --- | --- | --- |
| 0. Groundwork | Prior-art review, tooling survey, task and scoring specification, this plan | Documents are in `docs/`, the skeleton passes the gates |
| 1. Vertical slice | The `classic` form family, the server-side judge, three model-free agents (oracle, rule-based filler, naive submitter), a run command that writes JSON results | `applybench run` scores all three agents on the smoke suite; the oracle is perfect, the naive agent triggers violations |
| 2. Task breadth | Families `combobox`, `wizard`, `components`, `autofill`, `traps`; seeded variation; Polish and English; public and hidden suites; suite versioning | The oracle is perfect on every public task; a hash test pins the suite |
| 3. Agents | Adapter interface, model gateway (token metering, budget cap, response cache, replay), MCP server, reference agent on a local model | A local model completes the public suite through the reference agent and through the MCP server, with cost and step traces recorded |
| 4. Results and site | Results service (FastAPI, PostgreSQL), OpenTelemetry traces, static site with leaderboard, charts and run replayer | `docker compose up` serves the API; the site builds from exported data and replays a run step by step |
| 5. Paid runs, on approval | Dry-run cost estimate per model, list of decisions for the owner | Estimate is written down with run counts, tokens and cost; nothing paid runs without approval |
| 6. Presentation and delivery | Article, README, short video, CI workflows, container images, infrastructure as code checked without applying | `make ci` mirrors the workflows; images build; `tofu validate` passes |
| 7. Review | Independent review of code, tests, texts, accessibility and security; fixes | Review findings are closed or recorded as limitations |

## Order inside stage 1

1. Task model: field specification, answer key, candidate and company generators, the `classic` family.
2. Form server: episodes, form rendering, event recording, upload and submit capture.
3. Judge: typed comparators, forbidden-action detectors, run verdict. Pure functions with unit and property tests.
4. Browser layer and the three model-free agents.
5. Runner and CLI: one command that starts the server, runs agents, writes the result bundle and prints a table.

## What is deliberately late

Paid model runs wait for approval (stage 5). Until then all measured results come from model-free agents and from small open models running locally on a CPU, which is slow, so the local-model runs use a subset of the public suite.
