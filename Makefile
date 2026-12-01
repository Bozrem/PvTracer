ifneq ($(wildcard /opt/homebrew/bin),)
export PATH := /opt/homebrew/bin:$(PATH)
endif

PYTHON ?= python3
NODE ?= node

.PHONY: help test test-py test-js clean-cache baseline

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

test: test-py test-js ## Run Python characterization and Node workbench tests

test-py: ## Run SPICE characterization framework and recipe tests
	$(PYTHON) -m unittest discover -s simulation/characterize -v
	$(PYTHON) -m unittest discover -s simulation/recipes -v

test-js: ## Run analysis workbench unit tests
	$(NODE) --test analysis/test/*.test.cjs

baseline: ## Reproduce the November 13 comparison baseline into simulation/runs/nov13-replay
	$(PYTHON) -m simulation.recipes.nov13_baseline

clean-cache: ## Remove local Python caches and Finder metadata
	find . -path './.git' -prune -o -path './.venv' -prune -o \
		\( -name '__pycache__' -o -name '.pytest_cache' -o -name '.DS_Store' \) -exec rm -rf {} +
