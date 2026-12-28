# AGENTS.md — werboundary

Project instructions for `~/workspaces/projects/werboundary`. Host facts and universal
safety live in `~/.config/opencode/AGENTS.md` and `~/workspaces/AGENTS.md`; this file
covers only this project.

## Purpose

`werboundary` is a small text-only research/verification tool that finds the minimum
number of shared utterance boundaries whose removal reverses the WER ranking of two
paired ASR transcript systems. It precomputes edit costs for all contiguous utterance
intervals, runs an exact DP over interval endpoints and removed-boundary counts,
validates small instances by exhaustive partition enumeration, checks real JiWER
separate/contiguous integer edit counts, and replays every reported minimum-removal
witness. It is not a serving component, ASR model, audio pipeline or JiWER patch.

## Commands

```bash
uv sync --locked
uv run ruff check .
uv run pytest                      # all tests (offline + live real JiWER/RapidFuzz)
uv run pytest -q -m "not live"     # offline unit tests
uv run pytest -q -m live           # live real-tool tests
uv run python experiments/run_experiment.py --seed 1729 --out-dir reports --gate-report reports/gate.json
uv run python experiments/check_gate.py            # recompute/write reports/gate.json
uv run python experiments/check_gate.py --check    # fail if gate/findings stale or gate failed
uv run python -m werboundary gate --seed 1729 --report reports/gate.json
uv run werboundary analyze examples/proposal_example.jsonl
uv build
```

## Layout

- `src/werboundary/` — package: `models.py`, `normalize.py` (NFKC/lowercase/alnum
  tokenization, JSONL validation, 100-utterance per-block cap), `scoring.py` (RapidFuzz
  interval costs, partition helpers, real JiWER separate/contiguous integer counts),
  `solver.py` (exact DP extrema/witness and exhaustive enumeration), `fixtures.py`
  (40 deterministic generated comparisons, 12 hand-constructed gold fixtures, 100-utterance
  scale fixture), `analysis.py` (comparison report, witness replay, canonical report),
  `gatecheck.py` (recompute gate from checked-in evidence), `reporting.py` (findings
  rendering), `experiment.py` (full run, scale subprocess, manifest/hashes), `cli.py`.
- `experiments/` — `run_experiment.py` and `check_gate.py` gate scripts.
- `tests/` — pytest suite; tests marked `live` exercise real pinned JiWER/RapidFuzz
  scoring or full experiment/CLI runs. Tests marked `gate` verify checked-in evidence.
- `reports/` — checked-in evidence: `canonical_report.json`, `scale.json`,
  `run_manifest.json`, `gate.json`, `findings.md`.
- `examples/` — local JSONL inputs.
- `docs/methodology.md` — mathematical/algorithmic protocol and limitations.
- `GATE.md` — pre-registered gate copied from the proposal before implementation.

## Pinned dependencies and constraints

- Python `3.12` (`.python-version`), `jiwer==4.0.0`, `rapidfuzz==3.14.1`,
  `pytest==8.4.1`, `ruff==0.11.2` (dev); `uv.lock` is authoritative.
- CPU-only, offline at runtime, in process only. No audio, ASR models, model weights,
  paid APIs, secrets, HTTP services, public listeners, ports, timers or background
  services.
- Never replace real JiWER scoring with mocks in live/evidence paths. Offline tests cover
  unit logic; live tests cover real JiWER separate/contiguous scoring and full runs.
- `reports/canonical_report.json` is deterministic and byte-identical across repeated
  runs. `reports/scale.json` timing/RSS values are real measurements from the generating
  run; CI reruns the full experiment to `.runtime/` and verifies thresholds plus
  byte-identical canonical output, and `check_gate.py --check` verifies checked-in
  `gate.json`/`findings.md` freshness.
- Never edit numbers in `reports/` by hand. Regenerate with `experiments/run_experiment.py`
  or `python -m werboundary gate`, then run `experiments/check_gate.py`.
- All scratch artifacts go under ignored `.runtime/`; never commit caches, venvs,
  wheels, dist or secrets.
- Do not weaken thresholds, kill criteria or pre-registered gate text in `GATE.md`.
- Gate-first: do not create/push a public repo, tag or release unless
  `reports/gate.json` has `gate_passed == true` and `kill_triggered == false`; no
  automatic upstream issue/PR filing.
- Keep project-local changes inside this directory; do not touch workspace-level files,
  the ledger, the website repo or sibling projects.
- Exact analysis is capped at 100 utterances per independently evaluated block; never
  remove that guard or silently approximate larger inputs.

## Conventions

- Python 3.12, `from __future__ import annotations`, line length 110, ruff rules
  `E,F,I,W` (see `pyproject.toml`).
- Stable deterministic output: sorted JSON keys, trailing newline, no wall-clock values
  in the canonical report.
- Tests must pass with zero skips. Live tests must use the real pinned JiWER/RapidFuzz
  packages, never mocks.
- Findings must remain honest: cite prior art, bounded synthetic scope and limitations
  in `README.md`, `docs/methodology.md` and `reports/findings.md`.
