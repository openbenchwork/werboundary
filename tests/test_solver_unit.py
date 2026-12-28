from __future__ import annotations

import pytest

from werboundary.scoring import (
    IntervalCosts,
    blocks_from_removed,
    removed_from_blocks,
    score_partition_from_costs,
)
from werboundary.solver import (
    classify_partition,
    enumerate_partitions,
    solve_dp,
    winner_for_difference,
    winner_for_edits,
)


def _costs_from_matrices(cost_a: list[list[int]], cost_b: list[list[int]]) -> IntervalCosts:
    n = len(cost_a)
    tokens: tuple[tuple[str, ...], ...] = tuple(("w",) for _ in range(n))
    return IntervalCosts(
        n_utterances=n,
        reference_tokens=tokens,
        hypothesis_a_tokens=tokens,
        hypothesis_b_tokens=tokens,
        cost_a=tuple(tuple(row) for row in cost_a),
        cost_b=tuple(tuple(row) for row in cost_b),
        total_reference_words=n,
    )


def _proposal_example_costs() -> IntervalCosts:
    # go home | now   vs   go there | now  (A),   go | home now (B)
    # Interval edit costs (A): [0,1)=1, [1,2)=0, [0,2)=1
    # Interval edit costs (B): [0,1)=1, [1,2)=1, [0,2)=0
    cost_a = [[0, 1, 1], [0, 0, 0]]
    cost_b = [[0, 1, 0], [0, 0, 1]]
    return _costs_from_matrices(cost_a, cost_b)


def test_dp_solves_proposal_one_boundary_reversal() -> None:
    costs = _proposal_example_costs()
    result = solve_dp(costs)
    assert result.baseline_edits_a == 1
    assert result.baseline_edits_b == 2
    assert result.baseline_winner == "A"
    assert result.min_reversal_removed == 1
    assert result.reversal_possible
    witness = result.reversal_witness
    assert witness is not None
    assert witness.removed_boundaries == (0,)
    assert witness.blocks == ((0, 2),)
    assert witness.edits_a == 1
    assert witness.edits_b == 0
    assert witness.winner == "B"
    assert [(item.k, item.min_diff, item.max_diff) for item in result.per_k] == [
        (0, -1, -1),
        (1, 1, 1),
    ]


def test_winner_and_partition_classification_never_labels_ties_as_reversals() -> None:
    assert winner_for_edits(1, 2) == "A"
    assert winner_for_edits(2, 1) == "B"
    assert winner_for_edits(2, 2) == "tie"
    assert winner_for_difference(-2) == "A"
    assert winner_for_difference(0) == "tie"
    assert winner_for_difference(3) == "B"
    assert classify_partition(0, "A") == "tie"
    assert classify_partition(0, "B") == "tie"
    assert classify_partition(0, "tie") == "tie"
    assert classify_partition(1, "A") == "reversal"
    assert classify_partition(-1, "B") == "reversal"
    assert classify_partition(1, "B") == "baseline"
    assert classify_partition(-1, "A") == "baseline"
    assert classify_partition(2, "tie") == "no_baseline_winner"


def test_blocks_and_removed_boundaries_roundtrip_for_all_subsets() -> None:
    n = 5
    for mask in range(1 << (n - 1)):
        removed = tuple(boundary for boundary in range(n - 1) if (mask >> boundary) & 1)
        blocks = blocks_from_removed(removed, n)
        assert len(blocks) == n - len(removed)
        assert removed_from_blocks(blocks, n) == removed
        assert blocks[0][0] == 0
        assert blocks[-1][1] == n
        for previous, current in zip(blocks, blocks[1:], strict=False):
            assert previous[1] == current[0]
    with pytest.raises(ValueError, match="boundary indices"):
        blocks_from_removed((4,), 5)
    with pytest.raises(ValueError, match="blocks do not cover all utterances"):
        removed_from_blocks(((0, 2),), 3)


def test_dp_baseline_tie_never_reports_reversal() -> None:
    cost_a = [[0, 1, 2], [0, 0, 1]]
    cost_b = [[0, 1, 2], [0, 0, 1]]
    result = solve_dp(_costs_from_matrices(cost_a, cost_b))
    assert result.baseline_winner == "tie"
    assert result.min_reversal_removed is None
    assert result.reversal_witness is None
    assert not result.reversal_possible
    assert all(item.min_diff == 0 and item.max_diff == 0 for item in result.per_k)


def test_dp_impossible_reversal_and_witness_cost_sum() -> None:
    n = 3
    cost_a = [[0] * (n + 1) for _ in range(n)]
    cost_b = [[0] * (n + 1) for _ in range(n)]
    for start in range(n):
        for end in range(start + 1, n + 1):
            cost_a[start][end] = 2 * (end - start)
            cost_b[start][end] = 0
    costs = _costs_from_matrices(cost_a, cost_b)
    result = solve_dp(costs)
    assert result.baseline_edits_a == 6
    assert result.baseline_edits_b == 0
    assert result.baseline_winner == "B"
    assert result.min_reversal_removed is None
    assert not result.reversal_possible
    for item in result.per_k:
        blocks = item.min_witness.blocks
        assert score_partition_from_costs(costs, blocks)[0] == 6
        assert item.min_witness.difference == 6


def test_exhaustive_catches_direct_scoring_on_synthetic_tokens() -> None:
    # Real token strings are needed for the exhaustive direct block rescoring check.
    from werboundary.scoring import interval_costs_from_tokens

    costs = interval_costs_from_tokens(
        [("go", "home"), ("now",)],
        [("go", "there"), ("now",)],
        [("go",), ("home", "now")],
    )
    exhaustive = enumerate_partitions(costs)
    assert exhaustive.partitions_evaluated == 2
    assert exhaustive.direct_block_mismatches == 0
    assert exhaustive.asymmetric_partitions == 0
    assert exhaustive.tie_misclassifications == 0
    assert exhaustive.min_reversal_removed == 1
    assert exhaustive.per_k[0]["min_diff"] == exhaustive.per_k[0]["max_diff"] == -1
    assert exhaustive.per_k[1]["min_diff"] == exhaustive.per_k[1]["max_diff"] == 1
