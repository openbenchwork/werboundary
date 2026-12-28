from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from werboundary.analysis import (
    analyze_comparison,
    build_canonical_report,
    digest_payload,
    replay_reversal,
    scale_result_summary,
)
from werboundary.cli import main as cli_main
from werboundary.experiment import run_scale_measurement
from werboundary.fixtures import (
    generate_comparisons,
    gold_fixtures,
    max_words_per_utterance,
    scale_fixture,
)
from werboundary.models import Comparison, Utterance
from werboundary.normalize import normalize_tokens
from werboundary.scoring import compute_interval_costs, jiwer_counts
from werboundary.solver import enumerate_partitions, solve_dp

ROOT = Path(__file__).resolve().parents[1]


def test_gold_fixture_contract_is_12_cases_4_4_4() -> None:
    fixtures = gold_fixtures()
    assert len(fixtures) == 12
    assert len({fixture.comparison_id for fixture in fixtures}) == 12
    categories = [fixture.category for fixture in fixtures]
    assert categories.count("one_boundary") == 4
    assert categories.count("two_boundary") == 4
    assert categories.count("impossible") == 4
    expected = {
        "one_boundary": [1] * 4,
        "two_boundary": [2] * 4,
        "impossible": [None] * 4,
    }
    for category, values in expected.items():
        observed = [
            fixture.expected_min_removals for fixture in fixtures if fixture.category == category
        ]
        assert observed == values
    for fixture in fixtures:
        assert fixture.source == "gold"
        assert len(fixture.utterances) >= 2
        for utterance in fixture.utterances:
            assert normalize_tokens(utterance.reference)


def test_generated_comparisons_are_deterministic_and_eight_utterances() -> None:
    first = generate_comparisons(seed=1729, count=40)
    second = generate_comparisons(seed=1729, count=40)
    other = generate_comparisons(seed=1730, count=40)
    assert len(first) == 40
    assert all(len(item.utterances) == 8 for item in first)
    assert [item.utterances for item in first] == [item.utterances for item in second]
    assert [item.utterances for item in first] != [item.utterances for item in other]
    patterns = [item.category for item in first]
    for pattern in range(5):
        assert patterns.count(f"pattern-{pattern}") == 8


def test_scale_fixture_contract_is_100_utterances_at_most_8_words() -> None:
    first = scale_fixture(seed=1729)
    second = scale_fixture(seed=1729)
    assert len(first.utterances) == 100
    assert first.utterances == second.utterances
    assert max_words_per_utterance(first) <= 8
    for utterance in first.utterances:
        for field in (utterance.reference, utterance.hypothesis_a, utterance.hypothesis_b):
            assert 1 <= len(field.split()) <= 8


def test_exact_analysis_rejects_101_utterances() -> None:
    utterances = tuple(
        Utterance(id=f"u{i}", reference="word", hypothesis_a="word", hypothesis_b="word")
        for i in range(101)
    )
    comparison = Comparison(comparison_id="big", source="user", utterances=utterances)
    with pytest.raises(ValueError, match="capped at 100"):
        analyze_comparison(comparison)


@pytest.mark.live
def test_gold_fixtures_solved_with_exhaustive_agreement() -> None:
    fixtures = gold_fixtures()
    assert len(fixtures) == 12
    for fixture in fixtures:
        costs = compute_interval_costs(fixture)
        dp = solve_dp(costs)
        exhaustive = enumerate_partitions(costs)
        assert dp.baseline_winner != "tie", fixture.comparison_id
        assert dp.min_reversal_removed == fixture.expected_min_removals, fixture.comparison_id
        assert exhaustive.min_reversal_removed == fixture.expected_min_removals, fixture.comparison_id
        assert exhaustive.direct_block_mismatches == 0
        assert exhaustive.asymmetric_partitions == 0
        assert exhaustive.tie_misclassifications == 0
        assert dp.per_k_summary() == [
            {
                "k": item["k"],
                "blocks": item["blocks"],
                "min_diff": item["min_diff"],
                "max_diff": item["max_diff"],
            }
            for item in exhaustive.per_k
        ]


@pytest.mark.live
def test_generated_eight_utterance_dp_matches_exhaustive_for_all_counts() -> None:
    comparisons = generate_comparisons(seed=1729, count=40)
    assert len(comparisons) == 40
    total_partitions = 0
    for comparison in comparisons:
        costs = compute_interval_costs(comparison)
        dp = solve_dp(costs)
        exhaustive = enumerate_partitions(costs)
        total_partitions += exhaustive.partitions_evaluated
        assert exhaustive.partitions_evaluated == 128
        assert exhaustive.direct_block_mismatches == 0
        assert exhaustive.asymmetric_partitions == 0
        dp_extrema = [
            (item["k"], item["min_diff"], item["max_diff"]) for item in dp.per_k_summary()
        ]
        exhaustive_extrema = [
            (item["k"], item["min_diff"], item["max_diff"]) for item in exhaustive.per_k
        ]
        assert dp_extrema == exhaustive_extrema, comparison.comparison_id
    assert total_partitions == 5120


