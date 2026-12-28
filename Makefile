.PHONY: sync lint test offline live experiment gate check build clean

sync:
	uv sync --locked

lint:
	uv run ruff check .

test:
	uv run pytest

offline:
	uv run pytest -q -m "not live"

live:
	uv run pytest -q

experiment:
	uv run python experiments/run_experiment.py --seed 1729 --out-dir reports --gate-report reports/gate.json

gate:
	uv run python experiments/check_gate.py

check:
	uv run python experiments/check_gate.py --check

build:
	uv build

clean:
	rm -rf dist build .pytest_cache .ruff_cache
