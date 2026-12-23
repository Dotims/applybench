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

test:
	uv run pytest

ci: fmt-check lint typecheck test
