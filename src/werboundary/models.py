"""Data models for paired ASR transcript comparisons."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Utterance:
    """One utterance with its reference and two system hypotheses."""

    id: str
    reference: str
    hypothesis_a: str
    hypothesis_b: str
    block: str = "default"


@dataclass(frozen=True)
class Comparison:
    """An ordered sequence of utterances scored under shared partitions."""

    comparison_id: str
    source: str
    utterances: tuple[Utterance, ...]
    category: str | None = None
    expected_min_removals: int | None = None
    expected_reversal: bool | None = None
