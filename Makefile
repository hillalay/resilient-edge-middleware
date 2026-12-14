PYTHON ?= .venv/bin/python

.PHONY: setup lint format format-check typecheck test coverage check audit

setup:
	python3.12 -m venv .venv
	$(PYTHON) -m pip install -r requirements-dev.txt

lint:
	$(PYTHON) scripts/quality.py lint

format:
	$(PYTHON) scripts/quality.py format

format-check:
	$(PYTHON) scripts/quality.py format-check

typecheck:
	$(PYTHON) -m mypy

test:
	$(PYTHON) -m pytest -q -m "not benchmark and not slow and not docker and not network"

coverage:
	$(PYTHON) -m pytest -q -m "not benchmark and not slow and not docker and not network" --cov --cov-report=term-missing --cov-report=xml --cov-report=html --cov-report=json

check: lint format-check typecheck coverage

# Includes the documented legacy Ruff debt and may fail until that debt is
# addressed in separate, reviewed changes. Never silently filters diagnostics.
audit:
	$(PYTHON) scripts/quality.py lint --all
	$(PYTHON) scripts/quality.py format-check --all
