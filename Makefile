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

# One file per process: a file shares its browser run, so it is never split.
test:
	uv run pytest -n 4 --dist loadfile

ci:
	$(MAKE) -j4 --output-sync=target fmt-check lint typecheck test
