"""Deterministic generated comparisons, hand-constructed gold fixtures and scale fixture."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from werboundary.models import Comparison, Utterance


@dataclass
class DeterministicRng:
    """Counter-mode SHA-256 PRNG, stable across Python versions and platforms."""

    seed: int
    stream: str = "default"
    counter: int = 0

    def next_u64(self) -> int:
        payload = f"{self.seed}:{self.stream}:{self.counter}".encode("ascii")
        self.counter += 1
        return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")

    def randbelow(self, upper: int) -> int:
        if upper <= 0:
            raise ValueError("upper must be positive")
        return self.next_u64() % upper

    def choice(self, items: list[str]) -> str:
        return items[self.randbelow(len(items))]


VOCABULARY = [
    "go",
    "home",
    "now",
    "open",
    "door",
    "close",
    "window",
    "please",
    "turn",
    "left",
    "right",
    "stop",
    "wait",
    "here",
    "there",
    "start",
    "again",
    "read",
    "book",
    "write",
    "name",
    "call",
    "me",
    "back",
    "later",
    "today",
    "tomorrow",
    "quick",
    "slow",
    "red",
    "blue",
    "green",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
]


def _make_reference(rng: DeterministicRng, length: int) -> list[str]:
    tokens: list[str] = []
    while len(tokens) < length:
        candidate = rng.choice(VOCABULARY)
        if tokens and candidate == tokens[-1]:
            continue
        tokens.append(candidate)
    return tokens


def _clone(utterances: list[list[str]]) -> list[list[str]]:
    return [list(tokens) for tokens in utterances]


def _substitute(
    tokens: list[list[str]], utterance_index: int, token_index: int, rng: DeterministicRng
) -> None:
    utterance = tokens[utterance_index]
    original = utterance[token_index]
    alternatives = [word for word in VOCABULARY if word != original]
    replacement = alternatives[rng.randbelow(len(alternatives))]
    if replacement == original:
        replacement = alternatives[(alternatives.index(replacement) + 1) % len(alternatives)]
    utterance[token_index] = replacement


def _shift_last_token(tokens: list[list[str]], boundary: int) -> None:
    """Move the last token of utterance boundary across to the next utterance.

    Separate scoring sees one deletion and one insertion (two errors); scoring
    the two utterances contiguously sees the exact reference order (zero errors).
    """
    moved = tokens[boundary].pop()
    tokens[boundary + 1].insert(0, moved)


def _utterances_from_tokens(
    prefix: str,
    references: list[list[str]],
    hypotheses_a: list[list[str]],
    hypotheses_b: list[list[str]],
) -> tuple[Utterance, ...]:
    rows = []
    for index, (reference, hyp_a, hyp_b) in enumerate(
        zip(references, hypotheses_a, hypotheses_b, strict=True), start=1
    ):
        rows.append(
            Utterance(
                id=f"{prefix}-u{index:02d}",
                reference=" ".join(reference),
                hypothesis_a=" ".join(hyp_a),
                hypothesis_b=" ".join(hyp_b),
                block=prefix,
            )
        )
    return tuple(rows)


def generate_comparisons(seed: int = 1729, count: int = 40) -> list[Comparison]:
    """Generate deterministic realistic eight-utterance comparisons.

    Five deterministic construction patterns cycle across the 40 comparisons:
    one-boundary shift reversal, two-boundary shift reversal, baseline tie,
    extra-error no-gadget control, and opposite-direction shift reversal.
    Word choices and positions come from the seeded counter PRNG.
    """
    comparisons: list[Comparison] = []
    for index in range(count):
        rng = DeterministicRng(seed=seed, stream=f"generated-{index}")
        n_utterances = 8
        references = [_make_reference(rng, 2 + rng.randbelow(4)) for _ in range(n_utterances)]
        pattern = index % 5
        hyp_a = _clone(references)
        hyp_b = _clone(references)

        if pattern == 0:
            # A wins baseline with one substitution; B has one boundary shift.
            utt = rng.randbelow(n_utterances)
            _substitute(hyp_a, utt, rng.randbelow(len(hyp_a[utt])), rng)
            _shift_last_token(hyp_b, rng.randbelow(n_utterances - 1))
        elif pattern == 1:
            # A wins baseline with one substitution; B has two independent shifts.
            utt = rng.randbelow(n_utterances)
            _substitute(hyp_a, utt, rng.randbelow(len(hyp_a[utt])), rng)
            first = rng.randbelow(3)
            second = 4 + rng.randbelow(3)
            _shift_last_token(hyp_b, first)
            _shift_last_token(hyp_b, second)
        elif pattern == 2:
            # Baseline tie: A has two substitutions, B has one shift gadget.
            for _ in range(2):
                utt = rng.randbelow(n_utterances)
                _substitute(hyp_a, utt, rng.randbelow(len(hyp_a[utt])), rng)
            _shift_last_token(hyp_b, rng.randbelow(n_utterances - 1))
        elif pattern == 3:
            # Control: A one substitution, B three substitutions spread out.
            utt = rng.randbelow(n_utterances)
            _substitute(hyp_a, utt, rng.randbelow(len(hyp_a[utt])), rng)
            for offset in range(3):
                target = (utt + 2 + offset * 2) % n_utterances
                _substitute(hyp_b, target, rng.randbelow(len(hyp_b[target])), rng)
        else:
            # Opposite direction: B one substitution, A one boundary shift.
            utt = rng.randbelow(n_utterances)
            _substitute(hyp_b, utt, rng.randbelow(len(hyp_b[utt])), rng)
            _shift_last_token(hyp_a, rng.randbelow(n_utterances - 1))

        comparisons.append(
            Comparison(
                comparison_id=f"gen-{index:02d}",
                source="generated",
                utterances=_utterances_from_tokens(f"gen-{index:02d}", references, hyp_a, hyp_b),
                category=f"pattern-{pattern}",
            )
        )
    return comparisons


def gold_fixtures() -> list[Comparison]:
    """Twelve hand-constructed fixtures: 4 one-boundary, 4 two-boundary, 4 impossible."""

    def build(
        identifier: str,
        category: str,
        expected: int | None,
        references: list[list[str]],
        hypotheses_a: list[list[str]],
        hypotheses_b: list[list[str]],
    ) -> Comparison:
        return Comparison(
            comparison_id=identifier,
            source="gold",
            utterances=_utterances_from_tokens(identifier, references, hypotheses_a, hypotheses_b),
            category=category,
            expected_min_removals=expected,
            expected_reversal=expected is not None,
        )

    fixtures: list[Comparison] = []

    # --- Four one-boundary reversals -------------------------------------
    fixtures.append(
        build(
            "gold-one-01",
            "one_boundary",
            1,
            [["go", "home"], ["now"]],
            [["go", "there"], ["now"]],
            [["go"], ["home", "now"]],
        )
    )
    fixtures.append(
        build(
            "gold-one-02",
            "one_boundary",
            1,
            [["open", "the", "door"], ["please"], ["now"]],
            [["open", "the", "gate"], ["please"], ["now"]],
            [["open", "the"], ["door", "please"], ["now"]],
        )
    )
    fixtures.append(
        build(
            "gold-one-03",
            "one_boundary",
            1,
            [["turn", "left"], ["at", "the", "corner"], ["then", "stop"], ["here"]],
            [["turn", "right"], ["at", "the", "corner"], ["then", "stop"], ["here"]],
            [["turn"], ["left", "at", "the", "corner"], ["then", "stop"], ["here"]],
        )
    )
    fixtures.append(
        build(
            "gold-one-04",
            "one_boundary",
            1,
            [["read", "the", "book"], ["again"]],
            [["read", "the", "page"], ["again"]],
            [["read", "the"], ["book", "again"]],
        )
    )

    # --- Four two-boundary reversals -------------------------------------
    fixtures.append(
        build(
            "gold-two-01",
            "two_boundary",
            2,
            [["go", "home"], ["open", "door"], ["turn", "left"], ["stop", "here"]],
            [["go", "there"], ["open", "door"], ["turn", "right"], ["stop", "here"]],
            [["go"], ["home", "open", "door"], ["turn"], ["left", "stop", "here"]],
        )
    )
    fixtures.append(
        build(
            "gold-two-02",
            "two_boundary",
            2,
            [["read", "book"], ["at", "home"], ["wait", "now"], ["for", "me"]],
            [["read", "page"], ["at", "home"], ["wait", "soon"], ["for", "me"]],
            [["read"], ["book", "at", "home"], ["wait"], ["now", "for", "me"]],
        )
    )
    fixtures.append(
        build(
            "gold-two-03",
            "two_boundary",
            2,
            [["start", "car"], ["then", "drive"], ["find", "keys"], ["please", "now"]],
            [["start", "bike"], ["then", "drive"], ["find", "maps"], ["please", "now"]],
            [["start"], ["car", "then", "drive"], ["find"], ["keys", "please", "now"]],
        )
    )
    fixtures.append(
        build(
            "gold-two-04",
            "two_boundary",
            2,
            [["clean", "table"], ["before", "lunch"], ["write", "notes"], ["right", "now"]],
            [["clean"], ["table", "before", "lunch"], ["write"], ["notes", "right", "now"]],
            [["clean", "chair"], ["before", "lunch"], ["write", "papers"], ["right", "now"]],
        )
    )

    # --- Four impossible reversals ---------------------------------------
    fixtures.append(
        build(
            "gold-impossible-01",
            "impossible",
            None,
            [["hello", "world"], ["good", "morning"]],
            [["hello", "there"], ["good", "morning"]],
            [["hello", "world"], ["good", "morning"]],
        )
    )
    fixtures.append(
        build(
            "gold-impossible-02",
            "impossible",
            None,
            [["please", "wait"], ["outside", "now"]],
            [["please", "wait"], ["outside", "now"]],
            [["please", "pause"], ["outside", "now"]],
        )
    )
    fixtures.append(
        build(
            "gold-impossible-03",
            "impossible",
            None,
            [["red", "bicycle"], ["near", "river"], ["yellow", "kite"]],
            [["red", "wagon"], ["near", "river"], ["yellow", "kite"]],
            [["red", "bicycle"], ["near", "ocean"], ["yellow", "lantern"]],
        )
    )
    fixtures.append(
        build(
            "gold-impossible-04",
            "impossible",
            None,
            [["silver", "train"], ["arrives", "early"], ["platform", "three"]],
            [["silver", "plane"], ["arrives", "early"], ["platform", "there"]],
            [["silver", "train"], ["arrives", "later"], ["platform", "three"]],
        )
    )
    return fixtures


def scale_fixture(seed: int = 1729) -> Comparison:
    """Build the bounded 100-utterance scale fixture (at most eight words per utterance)."""
    rng = DeterministicRng(seed=seed, stream="scale")
    n_utterances = 100
    references: list[list[str]] = []
    for _ in range(n_utterances):
        references.append(_make_reference(rng, 4 + rng.randbelow(4)))
    hyp_a = _clone(references)
    hyp_b = _clone(references)

    for boundary in range(0, n_utterances - 1, 5):
        _shift_last_token(hyp_b, boundary)
    for index in range(0, n_utterances, 7):
        if hyp_a[index]:
            token_index = rng.randbelow(len(hyp_a[index]))
            original = hyp_a[index][token_index]
            alternatives = [word for word in VOCABULARY if word != original]
            hyp_a[index][token_index] = alternatives[rng.randbelow(len(alternatives))]
    for index in range(2, n_utterances, 11):
        if hyp_b[index] and len(hyp_b[index]) < 8:
            hyp_b[index].append(rng.choice(VOCABULARY))

    utterances = _utterances_from_tokens("scale", references, hyp_a, hyp_b)
    # Hard guarantee of the fixture contract before analysis.
    for utterance in utterances:
        for text in (utterance.reference, utterance.hypothesis_a, utterance.hypothesis_b):
            if len(text.split()) > 8:
                raise AssertionError("scale fixture exceeded eight words per utterance")
    return Comparison(
        comparison_id="scale-100",
        source="scale",
        utterances=utterances,
        category="scale",
    )


def max_words_per_utterance(comparison: Comparison) -> int:
    """Maximum whitespace word count across reference and both hypotheses."""
    maximum = 0
    for utterance in comparison.utterances:
        for text in (utterance.reference, utterance.hypothesis_a, utterance.hypothesis_b):
            maximum = max(maximum, len(text.split()))
    return maximum
