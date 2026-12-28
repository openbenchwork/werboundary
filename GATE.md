# werboundary — pre-registered gate

Copied verbatim from `proposals/batch-19-selected.md` §4 (werboundary) before
implementation. Thresholds are frozen and never weakened. All criteria are
locally decidable from real runs of the pinned tools and checked-in generated
reports under `reports/` (scratch artifacts stay in ignored `.runtime/`). No
success or kill criterion depends on external humans, maintainer acceptance,
upstream PRs/issues, stars, downloads, or third-party adoption.

## Bounded MVP scope

- Pin `jiwer==4.0.0`, `rapidfuzz==3.14.1`.
- Accept local JSONL containing utterance ID, reference, hypothesis A and
  hypothesis B.
- Use identical normalization and segmentation choices for both systems.
- Precompute edit costs for every contiguous utterance interval.
- Use dynamic programming over interval endpoints and removed-boundary counts
  to find the attainable minimum and maximum error difference.
- Validate small instances by exhaustive partition enumeration.
- Limit user-facing exact analysis to 100 utterances per independently
  evaluated block.
- Text-only computation: no audio files, ASR models, model weights, paid APIs,
  secrets, public listeners, or services. CPU-only and offline at runtime.

## Exact check commands

Run from the project root with the pinned locked environment:

```bash
uv sync --locked
uv run python experiments/run_experiment.py --seed 1729
uv run python experiments/check_gate.py
uv run pytest
```

The pre-registered gate command is:

```bash
python -m werboundary gate --seed 1729 --report gate.json
```

`experiments/check_gate.py` recomputes the gate from checked-in reports and
writes `reports/gate.json`. It fails closed if evidence is missing, malformed,
tampered, or stale.

## Success criteria

| ID | Criterion (threshold, frozen) | Automated evidence | Check command |
|---|---|---|---|
| S1 | On 40 generated eight-utterance comparisons, evaluate all 128 shared partitions per comparison and reproduce the exhaustive minimum and maximum error difference for every boundary-removal count. | `partition_evaluations == 5120`, `dp_extrema_mismatches == 0` | `uv run python experiments/check_gate.py` |
| S2 | Solve 12 hand-constructed fixtures comprising four one-boundary reversals, four two-boundary reversals and four impossible reversals. | `gold_cases == 12`, `minimum_removal_errors == 0` | `uv run python experiments/check_gate.py` |
| S3 | Match JiWER's separate and explicitly contiguous scoring on all 52 comparisons, using integer edit counts as the primary oracle. | `jiwer_endpoint_checks == 104`, `jiwer_count_mismatches == 0` | `uv run python experiments/check_gate.py` |
| S4 | Replay every reported reversal under the same partition for both systems and reproduce its strict winner. No tied result may be classified as a reversal. | `witness_replay_failures == 0`, `tie_misclassifications == 0` | `uv run python experiments/check_gate.py` |
| S5 | Complete a 100-utterance fixture with at most eight words per utterance in 60 seconds and below 1 GiB peak RSS. Repeat the canonical report identically. | `scale_seconds <= 60`, `peak_rss_mib < 1024`, `repeat_equal == true` | `uv run python experiments/check_gate.py` |

## Kill criteria

- **K1:** Kill on any disagreement with exhaustive enumeration
  (`dp_extrema_mismatches > 0` or `exhaustive_partition_mismatches > 0`).
- **K2:** Kill on any disagreement with the JiWER endpoint checks
  (`jiwer_count_mismatches > 0`).
- **K3:** Kill if a claimed reversal requires different segmentation for the
  two systems, measured by `asymmetric_partitions > 0`.
- **K4:** Kill if the implementation fails to produce a replayable
  minimum-removal witness or misses either bounded resource target
  (`witness_replay_failures > 0` or `unwitnessed_min_reversals > 0` or
  `scale_seconds > 60` or `peak_rss_mib >= 1024`).

## Gate decision rule

`gate_passed` is true only if all of S1–S5 pass and no kill criterion triggers.
If `gate_passed` is false or any kill criterion triggers: do NOT create or push
a public repo, do NOT tag, and do NOT release. The project is recorded as
failed/killed.

## Post-release distribution (not a gate criterion)

Stars, downloads, external adoption, upstream issues/PRs, or maintainer
responses are explicitly outside this gate and do not count toward it.
