# 0027. The results service keeps the evidence and judges it again

Date: 2026-12-24. Status: accepted.

## Context

A run leaves a directory behind. That is enough for one person on one machine. With runs from several machines somebody has to collect them, and three questions come up.

- A sender can have an older judge than everybody else, or can have changed a verdict by hand. The ranking has to rest on one judge.
- The judge gets better with time. A run with a local model takes hours and one with a paid model costs money, so a better judge should not mean that runs have to be repeated.
- Some questions go across runs, for example which question of the forms most agents get wrong.

## Decision

`applybench service` is a FastAPI application on PostgreSQL. It keeps what was recorded in a run and treats everything else as something that follows from it.

- Runs, forms and events are written once and never changed. A form has one record: the same one sent again changes nothing, another one is refused. A run is named by a digest of its plan and its first form, so an interrupted upload can simply be started again.
- The verdict that comes with a form is kept as the claim of the sender. The service judges the events itself, tells the sender whether both agree, and ranks from its own verdict.
- Every verdict is stored under the name of the judge that made it. The name is a hash of the source of the judge and of the version of the package that compares phone numbers. A new version of the service adds verdicts next to the old ones with `applybench service prepare`. Nothing is written over, so the old version can serve its ranking until the new one is ready, and the command can be stopped, repeated or run by several processes at once. They share the work with [`SKIP LOCKED`](https://www.postgresql.org/docs/current/sql-select.html).
- A run is taken only when its suite has the hash that the service computes itself. With other tasks nobody could say what was right. When a later version drops a task, its runs keep the verdicts they have.
- A run enters the ranking when all of its forms are there. The numbers are made by the code that makes the summary of a local run, and a test compares the two: same shares, same intervals.
- Everybody can read, and whoever sends runs needs a token. A service that was started without one takes no runs. Results of hidden forms are shown to senders only.
- The commands that send and fetch do not trust the service either. Names of runs and tasks that it gives are checked before they become names of files.

Events are columns except for their values, which are stored as `json`. The other type, `jsonb`, [writes numbers in its own way](https://www.postgresql.org/docs/current/datatype-json.html): a generated test sent 3.283660763021957e+16 and got another number back. Verdicts are `jsonb`, because they are searched. Neither text nor `jsonb` can hold the character U+0000. The form server replaces it before it writes an event, and the service refuses it.

The bytes of a PDF depend on the library that packed it, and [Python on Windows](https://docs.python.org/3/whatsnew/3.14.html#zlib) has another one than Python on Linux. A service on another machine would take the right resume for a wrong file. Results therefore say which file was handed out.

## Rejected options

- Taking the numbers of the sender. Two rows of one ranking could then rest on two judges.
- Only storing the directories, for example in a bucket. They would be safe there, but questions across runs would mean reading all of them.
- One JSON document for each form. It is shorter to write, and it hides that events have an order, belong to a form and are complete.
- Overwriting a verdict when the judge changes. What the change did could not be looked up later, and a stopped update would leave a ranking by two judges.
- SQLite. It would do for one process. Runs that arrive side by side and an update during operation need locks on single rows.
- A queue for judging. A verdict takes milliseconds, and the sender wants to know it.

## Consequences

- The service cannot tell whether a record is true. Whoever has the token could send invented events. The published runs without a model are repeated by GitHub Actions for that reason, and results from others should come with the command that made them.
- Traces and pictures are not stored. A replay needs the directory of the run.
- The static site does not need the service ([ADR 0025](0025-a-static-site-from-exported-runs.md)). `applybench service fetch` turns stored runs into directories, and `applybench export` makes the site from them.
- The tests need PostgreSQL. They start a server of their own that listens on a socket file only.
