# kdx-core developer shortcuts (uv-first, pip-compatible fallbacks).
# The runner resolves itself: with uv on PATH it is 'uv run ', without it the
# project venv's bin directory ('.venv/bin/'). Override RUN only if you keep
# tools elsewhere; keep the join style (a trailing space for 'uv run ', none for
# a bin directory).
UV := $(shell command -v uv 2>/dev/null)
RUN ?= $(if $(UV),$(UV) run ,.venv/bin/)
PY ?= $(if $(PYTHON),$(PYTHON),$(RUN)python)

.PHONY: help install sync test coverage lint typecheck fmt check clean run doctor modules config demo

help:
	@echo "kdx-core targets:"
	@echo "  make install     install the project with dev extras into .venv (needs uv)"
	@echo "  make test        run the pytest suite"
	@echo "  make coverage    run the suite and enforce the coverage floor"
	@echo "  make lint        run ruff checks and the format check"
	@echo "  make typecheck   run mypy"
	@echo "  make check       lint (and format) + typecheck + coverage"
	@echo "  make run         boot the chassis (Ctrl+C for a clean abort)"
	@echo "  make doctor      print the environment inspection report"
	@echo "  make modules     list discovered modules"
	@echo "  make config      show resolved configuration with provenance"
	@echo "without uv on PATH: create .venv first (python3 -m venv .venv && pip install -e '.[dev]')"

install:
	$(UV) venv --allow-existing
	$(UV) pip install -e ".[dev]"

sync:
	$(UV) sync --extra dev

test:
	$(PY) -m pytest -q

# The floor is a ratchet: it is set one point under the measured total, so a
# removed test or a new untested branch fails the bar instead of sliding by.
# Measured 92.1% (1616 tests) on Linux at v0.9.25; the floor sits under it, never above.
COVERAGE_FLOOR ?= 91

coverage:
	$(PY) -m pytest -q --cov=kdx_core --cov-report=term-missing --cov-fail-under=$(COVERAGE_FLOOR)

lint:
	$(RUN)ruff check src tests scripts
	$(RUN)ruff format --check src tests scripts

typecheck:
	$(RUN)mypy
	$(RUN)mypy --platform win32
	$(RUN)mypy --platform darwin

fmt:
	$(RUN)ruff check --fix src tests scripts
	$(RUN)ruff format src tests scripts

check: lint typecheck coverage

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov dist build var

run:
	$(RUN)kdx run

doctor:
	$(RUN)kdx doctor

modules:
	$(RUN)kdx modules list

config:
	$(RUN)kdx config show

demo:
	$(RUN)kdx run --once
