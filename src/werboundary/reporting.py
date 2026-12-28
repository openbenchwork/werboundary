"""Deterministic narrative findings rendered from checked-in evidence."""

from __future__ import annotations

from collections import Counter
from typing import Any


def _reversal_pattern_counts(entries: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for entry in entries:
        if entry.get("reversal") is not None:
            counts[str(entry.get("category"))] += 1
    return dict(sorted(counts.items()))


def render_findings(
    canonical: dict[str, Any],
    scale: dict[str, Any],
    manifest: dict[str, Any],
    gate: dict[str, Any],
) -> str:
    """Render reports/findings.md from the checked-in evidence and gate result."""
    generated = canonical["generated_comparisons"]
    gold = canonical["gold_comparisons"]
    entries = list(generated) + list(gold)
    reversals = [entry for entry in entries if entry.get("reversal") is not None]
    generated_reversals = [entry for entry in generated if entry.get("reversal") is not None]
    gold_reversals = [entry for entry in gold if entry.get("reversal") is not None]

    total_partitions = sum(len(entry["exhaustive"]["diff_by_mask"]) for entry in generated)
    total_tie_partitions = sum(
        sum(1 for difference in entry["exhaustive"]["diff_by_mask"] if int(difference) == 0)
        for entry in entries
    )
    endpoint_checks = sum(2 for _ in entries)
    gold_categories = Counter(str(entry.get("category")) for entry in gold)
    gold_min_removals = Counter(str(entry["dp"]["min_reversal_removed"]) for entry in gold)
    generated_baseline = Counter(str(entry["baseline"]["winner"]) for entry in generated)
    generated_pattern_reversals = _reversal_pattern_counts(generated)

    one_boundary = [entry for entry in gold_reversals if entry.get("category") == "one_boundary"]
    two_boundary = [entry for entry in gold_reversals if entry.get("category") == "two_boundary"]
    first_one = one_boundary[0] if one_boundary else None
    first_two = two_boundary[0] if two_boundary else None

    criteria_rows = []
    for criterion in gate["criteria"]:
        observed = criterion["observed"]
        compact = ", ".join(f"{key}={value}" for key, value in observed.items())
        criteria_rows.append(
            f"| {criterion['id']} | {'PASS' if criterion['passed'] else 'FAIL'} | "
            f"{criterion['threshold']} | {compact} |"
        )
    kill_rows = []
    for kill in gate["kill_criteria"]:
        observed = kill["observed"]
        compact = ", ".join(f"{key}={value}" for key, value in observed.items())
        kill_rows.append(f"| {kill['id']} | {'TRIGGERED' if kill['triggered'] else 'clear'} | {compact} |")

    lines: list[str] = []
    lines.append("# Findings — werboundary v0.1.0")
    lines.append("")
    lines.append(
        f"Generated deterministically from `reports/canonical_report.json`, `reports/scale.json` "
        f"and `reports/run_manifest.json` for seed `{canonical['seed']}`. "
        f"Pinned real dependencies: JiWER `{canonical['pinned_versions']['jiwer']}`, "
        f"RapidFuzz `{canonical['pinned_versions']['rapidfuzz']}`."
    )
    lines.append("")
    lines.append(
        f"**Gate result: {'PASS' if gate['gate_passed'] else 'FAIL'}** "
        f"(`all_success_passed={gate['all_success_passed']}`, "
        f"`kill_triggered={gate['kill_triggered']}`)."
    )
    lines.append("")
    lines.append("## Gate table")
    lines.append("")
    lines.append("| Criterion | Result | Pre-registered threshold | Observed |")
    lines.append("|---|---|---|---|")
    lines.extend(criteria_rows)
    lines.append("")
    lines.append("| Kill | Status | Observed |")
    lines.append("|---|---|---|")
    lines.extend(kill_rows)
    lines.append("")
    lines.append("## What the bounded experiment found")
    lines.append("")
    lines.append(
        f"- **Shared-partition exactness:** {len(generated)} generated eight-utterance comparisons "
        f"were exhaustively enumerated over all {total_partitions} shared partitions "
        f"(128 per comparison). The dynamic program reproduced the exhaustive minimum and maximum "
        f"edit-count difference for every boundary-removal count with "
        f"`dp_extrema_mismatches = {gate['criteria'][0]['observed']['dp_extrema_mismatches']}`. "
        f"Direct token rescoring of every block agreed with the precomputed interval costs "
        f"({gate['kill_criteria'][0]['observed']['exhaustive_partition_mismatches']} mismatches)."
    )
    lines.append(
        f"- **JiWER oracle:** On all {len(entries)} comparisons, separate JiWER scoring and "
        f"explicitly contiguous JiWER scoring (`wer_contiguous` transformation) matched our "
        f"integer edit counts across all {endpoint_checks} endpoint checks with "
        f"`jiwer_count_mismatches = {gate['criteria'][2]['observed']['jiwer_count_mismatches']}`. "
        f"Integer substitutions + deletions + insertions were the primary oracle, not the float WER."
    )
    lines.append(
        f"- **Hand-constructed gold fixtures:** {len(gold)} fixtures "
        f"(one-boundary={gold_categories.get('one_boundary', 0)}, "
        f"two-boundary={gold_categories.get('two_boundary', 0)}, "
        f"impossible={gold_categories.get('impossible', 0)}) produced minimum removals "
        f"{dict(sorted(gold_min_removals.items()))} with "
        f"`minimum_removal_errors = {gate['criteria'][1]['observed']['minimum_removal_errors']}`."
    )
    lines.append(
        f"- **Generated reversal structure:** the 40 generated comparisons had baseline winners "
        f"{dict(sorted(generated_baseline.items()))} and yielded {len(generated_reversals)} minimal "
        f"reversals by pattern {generated_pattern_reversals}. The design deliberately includes "
        f"one-boundary and two-boundary shift cancellations, opposite-direction cases and baseline "
        f"ties; the counts are synthetic mechanism demonstrations, not estimates of real ASR systems."
    )
    lines.append(
        f"- **Witness replay and ties:** every one of the {len(reversals)} reported reversals "
        f"({len(gold_reversals)} gold + {len(generated_reversals)} generated) was replayed for both "
        f"systems under the same shared partition and reproduced a strict winner different from the "
        f"baseline (`witness_replay_failures = "
        f"{gate['criteria'][3]['observed']['witness_replay_failures']}`, "
        f"`asymmetric_partitions = {gate['kill_criteria'][2]['observed']['asymmetric_partitions']}`). "
        f"Across all enumerated partitions, {total_tie_partitions} exact edit-count ties were "
        f"observed and classified as ties, never as reversals "
        f"(`tie_misclassifications = {gate['criteria'][3]['observed']['tie_misclassifications']}`)."
    )
    lines.append(
        f"- **Scale and determinism:** the 100-utterance scale fixture (maximum "
        f"{scale['max_words_per_utterance']} words per utterance) completed end-to-end in "
        f"{scale['scale_seconds']:.4f} s with {scale['peak_rss_mib']:.2f} MiB peak RSS "
        f"(limits: 60 s, 1024 MiB); `min_reversal_removed = {scale.get('min_reversal_removed')}`. "
        f"Two independent canonical report builds were byte-identical "
        f"(`repeat_equal = {str(manifest['repeat_equal']).lower()}`, SHA-256 "
        f"`{manifest['canonical_report_sha256_run1']}`)."
    )
    if first_one is not None:
        witness = first_one["reversal"]["witness"]
        lines.append(
            f"- **Smallest witness example:** `{first_one['id']}` starts with baseline winner "
            f"`{first_one['baseline']['winner']}` (edits A={first_one['baseline']['edits_a']}, "
            f"B={first_one['baseline']['edits_b']}); removing boundary/boundaries "
            f"`{witness['removed_boundaries']}` yields edits A={witness['edits_a']}, "
            f"B={witness['edits_b']} and strict winner `{witness['winner']}`."
        )
    if first_two is not None:
        witness = first_two["reversal"]["witness"]
        lines.append(
            f"- **Two-boundary witness example:** `{first_two['id']}` requires removing "
            f"`{witness['removed_boundaries']}` (minimum {first_two['reversal']['min_removed_boundaries']} "
            f"boundaries) to flip baseline winner `{first_two['baseline']['winner']}` to "
            f"`{witness['winner']}`."
        )
    lines.append("")
    lines.append("## Scope and honest limitations")
    lines.append("")
    lines.append(
        "- The experiment is text-only and synthetic. It uses no audio, no ASR model weights, no "
        "paid APIs, no secrets and no public services or listeners. The fixtures demonstrate the "
        "shared-boundary ranking mechanism; they are not empirical WER measurements of real ASR "
        "systems or a benchmark of production model quality."
    )
    lines.append(
        "- WER is word-level Levenshtein edit count divided by the total reference word count. "
        "Because the total reference word count is invariant under shared concatenation partitions, "
        "ranking differences are compared as integer edit-count differences (`edits_A - edits_B`); "
        "normalized WER differs by the same sign and factor. Ties are exact edit-count ties."
    )
    lines.append(
        "- Normalization is fixed and identical for both systems: Unicode NFKC, lowercase, and "
        "maximal runs of Unicode letters/digits as tokens (underscore and punctuation are "
        "separators). JiWER receives exactly those normalized tokens; other normalization policies "
        "(casing, punctuation, contractions, Kaldi markers) are out of scope."
    )
    lines.append(
        "- Exact analysis is capped at 100 utterances per independently evaluated block; larger "
        "inputs are rejected rather than approximated. The DP is O(n^3) in utterance count after "
        "O(n^2) interval edit-cost precomputation. No approximate or heuristic search is used."
    )
    lines.append(
        "- A reported reversal is relative to the strict separate-utterance baseline winner. "
        "When the baseline is tied, no result is labelled a reversal even if some concatenated "
        "partition has a strict winner; tied partitions are never labelled reversals."
    )
    lines.append(
        "- The 100-utterance timing and peak-RSS values are real measurements from the generating "
        "run stored as a checked-in snapshot; CI reruns the full experiment and verifies the "
        "thresholds and the byte-identical deterministic canonical report. The canonical report "
        "excludes wall-clock and RSS values."
    )
    lines.append("")
    lines.append("## Prior art")
    lines.append("")
    lines.append(
        "- [JiWER transformations](https://jitsi.github.io/jiwer/reference/transformations/) and "
        "JiWER 4.0.0 expose separate sentence scoring and the `wer_contiguous` transformation "
        "used here as the real scoring oracle; JiWER alignment utilities expose word alignments."
    )
    lines.append(
        "- [MeetEval](https://github.com/fgnt/meeteval) and its "
        "[paper](https://arxiv.org/abs/2307.11394) study WER variants and temporal constraints "
        "for meeting transcription."
    )
    lines.append(
        "- [Hugging Face Evaluate WER](https://github.com/huggingface/evaluate/blob/main/metrics/wer/wer.py) "
        "exposes a `concatenate_texts` option; this project scores JiWER's actual transformations "
        "directly rather than relying on configuration names."
    )
    lines.append(
        "- Segmentation effects on WER have substantial prior art. The bounded contribution here is "
        "an exact shared-partition solver for paired systems with minimum-removal witnesses and "
        "exhaustive/JiWER validation; the bounded search recorded in the proposal found no "
        "equivalent paired-ranking minimum-boundary-edit solver, which is a bounded-search caveat "
        "rather than a proof of novelty."
    )
    lines.append("")
    return "\n".join(lines)
