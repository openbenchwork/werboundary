"""Comparison analysis, witness replay and the canonical evidence report."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
from typing import Any, Sequence

from werboundary.fixtures import generate_comparisons, gold_fixtures, max_words_per_utterance
from werboundary.models import Comparison
from werboundary.normalize import MAX_UTTERANCES_PER_BLOCK
from werboundary.scoring import (
    IntervalCosts,
    blocks_from_removed,
    compute_interval_costs,
    jiwer_counts,
    removed_from_blocks,
    score_blocks_direct,
)
from werboundary.solver import (
    DPResult,
    classify_partition,
    enumerate_partitions,
    solve_dp,
    winner_for_edits,
)

CANONICAL_SCHEMA = "werboundary.canonical/v1"
SCALE_SCHEMA = "werboundary.scale/v1"
MANIFEST_SCHEMA = "werboundary.manifest/v1"
EXPECTED_PINS = {"jiwer": "4.0.0", "rapidfuzz": "3.14.1"}
NORMALIZATION_SPEC = {
    "name": "nfkc_lower_alnum_v1",
    "unicode_form": "NFKC",
    "case": "lower",
    "token_pattern": r"[^\W_]+",
    "notes": "Unicode letters/digits; punctuation and underscore are separators; identical for both systems.",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def render_json(payload: Any) -> str:
    """Stable pretty JSON rendering used for checked-in evidence."""
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def render_compact_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def pinned_versions() -> dict[str, str]:
    return {
        "jiwer": importlib.metadata.version("jiwer"),
        "rapidfuzz": importlib.metadata.version("rapidfuzz"),
    }


def replay_reversal(
    reference_tokens: Sequence[tuple[str, ...]],
    hypothesis_a_tokens: Sequence[tuple[str, ...]],
    hypothesis_b_tokens: Sequence[tuple[str, ...]],
    witness: dict[str, Any],
    baseline_winner: str,
) -> dict[str, Any]:
    """Replay a reported witness under one shared partition for both systems.

    Both systems are rescored directly from normalized tokens under blocks
    derived from the same removed-boundary set.  The replay returns the winner,
    integer edits and independent partition signatures for systems A and B.
    """
    n = len(reference_tokens)
    removed = [int(boundary) for boundary in witness["removed_boundaries"]]
    blocks_a = blocks_from_removed(removed, n)
    blocks_b = blocks_from_removed(removed, n)
    signature_a = [list(block) for block in blocks_a]
    signature_b = [list(block) for block in blocks_b]
    removed_a = removed_from_blocks(blocks_a, n)
    removed_b = removed_from_blocks(blocks_b, n)

    edits_a = score_blocks_direct(reference_tokens, hypothesis_a_tokens, blocks_a)
    edits_b = score_blocks_direct(reference_tokens, hypothesis_b_tokens, blocks_b)
    difference = edits_a - edits_b
    winner = winner_for_edits(edits_a, edits_b)
    same_partition = signature_a == signature_b and removed_a == removed_b
    strict_winner_opposite = (
        baseline_winner in ("A", "B")
        and winner in ("A", "B")
        and winner != baseline_winner
        and edits_a != edits_b
    )
    witness_matches = (
        edits_a == int(witness["edits_a"])
        and edits_b == int(witness["edits_b"])
        and difference == int(witness["difference"])
        and winner == witness["winner"]
        and len(removed_a) == int(witness.get("removed_count", len(removed_a)))
    )
    replay_passed = same_partition and strict_winner_opposite and witness_matches
    return {
        "edits_a": edits_a,
        "edits_b": edits_b,
        "difference": difference,
        "winner": winner,
        "strict_winner_opposite_baseline": strict_winner_opposite,
        "same_partition": same_partition,
        "partition_signature_a": signature_a,
        "partition_signature_b": signature_b,
        "witness_matches": witness_matches,
        "passed": replay_passed,
    }


def _normalized_payload(tokens: Sequence[tuple[str, ...]]) -> list[list[str]]:
    return [list(sequence) for sequence in tokens]


def _jiwer_check(
    costs: IntervalCosts,
    *,
    contiguous: bool,
) -> dict[str, Any]:
    n = costs.n_utterances
    if contiguous:
        our_a = costs.cost_a[0][n]
        our_b = costs.cost_b[0][n]
    else:
        our_a = sum(costs.cost_a[i][i + 1] for i in range(n))
        our_b = sum(costs.cost_b[i][i + 1] for i in range(n))
    oracle_a = jiwer_counts(costs.reference_tokens, costs.hypothesis_a_tokens, contiguous=contiguous)
    oracle_b = jiwer_counts(costs.reference_tokens, costs.hypothesis_b_tokens, contiguous=contiguous)
    matches = our_a == oracle_a["edits"] and our_b == oracle_b["edits"]
    return {
        "our_edits": {"a": int(our_a), "b": int(our_b)},
        "jiwer_edits": {"a": int(oracle_a["edits"]), "b": int(oracle_b["edits"])},
        "jiwer_counts": {
            "a": {
                "substitutions": oracle_a["substitutions"],
                "deletions": oracle_a["deletions"],
                "insertions": oracle_a["insertions"],
                "wer": oracle_a["wer"],
            },
            "b": {
                "substitutions": oracle_b["substitutions"],
                "deletions": oracle_b["deletions"],
                "insertions": oracle_b["insertions"],
                "wer": oracle_b["wer"],
            },
        },
        "matches": matches,
    }


def analyze_comparison(
    comparison: Comparison,
    *,
    run_exhaustive: bool = False,
    run_jiwer: bool = False,
) -> dict[str, Any]:
    """Analyze one Comparison with DP, optional exhaustive validation and JiWER checks."""
    if len(comparison.utterances) > MAX_UTTERANCES_PER_BLOCK:
        raise ValueError(
            f"exact analysis is capped at {MAX_UTTERANCES_PER_BLOCK} utterances per evaluated block; "
            f"got {len(comparison.utterances)}"
        )
    costs = compute_interval_costs(comparison)
    n = costs.n_utterances
    dp: DPResult = solve_dp(costs)
    reference_tokens = costs.reference_tokens
    hypothesis_a_tokens = costs.hypothesis_a_tokens
    hypothesis_b_tokens = costs.hypothesis_b_tokens

    total_words = costs.total_reference_words
    entry: dict[str, Any] = {
        "id": comparison.comparison_id,
        "source": comparison.source,
        "category": comparison.category,
        "n_utterances": n,
        "utterances": [
            {
                "id": utterance.id,
                "reference": utterance.reference,
                "hypothesis_a": utterance.hypothesis_a,
                "hypothesis_b": utterance.hypothesis_b,
            }
            for utterance in comparison.utterances
        ],
        "normalized": {
            "reference": _normalized_payload(reference_tokens),
            "hypothesis_a": _normalized_payload(hypothesis_a_tokens),
            "hypothesis_b": _normalized_payload(hypothesis_b_tokens),
        },
        "total_reference_words": total_words,
        "baseline": {
            "edits_a": dp.baseline_edits_a,
            "edits_b": dp.baseline_edits_b,
            "difference": dp.baseline_difference,
            "winner": dp.baseline_winner,
            "wer_a": dp.baseline_edits_a / total_words,
            "wer_b": dp.baseline_edits_b / total_words,
        },
        "dp": {
            "per_k": dp.per_k_summary(),
            "min_reversal_removed": dp.min_reversal_removed,
            "reversal_possible": dp.reversal_possible,
        },
    }
    if comparison.expected_min_removals is not None or comparison.source == "gold":
        entry["expected_min_removals"] = comparison.expected_min_removals
        entry["expected_reversal"] = comparison.expected_reversal

    reversal: dict[str, Any] | None = None
    if dp.reversal_witness is not None:
        witness = dp.reversal_witness.to_dict()
        replay = replay_reversal(
            reference_tokens,
            hypothesis_a_tokens,
            hypothesis_b_tokens,
            witness,
            dp.baseline_winner,
        )
        reversal = {
            "baseline_winner": dp.baseline_winner,
            "target_winner": witness["winner"],
            "min_removed_boundaries": dp.min_reversal_removed,
            "witness": witness,
            "replay": replay,
        }
    entry["reversal"] = reversal

    if run_exhaustive:
        if n > 16:
            raise ValueError("exhaustive enumeration is only supported for small instances")
        exhaustive = enumerate_partitions(costs)
        exhaustive_payload: dict[str, Any] = {
            "partitions_evaluated": exhaustive.partitions_evaluated,
            "diff_by_mask": list(exhaustive.diff_by_mask),
            "per_k": [dict(item) for item in exhaustive.per_k],
            "direct_block_mismatches": exhaustive.direct_block_mismatches,
            "tie_partitions": exhaustive.tie_partitions,
            "asymmetric_partitions": exhaustive.asymmetric_partitions,
            "tie_misclassifications": exhaustive.tie_misclassifications,
        }
        entry["exhaustive"] = exhaustive_payload
    if run_jiwer:
        entry["jiwer"] = {
            "separate": _jiwer_check(costs, contiguous=False),
            "contiguous": _jiwer_check(costs, contiguous=True),
        }
    asymmetric_replay = 0
    if reversal is not None and not reversal["replay"]["same_partition"]:
        asymmetric_replay = 1
    entry["asymmetric_partitions"] = asymmetric_replay
    return entry


def build_canonical_report(seed: int = 1729, *, generated_count: int = 40) -> dict[str, Any]:
    """Build the deterministic canonical gate report from real scoring runs."""
    generated_entries = [
        analyze_comparison(comparison, run_exhaustive=True, run_jiwer=True)
        for comparison in generate_comparisons(seed=seed, count=generated_count)
    ]
    gold_entries = [
        analyze_comparison(comparison, run_exhaustive=True, run_jiwer=True)
        for comparison in gold_fixtures()
    ]
    for entry in gold_entries:
        entry["minimum_removal_match"] = (
            entry["dp"]["min_reversal_removed"] == entry["expected_min_removals"]
        )
    return {
        "schema": CANONICAL_SCHEMA,
        "seed": seed,
        "pinned_versions": pinned_versions(),
        "normalization": NORMALIZATION_SPEC,
        "max_utterances_per_block": MAX_UTTERANCES_PER_BLOCK,
        "generated_comparisons": generated_entries,
        "gold_comparisons": gold_entries,
    }


def scale_result_summary(seed: int = 1729) -> dict[str, Any]:
    """Run exact DP analysis on the 100-utterance scale fixture (no exhaustive)."""
    from werboundary.fixtures import scale_fixture

    comparison = scale_fixture(seed=seed)
    costs = compute_interval_costs(comparison)
    dp = solve_dp(costs)
    reversal: dict[str, Any] | None = None
    if dp.reversal_witness is not None:
        witness = dp.reversal_witness.to_dict()
        replay = replay_reversal(
            costs.reference_tokens,
            costs.hypothesis_a_tokens,
            costs.hypothesis_b_tokens,
            witness,
            dp.baseline_winner,
        )
        reversal = {
            "baseline_winner": dp.baseline_winner,
            "target_winner": witness["winner"],
            "min_removed_boundaries": dp.min_reversal_removed,
            "witness": witness,
            "replay": replay,
        }
    return {
        "seed": seed,
        "utterances": costs.n_utterances,
        "max_words_per_utterance": max_words_per_utterance(comparison),
        "total_reference_words": costs.total_reference_words,
        "baseline": {
            "edits_a": dp.baseline_edits_a,
            "edits_b": dp.baseline_edits_b,
            "difference": dp.baseline_difference,
            "winner": dp.baseline_winner,
        },
        "per_k": dp.per_k_summary(),
        "min_reversal_removed": dp.min_reversal_removed,
        "reversal_possible": dp.reversal_possible,
        "reversal": reversal,
    }


def digest_payload(payload: Any) -> str:
    return hashlib.sha256(render_compact_json(payload).encode("utf-8")).hexdigest()


__all__ = [
    "CANONICAL_SCHEMA",
    "EXPECTED_PINS",
    "MANIFEST_SCHEMA",
    "NORMALIZATION_SPEC",
    "SCALE_SCHEMA",
    "analyze_comparison",
    "build_canonical_report",
    "classify_partition",
    "digest_payload",
    "pinned_versions",
    "render_compact_json",
    "render_json",
    "replay_reversal",
    "scale_result_summary",
    "sha256_bytes",
]
