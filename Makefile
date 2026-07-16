.PHONY: help install dev run test lint ingest-v1 ingest-v2 demo clean

help:
	@echo "install    Install runtime deps"
	@echo "dev        Install runtime + dev deps"
	@echo "run        Start the API (uvicorn, reload)"
	@echo "test       Run the test suite"
	@echo "ingest-v1  Ingest the CT-200 v1 manual via CLI"
	@echo "ingest-v2  Ingest the CT-200 v2 manual as a new version"
	@echo "demo       Run the end-to-end curl walkthrough (needs a running server)"

install:
	pip install -r requirements.txt

dev:
	pip install -r requirements-dev.txt

run:
	uvicorn app.main:app --reload --port 8000

test:
	pytest

lint:
	ruff check app scripts

ingest-v1:
	python -m scripts.ingest data/ct200_manual.pdf --name "CT-200 Manual" --label v1

ingest-v2:
	python -m scripts.ingest data/ct200_manual_v2.pdf --name "CT-200 Manual" --label v2

demo:
	bash scripts/demo_flow.sh

clean:
	rm -rf data/doctrace.db data/doctrace.db-* data/docstore data/uploads __pycache__ .pytest_cache
