.PHONY: setup fmt fmt-check lint typecheck test ci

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
