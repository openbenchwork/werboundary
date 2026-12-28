# werboundary

**Find ASR evaluation wins caused by erased utterance boundaries — and the smallest
number of shared boundaries whose removal reverses a paired WER ranking.**

Given paired local transcripts (utterance ID, reference, hypothesis A, hypothesis B),
`werboundary` scores both systems under the same normalization and the same utterance
partition. It precomputes word-level edit costs for every contiguous utterance interval,
then runs an exact dynamic program over interval endpoints and removed-boundary counts
to find the attainable minimum and maximum edit-count difference for every number of
erased boundaries. A minimum-removal reversal witness names the exact removed boundary
indices and the words responsible, and every reported reversal is replayed and verified
under the same shared partition for both systems.

Text-only, CPU-only, offline at runtime. No audio, ASR models, model weights, paid APIs,
secrets, public listeners, or services. Pinned real dependencies: **JiWER 4.0.0** and
**RapidFuzz 3.14.1**.

## Gate result — PASS

Pre-registered criteria were copied verbatim into [`GATE.md`](GATE.md) before
implementation. [`reports/gate.json`](reports/gate.json) is recomputed from checked-in
real-run evidence by `experiments/check_gate.py`.

| ID | Pre-registered criterion (frozen) | Observed | Result |
|---|---|---|---|
| S1 | 40 generated eight-utterance comparisons; all 128 shared partitions per comparison; exhaustive min/max error difference reproduced for every removal count. `partition_evaluations == 5120`, `dp_extrema_mismatches == 0` | `partition_evaluations = 5120`, `dp_extrema_mismatches = 0`, 40 comparisons × 128 partitions | PASS |
| S2 | 12 hand-constructed fixtures: 4 one-boundary reversals, 4 two-boundary reversals, 4 impossible reversals. `gold_cases == 12`, `minimum_removal_errors == 0` | `gold_cases = 12` (4/4/4), `minimum_removal_errors = 0` | PASS |
| S3 | Match JiWER separate and explicitly contiguous scoring on all 52 comparisons using integer edit counts as the primary oracle. `jiwer_endpoint_checks == 104`, `jiwer_count_mismatches == 0` | 52 comparisons × 2 endpoints = `104` checks, `0` mismatches | PASS |
| S4 | Replay every reported reversal under the same partition for both systems and reproduce its strict winner; no tie labelled a reversal. `witness_replay_failures == 0`, `tie_misclassifications == 0` | 32 reported reversals replayed (8 gold + 24 generated), `witness_replay_failures = 0`, `tie_misclassifications = 0` (528 exact tie partitions observed) | PASS |
| S5 | 100-utterance fixture with at most 8 words per utterance in ≤60 s and <1 GiB peak RSS; canonical report repeated identically. `scale_seconds <= 60`, `peak_rss_mib < 1024`, `repeat_equal == true` | 100 utterances, max 8 words, `0.110857 s`, `31.691 MiB`, `repeat_equal = true` (canonical SHA-256 `bc986a1e…a02ed7`) | PASS |

| Kill | Trigger (frozen) | Observed | Status |
|---|---|---|---|
| K1 | Any disagreement with exhaustive enumeration (`dp_extrema_mismatches > 0` or `exhaustive_partition_mismatches > 0`) | 0 / 0 | clear |
| K2 | Any disagreement with JiWER endpoint checks (`jiwer_count_mismatches > 0`) | 0 | clear |
| K3 | Claimed reversal needs different segmentation for the two systems (`asymmetric_partitions > 0`) | 0 | clear |
| K4 | Missing replayable minimum-removal witness or missed resource target | 0 missing, 0 replay failures, `0.110857 s`, `31.691 MiB` | clear |

`reports/gate.json`: `gate_passed = true`, `all_success_passed = true`,
`kill_triggered = false`. Reports: [`reports/findings.md`](reports/findings.md),
[`reports/canonical_report.json`](reports/canonical_report.json),
[`reports/scale.json`](reports/scale.json), [`reports/run_manifest.json`](reports/run_manifest.json).

### Honest snapshot

- The experiment is a **bounded synthetic mechanism demonstration**, not an empirical
  benchmark of real ASR systems. The 8 hand-constructed reversal fixtures (4 requiring
  one boundary, 4 requiring two) and 4 impossible fixtures behave as expected; the 40
  generated eight-utterance comparisons cover five deterministic construction patterns
  and yield 24 minimal reversals (8 one-boundary, 8 two-boundary, 8 opposite-direction)
  plus 8 baseline ties that are never classified as reversals.
- JiWER's real `process_words` path is the scoring oracle in separate and explicit
  contiguous modes (`wer_default` vs the `wer_contiguous` transformation), compared on
  integer `substitutions + deletions + insertions` for both systems on all 52
  comparisons. The float WER is stored for transparency but is not the primary oracle.
- Exact analysis is capped at **100 utterances per independently evaluated block**;
  101 or more is rejected rather than approximated. The scale fixture is 100 utterances
  with at most 8 words each; wall-clock and peak-RSS values in `reports/scale.json` are
  measurements from the checked-in generating run. The deterministic canonical report
  excludes those volatile values, and CI reruns the full pipeline to verify thresholds
  and byte-identical canonical output.
