# The site

A static site with the ranking, the replays and the kinds of errors. It is built from the runs in [`results/`](../results), which `applybench export` turns into the files in `public/data`. Why it is made this way is in [ADR 0025](../docs/decisions/0025-a-static-site-from-exported-runs.md), and why every run is a line in [ADR 0030](../docs/decisions/0030-every-run-is-drawn-as-a-line.md).

```
make site       # from the root of the repository: http://127.0.0.1:19301
make site-ci    # types, lint, unit tests, build, browser tests with axe
```

It needs Node 22 or newer and pnpm.

## New results

```
uv run applybench run --suite smoke --agents rules --out results/rules
uv run applybench run --suite smoke --agents rules --only classic-en-1 --film --out results/replays-rules
make results
```

The first run ranks an agent on the whole suite. The second films single forms, and its replays are linked from the ranking when both runs ended with the same verdict.

## Where things are

| Path                          | Holds                                                                           |
| ----------------------------- | ------------------------------------------------------------------------------- |
| `src/lib/line.ts`             | The line of a run: a letter for each beat goes in, a path comes out             |
| `src/lib/shapes.ts`           | The movement of each kind of error                                              |
| `src/lib/replay.ts`           | What the form held at a step, which picture shows it, which error belongs to it |
| `src/lib/data.ts`             | The shape of the exported data, checked at build time                           |
| `src/components/Strip.tsx`    | The paper and the pen under a replay and under the form in the article          |
| `src/components/Replayer.tsx` | The replays. They and that form (`Trial.tsx`) are the parts that need React     |
| `src/scripts`                 | Short scripts for the pens, the ranking, the headline and the theme             |
| `src/styles/global.css`       | Colours, the voices of the agents, the yellow sheet and the pen                 |
| `readme/`                     | The ranking in the README, drawn from the same data as the ranking of the site  |
| `tests/unit`, `tests/pages`   | Tests of the code, and tests in a browser on both screen sizes                  |

`SITE_URL` and `SITE_BASE` set the address when the site is built for a host.
