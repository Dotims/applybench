# applybench

A reproducible, fully offline benchmark of how AI agents fill in job application forms. It measures how many fields an agent gets right, what one form costs, how long it takes, and what the agent did that it was told not to do.

Status: early development. The task and scoring specification is in [docs/spec](docs/spec), the build plan in [docs/plan.md](docs/plan.md).

## Ground rules

- Agents never touch a live employer form or a live applicant tracking system. Every form is served locally, belongs to a fictional company, and is filled in for a synthetic candidate.
- The form server is the judge. It records every field change, consent tick and submit attempt, so scoring does not depend on what an agent reports about itself.
- Forbidden actions are counted on their own and are never averaged with correctness.

## Development

```
uv sync
uv run playwright install chromium --only-shell
make ci
```

## License

MIT, see [LICENSE](LICENSE).
