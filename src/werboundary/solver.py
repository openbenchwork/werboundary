"""Exact DP solver over interval endpoints and removed-boundary counts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from werboundary.scoring import (
    IntervalCosts,
    blocks_from_removed,
    removed_from_blocks,
    score_blocks_direct,
    score_partition_from_costs,
)


def winner_for_edits(edits_a: int, edits_b: int) -> str:
    """Lower total edit count wins; equal counts are a tie."""
    if edits_a < edits_b:
        return "A"
    if edits_b < edits_a:
        return "B"
    return "tie"


def winner_for_difference(difference: int) -> str:
    """Difference is edits_A - edits_B: negative favors A, positive favors B."""
    if difference < 0:
        return "A"
    if difference > 0:
        return "B"
    return "tie"


def classify_partition(difference: int, baseline_winner: str) -> str:
    """Classify a partition difference relative to the strict baseline winner.

    A reversal requires a strict baseline winner and the opposite strict winner
    under the new shared partition.  Exact ties are always classified as ties
    and can never be classified as reversals.
    """
    if difference == 0:
        return "tie"
    partition_winner = winner_for_difference(difference)
    if baseline_winner == "tie":
        return "no_baseline_winner"
    if partition_winner != baseline_winner:
        return "reversal"
    return "baseline"


@dataclass(frozen=True)
class Witness:
    """A concrete shared partition attaining an edit-count difference."""

    removed_boundaries: tuple[int, ...]
    blocks: tuple[tuple[int, int], ...]
    edits_a: int
    edits_b: int
    difference: int
    winner: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "removed_boundaries": list(self.removed_boundaries),
            "blocks": [list(block) for block in self.blocks],
            "removed_count": len(self.removed_boundaries),
            "edits_a": self.edits_a,
            "edits_b": self.edits_b,
            "difference": self.difference,
            "winner": self.winner,
        }


@dataclass(frozen=True)
class KExtrema:
    """Attainable minimum and maximum edit difference for one removed count k."""

    k: int
    blocks_count: int
    min_diff: int
    max_diff: int
    min_witness: Witness
    max_witness: Witness

    def summary_dict(self) -> dict[str, int]:
        return {
            "k": self.k,
            "blocks": self.blocks_count,
            "min_diff": self.min_diff,
            "max_diff": self.max_diff,
        }


@dataclass(frozen=True)
class DPResult:
    """Baseline scores, per-k extrema and minimum-removal reversal witness."""

    baseline_edits_a: int
    baseline_edits_b: int
    baseline_difference: int
    baseline_winner: str
    per_k: tuple[KExtrema, ...]
    min_reversal_removed: int | None
    reversal_witness: Witness | None
    reversal_possible: bool

    def per_k_summary(self) -> list[dict[str, int]]:
        return [entry.summary_dict() for entry in self.per_k]


def _witness_for_blocks(costs: IntervalCosts, blocks: Sequence[tuple[int, int]]) -> Witness:
    edits_a, edits_b = score_partition_from_costs(costs, blocks)
    difference = edits_a - edits_b
    removed = removed_from_blocks(blocks, costs.n_utterances)
    return Witness(
        removed_boundaries=removed,
        blocks=tuple(blocks),
        edits_a=edits_a,
        edits_b=edits_b,
        difference=difference,
        winner=winner_for_difference(difference),
    )


def solve_dp(costs: IntervalCosts) -> DPResult:
    """Find min/max error difference for every k removed boundaries via DP.

    DP state is (blocks, endpoint): partition the prefix [0, endpoint) into
    exactly ``blocks`` contiguous blocks.  Removing k boundaries leaves
    n - k blocks, so each removed-boundary count has an exact min/max.
    """
    n = costs.n_utterances
    separate_blocks = tuple((i, i + 1) for i in range(n))
    baseline = _witness_for_blocks(costs, separate_blocks)
    diff = costs.diff

    inf = 10**18
    min_val = [[inf] * (n + 1) for _ in range(n + 1)]
    max_val = [[-inf] * (n + 1) for _ in range(n + 1)]
    min_prev = [[-1] * (n + 1) for _ in range(n + 1)]
    max_prev = [[-1] * (n + 1) for _ in range(n + 1)]
    min_val[0][0] = 0
    max_val[0][0] = 0

    for blocks in range(1, n + 1):
        for end in range(blocks, n + 1):
            best_min = inf
            best_max = -inf
            best_min_i = -1
            best_max_i = -1
            for prev_end in range(blocks - 1, end):
                if min_val[blocks - 1][prev_end] == inf:
                    continue
                edge = diff[prev_end][end]
                cand_min = min_val[blocks - 1][prev_end] + edge
                if cand_min < best_min:
                    best_min = cand_min
                    best_min_i = prev_end
                cand_max = max_val[blocks - 1][prev_end] + edge
                if cand_max > best_max:
                    best_max = cand_max
                    best_max_i = prev_end
            min_val[blocks][end] = best_min
            max_val[blocks][end] = best_max
            min_prev[blocks][end] = best_min_i
            max_prev[blocks][end] = best_max_i

    def reconstruct(prev_table: list[list[int]], blocks: int, end: int) -> tuple[tuple[int, int], ...]:
        chunks: list[tuple[int, int]] = []
        current_end = end
        current_blocks = blocks
        while current_blocks > 0:
            previous_end = prev_table[current_blocks][current_end]
            if previous_end < 0:
                raise RuntimeError("DP reconstruction failed: missing predecessor")
            chunks.append((previous_end, current_end))
            current_end = previous_end
            current_blocks -= 1
        if current_end != 0:
            raise RuntimeError("DP reconstruction failed: did not reach start")
        chunks.reverse()
        return tuple(chunks)

    per_k: list[KExtrema] = []
    for k in range(n):
        blocks = n - k
        min_difference = int(min_val[blocks][n])
        max_difference = int(max_val[blocks][n])
        min_blocks = reconstruct(min_prev, blocks, n)
        max_blocks = reconstruct(max_prev, blocks, n)
        min_witness = _witness_for_blocks(costs, min_blocks)
        max_witness = _witness_for_blocks(costs, max_blocks)
        if min_witness.difference != min_difference or max_witness.difference != max_difference:
            raise RuntimeError(
                f"DP witness mismatch for k={k}: min {min_witness.difference} vs {min_difference}, "
                f"max {max_witness.difference} vs {max_difference}"
            )
        if len(min_witness.removed_boundaries) != k or len(max_witness.removed_boundaries) != k:
            raise RuntimeError(f"DP witness removed-boundary count mismatch for k={k}")
        per_k.append(
            KExtrema(
                k=k,
                blocks_count=blocks,
                min_diff=min_difference,
                max_diff=max_difference,
                min_witness=min_witness,
                max_witness=max_witness,
            )
        )

    min_reversal_removed: int | None = None
    reversal_witness: Witness | None = None
    if baseline.winner == "A":
        for extrema in per_k:
            if extrema.max_diff > 0:
                min_reversal_removed = extrema.k
                reversal_witness = extrema.max_witness
                break
    elif baseline.winner == "B":
        for extrema in per_k:
            if extrema.min_diff < 0:
                min_reversal_removed = extrema.k
                reversal_witness = extrema.min_witness
                break

    return DPResult(
        baseline_edits_a=baseline.edits_a,
        baseline_edits_b=baseline.edits_b,
        baseline_difference=baseline.difference,
        baseline_winner=baseline.winner,
        per_k=tuple(per_k),
        min_reversal_removed=min_reversal_removed,
        reversal_witness=reversal_witness,
        reversal_possible=reversal_witness is not None,
    )


@dataclass(frozen=True)
class ExhaustiveResult:
    """Complete shared-partition enumeration for a small comparison."""

    n_utterances: int
    partitions_evaluated: int
    per_k: tuple[dict[str, Any], ...]
    diff_by_mask: tuple[int, ...]
    direct_block_mismatches: int
    tie_misclassifications: int
    asymmetric_partitions: int
    tie_partitions: int
    min_reversal_removed: int | None


def enumerate_partitions(costs: IntervalCosts) -> ExhaustiveResult:
    """Enumerate every shared partition by mask and verify against precomputed costs.

    Mask bit b denotes that boundary b (between utterances b and b+1) is removed.
    Each partition is scored for both systems on the same blocks; every block
    cost from the interval matrix is cross-checked by direct token rescoring.
    """
    n = costs.n_utterances
    total_masks = 1 << (n - 1)
    stats: dict[int, dict[str, Any]] = {
        k: {"min_diff": None, "max_diff": None, "partition_count": 0, "tie_count": 0}
        for k in range(n)
    }
    diffs: list[int] = []
    direct_block_mismatches = 0
    tie_misclassifications = 0
    asymmetric_partitions = 0
    tie_partitions = 0

    baseline_diff = (
        sum(costs.cost_a[i][i + 1] for i in range(n))
        - sum(costs.cost_b[i][i + 1] for i in range(n))
    )
    baseline_winner = winner_for_difference(baseline_diff)

    for mask in range(total_masks):
        removed = tuple(boundary for boundary in range(n - 1) if (mask >> boundary) & 1)
        blocks_a = blocks_from_removed(removed, n)
        blocks_b = blocks_from_removed(removed, n)
        if blocks_a != blocks_b:
            asymmetric_partitions += 1
        blocks = blocks_a
        edits_a = sum(costs.cost_a[start][end] for start, end in blocks)
        edits_b = sum(costs.cost_b[start][end] for start, end in blocks)
        direct_a = score_blocks_direct(costs.reference_tokens, costs.hypothesis_a_tokens, blocks)
        direct_b = score_blocks_direct(costs.reference_tokens, costs.hypothesis_b_tokens, blocks)
        if direct_a != edits_a:
            direct_block_mismatches += 1
        if direct_b != edits_b:
            direct_block_mismatches += 1
        difference = edits_a - edits_b
        diffs.append(difference)
        k = len(removed)
        entry = stats[k]
        entry["partition_count"] += 1
        if entry["min_diff"] is None or difference < entry["min_diff"]:
            entry["min_diff"] = difference
        if entry["max_diff"] is None or difference > entry["max_diff"]:
            entry["max_diff"] = difference
        if difference == 0:
            entry["tie_count"] += 1
            tie_partitions += 1
        if difference == 0 and classify_partition(difference, baseline_winner) == "reversal":
            tie_misclassifications += 1

    per_k = tuple(
        {
            "k": k,
            "blocks": n - k,
            "partition_count": stats[k]["partition_count"],
            "min_diff": stats[k]["min_diff"],
            "max_diff": stats[k]["max_diff"],
            "tie_count": stats[k]["tie_count"],
        }
        for k in range(n)
    )
    min_reversal_removed: int | None = None
    if baseline_winner == "A":
        for entry in per_k:
            if entry["max_diff"] > 0:
                min_reversal_removed = int(entry["k"])
                break
    elif baseline_winner == "B":
        for entry in per_k:
            if entry["min_diff"] < 0:
                min_reversal_removed = int(entry["k"])
                break
    return ExhaustiveResult(
        n_utterances=n,
        partitions_evaluated=total_masks,
        per_k=per_k,
        diff_by_mask=tuple(diffs),
        direct_block_mismatches=direct_block_mismatches,
        tie_misclassifications=tie_misclassifications,
        asymmetric_partitions=asymmetric_partitions,
        tie_partitions=tie_partitions,
        min_reversal_removed=min_reversal_removed,
    )
