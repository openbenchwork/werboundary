"""Real word-level edit costs, interval precomputation and JiWER oracle calls."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import jiwer
from rapidfuzz.distance import Levenshtein

from werboundary.models import Comparison
from werboundary.normalize import normalize_tokens

TokenSeq = tuple[str, ...]


@dataclass(frozen=True)
class IntervalCosts:
    """Edit costs and edit-count differences for every contiguous interval [i, j)."""

    n_utterances: int
    reference_tokens: tuple[TokenSeq, ...]
    hypothesis_a_tokens: tuple[TokenSeq, ...]
    hypothesis_b_tokens: tuple[TokenSeq, ...]
    cost_a: tuple[tuple[int, ...], ...]
    cost_b: tuple[tuple[int, ...], ...]
    total_reference_words: int

    @property
    def diff(self) -> tuple[tuple[int, ...], ...]:
        return tuple(
            tuple(self.cost_a[i][j] - self.cost_b[i][j] for j in range(self.n_utterances + 1))
            for i in range(self.n_utterances)
        )


def token_edit_distance(reference: Sequence[str], hypothesis: Sequence[str]) -> int:
    """Integer Levenshtein distance on normalized word tokens using RapidFuzz."""
    return int(Levenshtein.distance(reference, hypothesis))


def interval_costs_from_tokens(
    reference_tokens: Sequence[TokenSeq],
    hypothesis_a_tokens: Sequence[TokenSeq],
    hypothesis_b_tokens: Sequence[TokenSeq],
) -> IntervalCosts:
    """Precompute edit counts for every contiguous interval of utterances."""
    n = len(reference_tokens)
    if not (n == len(hypothesis_a_tokens) == len(hypothesis_b_tokens)):
        raise ValueError("reference and hypothesis token sequences must have the same length")
    if n == 0:
        raise ValueError("at least one utterance is required")
    total_reference_words = sum(len(tokens) for tokens in reference_tokens)
    if total_reference_words == 0:
        raise ValueError("comparison must contain at least one reference word")

    cost_a = [[0] * (n + 1) for _ in range(n)]
    cost_b = [[0] * (n + 1) for _ in range(n)]
    for start in range(n):
        reference_flat: list[str] = []
        a_flat: list[str] = []
        b_flat: list[str] = []
        for end in range(start + 1, n + 1):
            reference_flat.extend(reference_tokens[end - 1])
            a_flat.extend(hypothesis_a_tokens[end - 1])
            b_flat.extend(hypothesis_b_tokens[end - 1])
            cost_a[start][end] = token_edit_distance(reference_flat, a_flat)
            cost_b[start][end] = token_edit_distance(reference_flat, b_flat)
    return IntervalCosts(
        n_utterances=n,
        reference_tokens=tuple(reference_tokens),
        hypothesis_a_tokens=tuple(hypothesis_a_tokens),
        hypothesis_b_tokens=tuple(hypothesis_b_tokens),
        cost_a=tuple(tuple(row) for row in cost_a),
        cost_b=tuple(tuple(row) for row in cost_b),
        total_reference_words=total_reference_words,
    )


def comparison_tokens(comparison: Comparison) -> tuple[list[TokenSeq], list[TokenSeq], list[TokenSeq]]:
    """Normalize all utterances of a Comparison identically for both systems."""
    references = [normalize_tokens(utterance.reference) for utterance in comparison.utterances]
    hypotheses_a = [normalize_tokens(utterance.hypothesis_a) for utterance in comparison.utterances]
    hypotheses_b = [normalize_tokens(utterance.hypothesis_b) for utterance in comparison.utterances]
    for index, reference in enumerate(references):
        if not reference:
            raise ValueError(
                f"comparison {comparison.comparison_id!r} utterance {index} has an empty reference"
            )
    return references, hypotheses_a, hypotheses_b


def compute_interval_costs(comparison: Comparison) -> IntervalCosts:
    """Normalize a Comparison and precompute all interval costs."""
    references, hypotheses_a, hypotheses_b = comparison_tokens(comparison)
    return interval_costs_from_tokens(references, hypotheses_a, hypotheses_b)


def blocks_from_removed(removed_boundaries: Sequence[int], n_utterances: int) -> tuple[tuple[int, int], ...]:
    """Return contiguous blocks [start, end) after removing 0-based internal boundaries."""
    if n_utterances < 1:
        raise ValueError("n_utterances must be positive")
    removed = set(int(boundary) for boundary in removed_boundaries)
    valid = set(range(n_utterances - 1))
    if not removed.issubset(valid):
        raise ValueError(f"boundary indices must be in 0..{n_utterances - 2}, got {sorted(removed)}")
    blocks: list[tuple[int, int]] = []
    start = 0
    for boundary in range(n_utterances - 1):
        if boundary not in removed:
            blocks.append((start, boundary + 1))
            start = boundary + 1
    blocks.append((start, n_utterances))
    return tuple(blocks)


def removed_from_blocks(blocks: Sequence[tuple[int, int]], n_utterances: int) -> tuple[int, ...]:
    """Return sorted removed boundary indices for a contiguous partition of [0, n)."""
    if not blocks:
        raise ValueError("partition needs at least one block")
    expected_start = 0
    removed: list[int] = []
    for start, end in blocks:
        if start != expected_start or end <= start or end > n_utterances:
            raise ValueError(f"invalid contiguous block ({start}, {end}) for n={n_utterances}")
        removed.extend(range(start, end - 1))
        expected_start = end
    if expected_start != n_utterances:
        raise ValueError("blocks do not cover all utterances")
    return tuple(removed)


def score_blocks_direct(
    reference_tokens: Sequence[TokenSeq],
    hypothesis_tokens: Sequence[TokenSeq],
    blocks: Sequence[tuple[int, int]],
) -> int:
    """Directly score a system under a shared partition using RapidFuzz."""
    total = 0
    for start, end in blocks:
        reference_flat = [token for index in range(start, end) for token in reference_tokens[index]]
        hypothesis_flat = [token for index in range(start, end) for token in hypothesis_tokens[index]]
        total += token_edit_distance(reference_flat, hypothesis_flat)
    return total


def score_partition_from_costs(
    costs: IntervalCosts,
    blocks: Sequence[tuple[int, int]],
) -> tuple[int, int]:
    """Return (edits_a, edits_b) for a shared partition from precomputed costs."""
    edits_a = sum(costs.cost_a[start][end] for start, end in blocks)
    edits_b = sum(costs.cost_b[start][end] for start, end in blocks)
    return edits_a, edits_b


def jiwer_counts(
    reference_tokens: Sequence[TokenSeq],
    hypothesis_tokens: Sequence[TokenSeq],
    *,
    contiguous: bool,
) -> dict[str, int]:
    """Score normalized tokens with real JiWER in separate or explicit contiguous mode.

    In separate mode JiWER receives one normalized sentence per utterance and
    aggregates per-sentence edit counts.  In contiguous mode JiWER's
    ``wer_contiguous`` transformation joins all sentences into one sentence
    before alignment.  Integer substitutions/deletions/insertions are the
    primary oracle; the float WER is also returned for transparency.
    """
    reference_texts = [" ".join(tokens) for tokens in reference_tokens]
    hypothesis_texts = [" ".join(tokens) for tokens in hypothesis_tokens]
    if contiguous:
        output = jiwer.process_words(
            reference_texts,
            hypothesis_texts,
            reference_transform=jiwer.wer_contiguous,
            hypothesis_transform=jiwer.wer_contiguous,
        )
    else:
        output = jiwer.process_words(
            reference_texts,
            hypothesis_texts,
            reference_transform=jiwer.wer_default,
            hypothesis_transform=jiwer.wer_default,
        )
    substitutions = int(output.substitutions)
    deletions = int(output.deletions)
    insertions = int(output.insertions)
    return {
        "substitutions": substitutions,
        "deletions": deletions,
        "insertions": insertions,
        "edits": substitutions + deletions + insertions,
        "wer": float(output.wer),
    }
