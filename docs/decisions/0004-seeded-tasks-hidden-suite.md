# 0004. Tasks come from a seeded generator; the leaderboard uses hidden seeds

Date: 2026-12-23. Status: accepted.

## Context

A fixed public task list ends up in training data and in prompts, after which the scores measure recall. A private task list cannot be inspected or reproduced by anyone else.

## Decision

Tasks are produced by a public, deterministic generator from a family, a seed, a language and a suite version. The public suite is a list of seeds in the repository. The hidden suite derives its seeds from a secret salt kept outside the repository; the repository holds a SHA-256 commitment to that salt.

Seeds change what an agent could otherwise memorise: label wording, field order, widget variants, which facts the candidate profile lacks, and where a trap sits.

## Rejected options

- Hand-written tasks only. They are easier to make realistic and impossible to refresh at scale.
- A fully private suite. It asks readers to trust numbers they cannot check.

## Consequences

- Anyone can generate as many practice tasks as they want and can audit the generator.
- The hidden suite has the same distribution as the public one, so a public score predicts a hidden score, while exact answers cannot be looked up.
- The salt has to be backed up by the maintainer. If it is lost, a new hidden suite and a new commitment are needed, and old leaderboard rows cannot be extended.
