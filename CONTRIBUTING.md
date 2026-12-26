# Contributing

The most useful reports are about the judge: a run that got a result it did not deserve. `applybench show <trace>` prints a run step by step, and the file of the run in `episodes/` holds everything the form server recorded. Attach both.

## Setting up

```
make setup
make ci
```

`make setup` needs [uv](https://docs.astral.sh/uv/) and downloads a headless Chromium for Playwright. `make ci` runs the formatter, the linter, mypy in strict mode and the tests. Many tests drive a real browser, so expect several minutes. For the site there is `make site-ci`, which needs Node 22 and pnpm.

## Changing a form or a task

Every task and page has a hash in `src/applybench/suites.lock.json`. A change to one of them fails a test that names what is different. When the change is meant, run `make lock` and say in the commit why the tasks changed. Then run `make solvable`: the agent that knows the answers has to get every form right.

No name, picture, text or code of a real application system may go into a form. Describe the pattern and write it anew. Candidates and companies are made up, and phone numbers come from ranges that are kept for fiction.

## Changing the judge

Start with a test that shows the wrong result. A rule that people could argue about gets a [decision record](docs/decisions/README.md) with the options that were turned down.

## Adding results

Results in `results/` come from `applybench run` with the published suite and nothing changed by hand. Send the whole directory of the run. `make results` rewrites the table and the ranking in the README and the data of the site from it.

Agents never run against the form of a real employer, not even to look at it. Changes that would make this possible are turned down.