- The two-boundary gold fixtures tie at one removal (`edits_A == edits_B`) and reverse
  strictly at two; ties are classified as ties, never reversals. A reversal is defined
  against a strict separate-utterance baseline winner.

## Quick start

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --locked

# Offline/unit tests and full suite (live tests use real pinned JiWER/RapidFuzz)
uv run pytest -q -m "not live"
uv run pytest -q

# Analyze the proposal's motivating two-utterance example
uv run werboundary analyze examples/proposal_example.jsonl

# Regenerate all checked-in reports from real runs, then verify gate freshness
uv run python experiments/run_experiment.py --seed 1729
uv run python experiments/check_gate.py --check

# Pre-registered gate command (runs the experiment and emits gate JSON)
uv run python -m werboundary gate --seed 1729 --report reports/gate.json

# Lint and build distribution
uv run ruff check .
uv build
```

The proposal's example is a one-boundary reversal:

| Transcript | Utterance 1 | Utterance 2 | Separate errors | Joined errors |
|---|---|---|---:|---:|
| Reference | go home | now | — | — |
| System A | go there | now | 1 | 1 |
| System B | go | home now | 2 | 0 |

`werboundary analyze examples/proposal_example.jsonl` reports baseline winner `A`
(1 vs 2 edits) and a minimum-removal witness: remove boundary `[0]` to get edits
A=1, B=0, strict winner `B`.

## CLI

```text
werboundary analyze INPUT.jsonl [--output REPORT.json] [--exhaustive]
werboundary gate --seed 1729 [--report reports/gate.json] [--out-dir reports]
werboundary scale --seed 1729 [--report scale.json]
werboundary canonical --seed 1729 [--generated-count 40] [--report PATH]
werboundary check [--reports-dir reports] [--report PATH] [--check]
```

### Input JSONL format

One JSON object per line:

```json
{"id": "u1", "reference": "go home", "hypothesis_a": "go there", "hypothesis_b": "go"}
{"id": "u2", "reference": "now", "hypothesis_a": "now", "hypothesis_b": "home now"}
```

- Required string fields: `id` (non-empty, unique), `reference`, `hypothesis_a`,
  `hypothesis_b`.
- Optional non-empty string field: `block`. Utterances are grouped by block in
  first-seen order and each block is analyzed independently. Each block is capped at
  **100 utterances**; larger blocks raise a clear `InputError` (CLI exit code 2).
- References must contain at least one normalized word. Empty hypotheses are allowed
  (they score as deletions). Malformed JSON, missing fields, wrong types and duplicate
  IDs are rejected.
- Both systems always use the identical normalization and the identical shared
  partition. Normalization is Unicode NFKC, lowercasing, and maximal runs of Unicode
  letters/digits (`[^\W_]+`); punctuation and underscore are separators.

`analyze` prints a concise summary per block and can write the full JSON analysis
report (`--output`). `--exhaustive` additionally enumerates all shared partitions for
small blocks (up to 12 utterances).

### Checked-in gate scripts

```bash
uv run python experiments/run_experiment.py --seed 1729 --out-dir reports --gate-report reports/gate.json
uv run python experiments/check_gate.py            # recompute and write reports/gate.json
uv run python experiments/check_gate.py --check    # fail if gate/findings stale or gate failed
```

`experiments/check_gate.py` reads only the checked-in evidence (`canonical_report.json`,
`scale.json`, `run_manifest.json`) and recomputes every success and kill condition from
the recorded raw costs, partitions, counts and witness tokens. It verifies that the
canonical report hashes match two repeated runs, replays every reported reversal in both
systems under its shared partition, recomputes exhaustive extrema from the stored
per-mask differences, and fails closed on missing, malformed or stale evidence.

## Python API

```python
from werboundary.analysis import analyze_comparison, replay_reversal
from werboundary.normalize import comparison_from_block, group_blocks, load_jsonl
from werboundary.scoring import compute_interval_costs, jiwer_counts
from werboundary.solver import enumerate_partitions, solve_dp

utterances = load_jsonl("examples/proposal_example.jsonl")
block_name, block = group_blocks(utterances)[0]
comparison = comparison_from_block(block_name, block)

costs = compute_interval_costs(comparison)   # all contiguous interval edit costs
dp = solve_dp(costs)                         # exact per-k extrema + witness
print(dp.baseline_winner, dp.min_reversal_removed, dp.reversal_witness)
print([entry.summary_dict() for entry in dp.per_k])

exhaustive = enumerate_partitions(costs)     # small instances only
print(exhaustive.min_reversal_removed, exhaustive.direct_block_mismatches)

