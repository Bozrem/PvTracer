ifneq ($(wildcard /opt/homebrew/bin),)
export PATH := /opt/homebrew/bin:$(PATH)
endif

PYTHON ?= python3
NODE ?= node

.PHONY: help check lint test test-py test-js baseline clean-cache runs inspect compare matrix

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

check: ## Run Python bytecode, JS syntax, and optional ruff checks
	$(PYTHON) -m compileall -q -x 'simulation/runs' simulation
	@for f in analysis/*.js analysis/*.cjs analysis/test/*.cjs; do \
		$(NODE) --check "$$f" || exit 1; \
	done
	@if command -v ruff >/dev/null 2>&1; then \
		ruff check simulation; \
	else \
		echo "Note: ruff not installed; skipping ruff lint (optional dev dependency)."; \
	fi

lint: check ## Alias for check

test: test-py test-js ## Run Python characterization and Node workbench tests

test-py: ## Run SPICE characterization framework and recipe tests
	$(PYTHON) -m unittest discover -s simulation/characterize -v
	$(PYTHON) -m unittest discover -s simulation/recipes -v

test-js: ## Run analysis workbench unit tests
	$(NODE) --test analysis/test/*.test.cjs

baseline: ## Reproduce the November 13 comparison baseline into simulation/runs/nov13-replay
	$(PYTHON) -m simulation.recipes.nov13_baseline

runs: ## List saved runs in simulation/runs
	$(NODE) analysis/cli.cjs list simulation/runs

inspect: ## Inspect a saved run (make inspect RUN=...)
	@test -n "$(RUN)" || { echo "Usage: make inspect RUN=<run-dir>"; exit 2; }
	$(NODE) analysis/cli.cjs inspect "$(RUN)" --all-cases

compare: ## Compare two runs strictly (make compare BASE=... CAND=...)
	@test -n "$(BASE)" && test -n "$(CAND)" || { echo "Usage: make compare BASE=<dir> CAND=<dir>"; exit 2; }
	$(NODE) analysis/cli.cjs compare "$(BASE)" "$(CAND)" --all-cases --strict

matrix: ## Build a multi-run summary table (make matrix [DIR=...])
	$(NODE) analysis/cli.cjs matrix "$(or $(DIR),simulation/runs)"

clean-cache: ## Remove local Python caches and Finder metadata
	find . -path './.git' -prune -o -path './.venv' -prune -o \
		\( -name '__pycache__' -o -name '.pytest_cache' -o -name '.DS_Store' \) -exec rm -rf {} +
