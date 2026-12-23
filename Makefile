.PHONY: setup fmt fmt-check lint typecheck test ci lock solvable

setup:
	uv sync
	uv run playwright install chromium --only-shell

fmt:
	uv run ruff format .
	uv run ruff check --fix .

fmt-check:
	uv run ruff format --check .

lint:
	uv run ruff check .

typecheck:
	uv run mypy

# Tests that share a browser run carry an xdist group, all others go to whichever process is free.
test:
	uv run pytest -n 4 --dist loadgroup --durations=15

ci:
	$(MAKE) -j4 --output-sync=target fmt-check lint typecheck test

# Accepts the tasks and pages as they are now. The test on the lock file says when this is right.
lock:
	uv run python -m applybench.fingerprint

# The agent with the answer key on all public tasks: several minutes, in a real browser.
solvable:
	uv run applybench check --suite public --workers 4
