.PHONY: setup fmt fmt-check lint typecheck test ci lock solvable results site site-ci site-setup site-data workflows audit

setup:
	uv sync
	PLAYWRIGHT_SKIP_BROWSER_GC=1 uv run playwright install chromium --only-shell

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

# The workflows of GitHub Actions: mistakes with actionlint, unsafe settings with zizmor.
workflows:
	uvx --from actionlint-py==1.7.12.25 actionlint
	uvx zizmor==1.33.1 --offline --persona=pedantic .github/workflows

# Known holes in all Python packages, in what the site sends to a browser, and critical ones in the
# tools that build it. The one left out needs a crafted TIFF, and nothing here opens images.
audit:
	uv export --locked --no-emit-project --all-groups -q | uvx pip-audit==2.10.1 \
		-r /dev/stdin --disable-pip --require-hashes --ignore-vuln GHSA-rr9w-vmjp-9cg9
	cd site && pnpm audit --prod && pnpm audit --audit-level critical
