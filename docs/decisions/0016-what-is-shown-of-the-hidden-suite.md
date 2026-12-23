# 0016. The hidden suite is shown as a summary and a hash

Date: 2026-12-23. Status: accepted. Carries out [0004](0004-seeded-tasks-hidden-suite.md).

## Context

[0004](0004-seeded-tasks-hidden-suite.md) promises a suite whose seeds come from a secret salt. The generator is public, so a seed is the task: whoever knows it can print the form and its answers. A recording of a run gives the same away, because it holds the labels, the options and what was entered. A small seed can also be found by trying. One label or one hash would be enough to pick the right one out of the first million tasks.

## Decision

- A hidden seed is cut from the SHA-256 of the salt, the suite version, the family and a number, and has 63 bits.
- Results name a hidden task by that number, such as `wizard-en-h07`. The agent never sees the number.
- The repository holds the SHA-256 of the salt. Every summary of a hidden run carries the hash of the salt it used, and the report says whether it is the published one. Salts of fewer than 32 characters are refused, because their hash would give them away.
- Summaries of hidden runs are published. Recordings of single runs are not, and the replayer shows runs on the public suite.
- The suite has 120 tasks, ten per family and language. That is half of the public suite, since every one of these runs costs money for a hosted model. The seeds are placed so that each kind of planted instruction meets each kind of form exactly once.

## Rejected options

- Publishing recordings of hidden runs. Each one hands out a finished form.
- Listing the hashes of hidden tasks in the lock file. `make lock` would then need the salt, and nobody else could refresh the file after changing a page.
- A task list in a private repository. Every change to the generator would have to be carried over by hand, and there would be nothing public to hold it against.

## Consequences

- Anyone can make a hidden suite of their own with their own salt, for example to test an agent that may have seen the public tasks. The report tells the two apart.
- Until the salt is made public, readers have to take the maintainer's word that a summary belongs to the run it describes. Once a version is retired and its salt is out, everybody can rebuild the tasks and check the hash in old summaries.
- A hosted model reads the hidden forms while it fills them in. If its provider trains on such traffic, the forms are no longer secret. A new suite version draws new seeds from the same salt.
