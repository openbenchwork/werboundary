# Findings — werboundary v0.1.0

Generated deterministically from `reports/canonical_report.json`, `reports/scale.json` and `reports/run_manifest.json` for seed `1729`. Pinned real dependencies: JiWER `4.0.0`, RapidFuzz `3.14.1`.

**Gate result: PASS** (`all_success_passed=True`, `kill_triggered=False`).

## Gate table

| Criterion | Result | Pre-registered threshold | Observed |
|---|---|---|---|
| S1 | PASS | partition_evaluations == 5120 and dp_extrema_mismatches == 0 | generated_comparisons=40, generated_utterance_counts=[8], partitions_per_comparison=128, partition_evaluations=5120, dp_extrema_mismatches=0 |
| S2 | PASS | gold_cases == 12 (4/4/4) and minimum_removal_errors == 0 | gold_cases=12, category_counts={'one_boundary': 4, 'two_boundary': 4, 'impossible': 4}, minimum_removal_errors=0 |
| S3 | PASS | jiwer_endpoint_checks == 104 and jiwer_count_mismatches == 0 | comparisons=52, jiwer_endpoint_checks=104, jiwer_count_mismatches=0 |
| S4 | PASS | witness_replay_failures == 0 and tie_misclassifications == 0 | reported_reversals=32, witness_replay_failures=0, tie_misclassifications=0 |
| S5 | PASS | scale_seconds <= 60 and peak_rss_mib < 1024 and repeat_equal == true (100 utterances, max_words_per_utterance <= 8) | utterances=100, max_words_per_utterance=8, scale_seconds=0.110857, peak_rss_mib=31.691, repeat_equal=True |

| Kill | Status | Observed |
|---|---|---|
| K1 | clear | dp_extrema_mismatches=0, exhaustive_partition_mismatches=0 |
| K2 | clear | jiwer_count_mismatches=0 |
| K3 | clear | asymmetric_partitions=0 |
| K4 | clear | witness_replay_failures=0, unwitnessed_min_reversals=0, scale_seconds=0.110857, peak_rss_mib=31.691, scale_within_limits=True |

## What the bounded experiment found

- **Shared-partition exactness:** 40 generated eight-utterance comparisons were exhaustively enumerated over all 5120 shared partitions (128 per comparison). The dynamic program reproduced the exhaustive minimum and maximum edit-count difference for every boundary-removal count with `dp_extrema_mismatches = 0`. Direct token rescoring of every block agreed with the precomputed interval costs (0 mismatches).
- **JiWER oracle:** On all 52 comparisons, separate JiWER scoring and explicitly contiguous JiWER scoring (`wer_contiguous` transformation) matched our integer edit counts across all 104 endpoint checks with `jiwer_count_mismatches = 0`. Integer substitutions + deletions + insertions were the primary oracle, not the float WER.
- **Hand-constructed gold fixtures:** 12 fixtures (one-boundary=4, two-boundary=4, impossible=4) produced minimum removals {'1': 4, '2': 4, 'None': 4} with `minimum_removal_errors = 0`.
- **Generated reversal structure:** the 40 generated comparisons had baseline winners {'A': 24, 'B': 8, 'tie': 8} and yielded 24 minimal reversals by pattern {'pattern-0': 8, 'pattern-1': 8, 'pattern-4': 8}. The design deliberately includes one-boundary and two-boundary shift cancellations, opposite-direction cases and baseline ties; the counts are synthetic mechanism demonstrations, not estimates of real ASR systems.
- **Witness replay and ties:** every one of the 32 reported reversals (8 gold + 24 generated) was replayed for both systems under the same shared partition and reproduced a strict winner different from the baseline (`witness_replay_failures = 0`, `asymmetric_partitions = 0`). Across all enumerated partitions, 528 exact edit-count ties were observed and classified as ties, never as reversals (`tie_misclassifications = 0`).
- **Scale and determinism:** the 100-utterance scale fixture (maximum 8 words per utterance) completed end-to-end in 0.1109 s with 31.69 MiB peak RSS (limits: 60 s, 1024 MiB); `min_reversal_removed = 17`. Two independent canonical report builds were byte-identical (`repeat_equal = true`, SHA-256 `bc986a1e573991110bc80217182c18c90d07dd8856ead19cc159e28df9a02ed7`).
- **Smallest witness example:** `gold-one-01` starts with baseline winner `A` (edits A=1, B=2); removing boundary/boundaries `[0]` yields edits A=1, B=0 and strict winner `B`.
- **Two-boundary witness example:** `gold-two-01` requires removing `[0, 2]` (minimum 2 boundaries) to flip baseline winner `A` to `B`.

## Scope and honest limitations

- The experiment is text-only and synthetic. It uses no audio, no ASR model weights, no paid APIs, no secrets and no public services or listeners. The fixtures demonstrate the shared-boundary ranking mechanism; they are not empirical WER measurements of real ASR systems or a benchmark of production model quality.
- WER is word-level Levenshtein edit count divided by the total reference word count. Because the total reference word count is invariant under shared concatenation partitions, ranking differences are compared as integer edit-count differences (`edits_A - edits_B`); normalized WER differs by the same sign and factor. Ties are exact edit-count ties.
- Normalization is fixed and identical for both systems: Unicode NFKC, lowercase, and maximal runs of Unicode letters/digits as tokens (underscore and punctuation are separators). JiWER receives exactly those normalized tokens; other normalization policies (casing, punctuation, contractions, Kaldi markers) are out of scope.
- Exact analysis is capped at 100 utterances per independently evaluated block; larger inputs are rejected rather than approximated. The DP is O(n^3) in utterance count after O(n^2) interval edit-cost precomputation. No approximate or heuristic search is used.
- A reported reversal is relative to the strict separate-utterance baseline winner. When the baseline is tied, no result is labelled a reversal even if some concatenated partition has a strict winner; tied partitions are never labelled reversals.
- The 100-utterance timing and peak-RSS values are real measurements from the generating run stored as a checked-in snapshot; CI reruns the full experiment and verifies the thresholds and the byte-identical deterministic canonical report. The canonical report excludes wall-clock and RSS values.

## Prior art

- [JiWER transformations](https://jitsi.github.io/jiwer/reference/transformations/) and JiWER 4.0.0 expose separate sentence scoring and the `wer_contiguous` transformation used here as the real scoring oracle; JiWER alignment utilities expose word alignments.
- [MeetEval](https://github.com/fgnt/meeteval) and its [paper](https://arxiv.org/abs/2307.11394) study WER variants and temporal constraints for meeting transcription.
- [Hugging Face Evaluate WER](https://github.com/huggingface/evaluate/blob/main/metrics/wer/wer.py) exposes a `concatenate_texts` option; this project scores JiWER's actual transformations directly rather than relying on configuration names.
- Segmentation effects on WER have substantial prior art. The bounded contribution here is an exact shared-partition solver for paired systems with minimum-removal witnesses and exhaustive/JiWER validation; the bounded search recorded in the proposal found no equivalent paired-ranking minimum-boundary-edit solver, which is a bounded-search caveat rather than a proof of novelty.