@pytest.mark.live
def test_jiwer_separate_and_contiguous_match_our_counts_on_all_52() -> None:
    comparisons = generate_comparisons(seed=1729, count=40) + gold_fixtures()
    assert len(comparisons) == 52
    checks = 0
    for comparison in comparisons:
        costs = compute_interval_costs(comparison)
        n = costs.n_utterances
        our = {
            "separate": (
                sum(costs.cost_a[i][i + 1] for i in range(n)),
                sum(costs.cost_b[i][i + 1] for i in range(n)),
            ),
            "contiguous": (costs.cost_a[0][n], costs.cost_b[0][n]),
        }
        for mode, contiguous in (("separate", False), ("contiguous", True)):
            jiwer_a = jiwer_counts(
                costs.reference_tokens, costs.hypothesis_a_tokens, contiguous=contiguous
            )
            jiwer_b = jiwer_counts(
                costs.reference_tokens, costs.hypothesis_b_tokens, contiguous=contiguous
            )
            assert (jiwer_a["edits"], jiwer_b["edits"]) == our[mode], (
                comparison.comparison_id,
                mode,
            )
            assert jiwer_a["edits"] == (
                jiwer_a["substitutions"] + jiwer_a["deletions"] + jiwer_a["insertions"]
            )
            checks += 1
    assert checks == 104


@pytest.mark.live
def test_reported_reversals_replay_as_strict_shared_partition_winners() -> None:
    comparisons = generate_comparisons(seed=1729, count=40) + gold_fixtures()
    reported = 0
    for comparison in comparisons:
        costs = compute_interval_costs(comparison)
        dp = solve_dp(costs)
        if dp.reversal_witness is None:
            continue
        reported += 1
        witness = dp.reversal_witness.to_dict()
        replay = replay_reversal(
            costs.reference_tokens,
            costs.hypothesis_a_tokens,
            costs.hypothesis_b_tokens,
            witness,
            dp.baseline_winner,
        )
        assert replay["passed"] is True, comparison.comparison_id
        assert replay["same_partition"] is True
        assert replay["winner"] == witness["winner"] != dp.baseline_winner
        assert replay["winner"] in ("A", "B")
        assert replay["edits_a"] != replay["edits_b"]
    assert reported == 32


@pytest.mark.live
def test_canonical_report_core_counts_and_metrics() -> None:
    report = build_canonical_report(seed=1729)
    assert len(report["generated_comparisons"]) == 40
    assert len(report["gold_comparisons"]) == 12
    assert all(item["n_utterances"] == 8 for item in report["generated_comparisons"])
    assert all(len(item["exhaustive"]["diff_by_mask"]) == 128 for item in report["generated_comparisons"])
    assert report["pinned_versions"] == {"jiwer": "4.0.0", "rapidfuzz": "3.14.1"}
    generated_reversals = [item for item in report["generated_comparisons"] if item["reversal"]]
    assert len(generated_reversals) == 24
    gold_reversals = [item for item in report["gold_comparisons"] if item["reversal"]]
    assert len(gold_reversals) == 8
    assert all(item["minimum_removal_match"] for item in report["gold_comparisons"])


@pytest.mark.live
def test_scale_fixture_measurement_meets_resource_targets(tmp_path: Path) -> None:
    payload = run_scale_measurement(seed=1729, report_path=tmp_path / "scale.json")
    assert payload["utterances"] == 100
    assert payload["max_words_per_utterance"] <= 8
    assert payload["scale_seconds"] <= 60.0
    assert payload["peak_rss_mib"] < 1024.0
    assert payload["result_digest"] == digest_payload(scale_result_summary(seed=1729))
    assert (tmp_path / "scale.json").is_file()


@pytest.mark.live
def test_cli_analyze_proposal_example_and_exhaustive(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_path = tmp_path / "example.jsonl"
    data_path.write_text(
        "\n".join(
            [
                '{"id": "u1", "reference": "go home", "hypothesis_a": "go there", "hypothesis_b": "go"}',
                '{"id": "u2", "reference": "now", "hypothesis_a": "now", "hypothesis_b": "home now"}',
                "",
            ]
        ),
        encoding="utf-8",
    )
    output_path = tmp_path / "analysis.json"
    code = cli_main(["analyze", str(data_path), "--output", str(output_path), "--exhaustive"])
    assert code == 0
    stdout = capsys.readouterr().out
    assert "min_removed_boundaries=1" in stdout
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    summary = payload["summaries"][0]
    assert summary["baseline"]["winner"] == "A"
    assert summary["min_reversal_removed"] == 1
    assert summary["reversal"]["witness"]["removed_boundaries"] == [0]
    assert summary["reversal"]["witness"]["winner"] == "B"


@pytest.mark.live
def test_cli_analyze_rejects_over_cap_block(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data_path = tmp_path / "too_many.jsonl"
    lines = [
        json.dumps(
            {
                "id": f"u{i}",
                "reference": "word",
                "hypothesis_a": "word",
                "hypothesis_b": "word",
            }
        )
        for i in range(101)
    ]
    data_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code = cli_main(["analyze", str(data_path)])
    assert code == 2
    assert "capped at 100" in capsys.readouterr().err


@pytest.mark.live
def test_pre_registered_cli_gate_command_in_fresh_working_directory(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "werboundary", "gate", "--seed", "1729", "--report", "gate.json"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    gate = json.loads((tmp_path / "gate.json").read_text(encoding="utf-8"))
    assert gate["gate_passed"] is True
    assert gate["all_success_passed"] is True
    assert gate["kill_triggered"] is False
    assert all(item["passed"] for item in gate["criteria"])
    assert not any(item["triggered"] for item in gate["kill_criteria"])
    regenerated = (tmp_path / "reports" / "canonical_report.json").read_bytes()
    checked_in = (ROOT / "reports" / "canonical_report.json").read_bytes()
    assert regenerated == checked_in
    assert (tmp_path / "reports" / "findings.md").is_file()