entry = analyze_comparison(comparison, run_exhaustive=True, run_jiwer=True)
print(entry["reversal"])
```

Lower-level pieces: `blocks_from_removed` / `removed_from_blocks` convert between
boundary-removal sets and contiguous partitions; `jiwer_counts` returns real JiWER
separate or contiguous counts; `replay_reversal` rescored both systems directly from
normalized tokens under the witness partition.

## How it works

1. **Normalize once, shared by both systems** (`src/werboundary/normalize.py`). JSONL
   validation, optional block grouping, and the 100-utterance per-block cap.
2. **Precompute every contiguous interval** (`scoring.py`). For all `0 <= i < j <= n`,
   compute `edits_a[i,j]` and `edits_b[i,j]` with RapidFuzz Levenshtein over normalized
   word tokens; `d(i,j) = edits_a[i,j] - edits_b[i,j]`.
3. **Exact DP over endpoints and removed-boundary counts** (`solver.py`). Removing `k`
   of the `n-1` internal boundaries leaves `n-k` contiguous blocks. For each number of
   blocks, DP finds the attainable minimum and maximum total difference and reconstructs
   witness partitions. Because total reference word count is partition-invariant, WER
   ranking is exactly integer edit-count ranking (`edits_A - edits_B`). A reversal
   requires a strict baseline winner and the opposite strict winner under the shared
   partition; exact ties are never reversals.
4. **Exhaustive validation** (`solver.py`). For small instances, enumerate all `2^(n-1)`
   masks, cross-check every block cost by direct token rescoring, and verify DP extrema
   for every `k`. All 40 generated comparisons and all 12 gold fixtures are exhaustively
   validated.
5. **Real JiWER oracle** (`scoring.py`). On all 52 comparisons, normalized sentence lists
   are passed to `jiwer.process_words` in separate mode (`wer_default`) and explicitly
   contiguous mode (`wer_contiguous` transformation); integer substitution + deletion +
   insertion counts must match our separate and fully-joined interval costs.
6. **Replay and gate** (`analysis.py`, `gatecheck.py`, `experiment.py`). Every reported
   reversal carries its removed-boundary witness, both systems are rescored under the
   same blocks for strict winner reproduction, and `check_gate.py` recomputes every
   criterion/kill condition from checked-in evidence into `reports/gate.json`.

Full protocol: [`docs/methodology.md`](docs/methodology.md).

## Prior art and limitations

- [JiWER transformations](https://jitsi.github.io/jiwer/reference/transformations/) and
  [JiWER alignment utilities](https://jitsi.github.io/jiwer/usage/) provide the real
  separate/contiguous word scoring and alignment used as the oracle here.
- [MeetEval](https://github.com/fgnt/meeteval) and
  [the MeetEval paper](https://arxiv.org/abs/2307.11394) implement several WER variants
  for meeting transcription and investigate temporal constraints/multi-speaker
  evaluation.
- [Hugging Face Evaluate WER](https://github.com/huggingface/evaluate/blob/main/metrics/wer/wer.py)
  exposes a `concatenate_texts` option. This project does not rely on option names; it
  calls JiWER's actual separate and contiguous transforms directly and checks integer
  edit counts independently.
- Segmentation sensitivity of WER is well-established prior art. The bounded contribution
  is the exact shared-partition paired-ranking solver with minimum-removal witnesses and
  exhaustive/JiWER validation. A bounded search recorded in the proposal found no
  existing equivalent paired-ranking minimum-boundary-edit solver; that is a
  bounded-search caveat, **not** a proof of novelty. Any existing exact segmentation
  sensitivity solver with equivalent witnesses would invalidate the wedge.

Limitations:

- Synthetic text-only fixtures; no audio files, ASR model outputs, model weights, paid
  APIs, secrets, public listeners or services are used. Findings are mechanism
  demonstrations, not estimates of production ASR quality or market adoption.
- Only the declared word-level normalization and word-level Levenshtein WER (including
  insertions/deletions/substitutions equally weighted) are modeled. Character-level
  metrics, ITN/verbatim policies, casing/punctuation retention, speaker attribution and
  multi-reference scoring are out of scope.
- Exact solver complexity is O(n^3) after O(n^2) interval edit-cost precomputation;
  user-facing blocks are strictly capped at 100 utterances (larger inputs rejected, not
  approximated).
- Reports are deterministic for the canonical evidence; scale timing/RSS measurements
  are machine-dependent snapshots recorded in `reports/scale.json`. CI live job reruns
  the full experiment and checks the resource thresholds and byte-identical canonical
  report, while `check_gate.py --check` verifies checked-in gate/findings freshness.

## Repository layout

- `src/werboundary/` — package: normalization/JSONL, interval costs/JiWER bridge,
  exact DP/exhaustive solver, fixtures, analysis/replay, gate check, reporting, CLI.
- `experiments/` — deterministic experiment and gate scripts (`run_experiment.py`,
  `check_gate.py`).
- `tests/` — pytest suite: offline unit tests and `live` real-tool tests.
- `reports/` — checked-in evidence (`canonical_report.json`, `scale.json`,
  `run_manifest.json`, `gate.json`, `findings.md`).
- `GATE.md` — frozen pre-registered gate; `docs/methodology.md` — full protocol;
  `examples/` — local JSONL examples.

## License

Apache-2.0. See [`LICENSE`](LICENSE).
