# Changelog

## v0.1.0 — 2026-12-28

Initial public release; pre-registered gate **PASS** (`gate_passed=true`,
`all_success_passed=true`, `kill_triggered=false`).

### Added

- Exact shared-boundary sensitivity solver for paired ASR transcript systems:
  - local JSONL input with `id`, `reference`, `hypothesis_a`, `hypothesis_b` and
    optional `block`; identical normalization (NFKC, lowercase, Unicode alphanumeric
    tokens) and shared partitioning for both systems; strict 100-utterance cap per
    independently evaluated block.
  - RapidFuzz word-level Levenshtein precomputation for every contiguous utterance
    interval.
  - O(n^3) DP over interval endpoints and removed-boundary counts giving attainable
    minimum/maximum edit-count difference for each removal count and a minimum-removal
    reversal witness; ties are never classified as reversals.
  - Exhaustive shared-partition enumeration validation with direct block rescoring for
    small instances (all 40 generated eight-utterance comparisons and 12 gold fixtures).
  - Real JiWER 4.0.0 separate (`wer_default`) and explicitly contiguous
    (`wer_contiguous` transformation) scoring checks using integer edit counts as the
    primary oracle across all 52 comparisons (104 endpoint checks).
  - Independent witness replay under the same shared partition for both systems.
- Deterministic fixtures: 40 generated eight-utterance comparisons (seed 1729, five
  construction patterns), 12 hand-constructed gold fixtures (4 one-boundary reversals,
  4 two-boundary reversals, 4 impossible reversals), 100-utterance scale fixture with at
  most 8 words per utterance.
- CLI (`werboundary analyze`, `gate`, `scale`, `canonical`, `check`) and Python API.
- Automated gate check (`experiments/check_gate.py`) recomputing every success and kill
  criterion from checked-in evidence and emitting `reports/gate.json`; deterministic
  experiment runner (`experiments/run_experiment.py`); generated `reports/findings.md`.
- Offline unit tests plus live real-tool integration tests (34 tests total, zero skips),
  deterministic canonical report repetition, scale resource gate, CI workflow with
  offline, live and gate jobs.

### Gate snapshot

- S1: 40 generated 8-utterance comparisons, 5,120 shared partitions, 0 DP/exhaustive
  extrema mismatches.
- S2: 12 gold fixtures, 4/4/4 categories, 0 minimum-removal errors.
- S3: 52 comparisons, 104 JiWER endpoint checks, 0 integer edit-count mismatches.
- S4: 32 reported reversals (8 gold + 24 generated) replayed strictly under shared
  partitions, 0 replay failures, 0 tie misclassifications (528 tie partitions observed).
- S5: 100-utterance scale fixture (max 8 words/utterance) completed in ~0.11 s and
  ~31.7 MiB peak RSS on the generating machine; canonical report repeated byte-identically.
- K1–K4: not triggered.
