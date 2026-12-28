from __future__ import annotations

import pytest

from werboundary.models import Utterance
from werboundary.normalize import (
    InputError,
    comparison_from_block,
    group_blocks,
    normalize_tokens,
    parse_jsonl_text,
    validate_block_size,
)


def test_normalize_tokens_unicode_case_and_separators() -> None:
    assert normalize_tokens("  Go, HOME!  ") == ("go", "home")
    assert normalize_tokens("café_2") == ("café", "2")
    assert normalize_tokens("ＧＯ　home") == ("go", "home")
    assert normalize_tokens("don't stop-now") == ("don", "t", "stop", "now")
    assert normalize_tokens("!!!") == ()


def test_parse_jsonl_groups_blocks_in_first_seen_order() -> None:
    text = "\n".join(
        [
            '{"id": "u1", "reference": "go home", "hypothesis_a": "go there", "hypothesis_b": "go"}',
            '{"id": "u2", "reference": "now", "hypothesis_a": "now", '
            '"hypothesis_b": "home now", "block": "b2"}',
            '{"id": "u3", "reference": "again", "hypothesis_a": "again", '
            '"hypothesis_b": "again", "block": "b1"}',
            "",
        ]
    )
    utterances = parse_jsonl_text(text)
    assert [utterance.id for utterance in utterances] == ["u1", "u2", "u3"]
    grouped = group_blocks(utterances)
    assert [block for block, _ in grouped] == ["default", "b2", "b1"]
    assert [len(items) for _, items in grouped] == [1, 1, 1]


def test_parse_jsonl_rejects_missing_fields_invalid_json_and_duplicate_ids() -> None:
    with pytest.raises(InputError, match="missing required field"):
        parse_jsonl_text('{"id": "u1", "reference": "a", "hypothesis_a": "a"}')
    with pytest.raises(InputError, match="invalid JSON"):
        parse_jsonl_text("{not json")
    duplicate = "\n".join(
        [
            '{"id": "u1", "reference": "a", "hypothesis_a": "a", "hypothesis_b": "a"}',
            '{"id": "u1", "reference": "b", "hypothesis_a": "b", "hypothesis_b": "b"}',
        ]
    )
    with pytest.raises(InputError, match="duplicate utterance id"):
        parse_jsonl_text(duplicate)


def test_parse_jsonl_rejects_empty_normalized_reference_and_allows_empty_hypothesis() -> None:
    with pytest.raises(InputError, match="reference has no words"):
        parse_jsonl_text(
            '{"id": "u1", "reference": "!!!", "hypothesis_a": "a", "hypothesis_b": "a"}'
        )
    utterances = parse_jsonl_text(
        '{"id": "u1", "reference": "hello", "hypothesis_a": "", "hypothesis_b": "hello"}'
    )
    assert normalize_tokens(utterances[0].hypothesis_a) == ()
    assert normalize_tokens(utterances[0].reference) == ("hello",)


def test_exact_analysis_cap_accepts_100_and_rejects_101_utterances() -> None:
    hundred = [
        Utterance(id=f"u{i}", reference="word", hypothesis_a="word", hypothesis_b="word")
        for i in range(100)
    ]
    validate_block_size(hundred, block="ok")
    assert len(comparison_from_block("ok", hundred).utterances) == 100
    hundred_one = hundred + [
        Utterance(id="u101", reference="word", hypothesis_a="word", hypothesis_b="word")
    ]
    with pytest.raises(InputError, match="capped at 100"):
        comparison_from_block("too-big", hundred_one)
    with pytest.raises(InputError, match="capped at 100"):
        validate_block_size(hundred_one, block="too-big")


def test_parse_jsonl_rejects_non_object_and_bad_block() -> None:
    with pytest.raises(InputError, match="expected a JSON object"):
        parse_jsonl_text('["not", "an", "object"]')
    with pytest.raises(InputError, match="optional field 'block'"):
        parse_jsonl_text(
            '{"id": "u1", "reference": "a", "hypothesis_a": "a", "hypothesis_b": "a", "block": 3}'
        )
