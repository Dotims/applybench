# Plan

`main` is always in a state that can be shown. A part is merged when the formatter, the linter, the type check and the tests pass and a live run shows that it does what it should.

| Part | State |
| --- | --- |
| Task and scoring specification, review of earlier work | Done |
| Form server, judge, agents without a model, one command that runs and scores them | Done |
| Six kinds of forms in Polish and English, a public and a hidden suite, a lock on both | Done |
| Model gateway with prices, limits and recorded answers | Done |
| Reference agent, a plain tool loop, MCP server, programs from outside | Done |
| Trace and pictures of every step, export, static site with ranking and replays | Done |
| Results of small open models on a laptop | In progress |
| Article on why agents fail on application forms | Written, the part about models follows their results |
| GitHub Actions for the checks, the site and the published results | Done |
| Results service: FastAPI and PostgreSQL, judges every run again from its raw events | Done |
| Tools of model vendors for computer use, tried against a fake provider | Later |
| Container images, one command for service, database and site, monitoring | Done |
| Infrastructure as code for one small server, checked without an account | Later |
| Results of paid models | Open, depends on a budget |

## Order of the results

Agents without a model come first, because they show that the tasks can be solved and that the judge catches what it should. Small open models follow. They run on the processor of a laptop and need several minutes for a form, so they do the suite with 26 forms before the one with 240. Paid models are priced with `applybench estimate` before anything is spent.
