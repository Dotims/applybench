.PHONY: setup fmt fmt-check lint typecheck test ci lock solvable results site site-ci site-setup site-data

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

# The table in the README and the data of the site, both from the runs in results/.
results: site-data
	uv run python -m applybench.readme

site-setup:
	cd site && pnpm install --frozen-lockfile

site-data:
	uv run applybench export results/*

# The site on http://127.0.0.1:19301.
site: site-setup site-data
	cd site && pnpm build && pnpm preview

site-ci: site-setup site-data
	cd site && pnpm check && pnpm test && pnpm build && pnpm test:pages

# Accepts the tasks and pages as they are now. The test on the lock file says when this is right.
lock:
	uv run python -m applybench.fingerprint

# The agent with the answer key on all public tasks: several minutes, in a real browser.
solvable:
	uv run applybench check --suite public --workers 4
