.PHONY: dev verify test lint

PYTHON ?= .venv/Scripts/python

dev:
	powershell -ExecutionPolicy Bypass -File scripts/dev.ps1

verify:
	powershell -ExecutionPolicy Bypass -File scripts/verify.ps1

lint:
	$(PYTHON) -m ruff check app tests

test:
	$(PYTHON) -m pytest -q
	npm --prefix frontend test
