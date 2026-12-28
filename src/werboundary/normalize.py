"""Normalization, JSONL loading and block validation.

Both systems are always scored through exactly the same normalization and the
same shared utterance partition.  Normalization is intentionally small and
explicit: Unicode NFKC, lowercasing, then maximal runs of Unicode letters and
digits (underscore and punctuation act as separators).
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from werboundary.models import Comparison, Utterance

MAX_UTTERANCES_PER_BLOCK = 100
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
_REQUIRED_FIELDS = ("id", "reference", "hypothesis_a", "hypothesis_b")


class InputError(ValueError):
    """Raised when local input JSONL is malformed or exceeds exact-analysis caps."""


def normalize_tokens(text: str) -> tuple[str, ...]:
    """Return the canonical normalized word token tuple for a transcript text."""
    if not isinstance(text, str):
        raise InputError(f"transcript must be a string, got {type(text).__name__}")
    normalized = unicodedata.normalize("NFKC", text).lower()
    return tuple(_TOKEN_RE.findall(normalized))


def normalize_text_for_jiwer(text: str) -> str:
    """Return the canonical space-joined text passed to JiWER for one utterance."""
    return " ".join(normalize_tokens(text))


def parse_utterance_record(record: Any, *, line_number: int | None = None) -> Utterance:
    """Validate one decoded JSON object and return an Utterance."""
    location = f"line {line_number}" if line_number is not None else "record"
    if not isinstance(record, dict):
        raise InputError(f"{location}: expected a JSON object")
    for field in _REQUIRED_FIELDS:
        if field not in record:
            raise InputError(f"{location}: missing required field {field!r}")
        if not isinstance(record[field], str):
            raise InputError(f"{location}: field {field!r} must be a string")
    utterance_id = record["id"]
    if not utterance_id:
        raise InputError(f"{location}: field 'id' must be non-empty")
    block = record.get("block", "default")
    if not isinstance(block, str) or not block:
        raise InputError(f"{location}: optional field 'block' must be a non-empty string")
    if not normalize_tokens(record["reference"]):
        raise InputError(f"{location}: reference has no words after normalization")
    return Utterance(
        id=utterance_id,
        reference=record["reference"],
        hypothesis_a=record["hypothesis_a"],
        hypothesis_b=record["hypothesis_b"],
        block=block,
    )


def parse_jsonl_text(text: str) -> list[Utterance]:
    """Parse JSONL transcript text into validated utterances."""
    utterances: list[Utterance] = []
    seen_ids: set[str] = set()
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        if not raw_line.strip():
            continue
        try:
            record = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise InputError(f"line {line_number}: invalid JSON: {exc.msg}") from exc
        utterance = parse_utterance_record(record, line_number=line_number)
        if utterance.id in seen_ids:
            raise InputError(f"line {line_number}: duplicate utterance id {utterance.id!r}")
        seen_ids.add(utterance.id)
        utterances.append(utterance)
    if not utterances:
        raise InputError("input contains no utterances")
    return utterances


def load_jsonl(path: str | Path) -> list[Utterance]:
    """Load and validate a local JSONL transcript file."""
    input_path = Path(path)
    if not input_path.is_file():
        raise InputError(f"input file does not exist: {input_path}")
    return parse_jsonl_text(input_path.read_text(encoding="utf-8"))


def group_blocks(utterances: list[Utterance]) -> list[tuple[str, list[Utterance]]]:
    """Group utterances by optional block label, preserving first-seen order."""
    order: list[str] = []
    grouped: dict[str, list[Utterance]] = {}
    for utterance in utterances:
        if utterance.block not in grouped:
            order.append(utterance.block)
            grouped[utterance.block] = []
        grouped[utterance.block].append(utterance)
    return [(block, grouped[block]) for block in order]


def validate_block_size(utterances: list[Utterance], *, block: str = "default") -> None:
    """Enforce the user-facing exact-analysis cap of 100 utterances per block."""
    if not utterances:
        raise InputError(f"block {block!r} is empty")
    if len(utterances) > MAX_UTTERANCES_PER_BLOCK:
        raise InputError(
            f"block {block!r} has {len(utterances)} utterances; exact analysis is capped at "
            f"{MAX_UTTERANCES_PER_BLOCK} utterances per independently evaluated block"
        )


def comparison_from_block(
    block_name: str, utterances: list[Utterance], *, source: str = "user"
) -> Comparison:
    """Validate and wrap one block as a Comparison."""
    validate_block_size(utterances, block=block_name)
    return Comparison(
        comparison_id=block_name,
        source=source,
        utterances=tuple(utterances),
    )
