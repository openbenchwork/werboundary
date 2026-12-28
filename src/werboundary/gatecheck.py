"""Recompute the pre-registered werboundary gate from checked-in evidence."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from werboundary.analysis import (
    CANONICAL_SCHEMA,
    EXPECTED_PINS,
    MANIFEST_SCHEMA,
    SCALE_SCHEMA,
    replay_reversal,
    sha256_bytes,
)
from werboundary.solver import classify_partition


class GateEvidenceError(RuntimeError):
    """Raised when checked-in evidence is missing or structurally malformed."""


def _load_json(path: Path) -> Any:
    if not path.is_file():
        raise GateEvidenceError(f"missing evidence file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GateEvidenceError(f"malformed JSON in {path}: {exc}") from exc


def _recompute_exhaustive_extrema(diff_by_mask: list[int], n_utterances: int) -> dict[int, tuple[int, int]]:
    expected_masks = 1 << (n_utterances - 1)
    if len(diff_by_mask) != expected_masks:
        raise GateEvidenceError(
            f"diff_by_mask has {len(diff_by_mask)} entries, expected {expected_masks} for n={n_utterances}"
        )
    per_k: dict[int, tuple[int, int]] = {}
    for mask, difference in enumerate(diff_by_mask):
        k = mask.bit_count()
        if k >= n_utterances:
            raise GateEvidenceError("partition mask removes too many boundaries")
        value = int(difference)
        if k not in per_k:
            per_k[k] = (value, value)
        else:
            low, high = per_k[k]
            per_k[k] = (min(low, value), max(high, value))
    return per_k


def _dp_extrema_mismatches(entries: list[dict[str, Any]]) -> int:
    mismatches = 0
    for entry in entries:
        n = int(entry["n_utterances"])
        diffs = entry["exhaustive"]["diff_by_mask"]
        recomputed = _recompute_exhaustive_extrema(diffs, n)
        dp_per_k = entry["dp"]["per_k"]
        if len(dp_per_k) != n:
            mismatches += n
            continue
        by_k = {int(item["k"]): (int(item["min_diff"]), int(item["max_diff"])) for item in dp_per_k}
        for k in range(n):
            if k not in by_k or by_k[k] != recomputed.get(k):
                mismatches += 1
    return mismatches


def _jiwer_metrics(entries: list[dict[str, Any]]) -> tuple[int, int]:
    checks = 0
    mismatches = 0
    for entry in entries:
        jiwer = entry["jiwer"]
        for mode in ("separate", "contiguous"):
            checks += 1
            block = jiwer[mode]
            our_a = int(block["our_edits"]["a"])
            our_b = int(block["our_edits"]["b"])
            jiwer_a = int(block["jiwer_edits"]["a"])
            jiwer_b = int(block["jiwer_edits"]["b"])
            if our_a != jiwer_a or our_b != jiwer_b or block.get("matches") is not True:
                mismatches += 1
    return checks, mismatches


def _tie_misclassifications(entries: list[dict[str, Any]]) -> int:
    count = 0
    for entry in entries:
        baseline_winner = entry["baseline"]["winner"]
        for difference in entry["exhaustive"]["diff_by_mask"]:
            if int(difference) == 0 and classify_partition(int(difference), baseline_winner) == "reversal":
                count += 1
    return count


def _replay_metrics(entries: list[dict[str, Any]]) -> dict[str, Any]:
    reported_reversals: list[dict[str, Any]] = []
    replay_failures = 0
    asymmetric = 0
    unwitnessed = 0
    tie_reversal_misclassifications = 0

    for entry in entries:
        asymmetric += int(entry.get("exhaustive", {}).get("asymmetric_partitions", 0))
        dp = entry["dp"]
        reversal = entry.get("reversal")
        expected_reversal = bool(entry.get("expected_reversal"))
        needs_witness = (
            reversal is not None
            or dp.get("min_reversal_removed") is not None
            or bool(dp.get("reversal_possible"))
            or expected_reversal
        )
        if reversal is None:
            if needs_witness:
                unwitnessed += 1
            continue

        witness = reversal["witness"]
        refs = [tuple(item) for item in entry["normalized"]["reference"]]
        hyp_a = [tuple(item) for item in entry["normalized"]["hypothesis_a"]]
        hyp_b = [tuple(item) for item in entry["normalized"]["hypothesis_b"]]
        baseline_winner = entry["baseline"]["winner"]
        replay = replay_reversal(refs, hyp_a, hyp_b, witness, baseline_winner)
        stored_replay = reversal.get("replay", {})
        stored_matches = (
            stored_replay.get("passed") is True
            and stored_replay.get("winner") == replay["winner"]
            and stored_replay.get("edits_a") == replay["edits_a"]
            and stored_replay.get("edits_b") == replay["edits_b"]
            and stored_replay.get("same_partition") is True
        )
        if (
            not replay["passed"]
            or not stored_matches
            or len(witness.get("removed_boundaries", [])) != reversal.get("min_removed_boundaries")
            or len(witness.get("removed_boundaries", [])) != dp.get("min_reversal_removed")
        ):
            replay_failures += 1
        if stored_replay.get("partition_signature_a") != stored_replay.get("partition_signature_b"):
            asymmetric += 1
        if int(witness.get("difference", 0)) == 0 or witness.get("winner") == "tie":
            tie_reversal_misclassifications += 1
            replay_failures += 1
        reported_reversals.append(
            {
                "comparison_id": entry["id"],
                "baseline_winner": baseline_winner,
                "target_winner": witness.get("winner"),
                "min_removed_boundaries": reversal.get("min_removed_boundaries"),
                "removed_boundaries": witness.get("removed_boundaries"),
                "replay_winner": replay["winner"],
                "replay_edits_a": replay["edits_a"],
                "replay_edits_b": replay["edits_b"],
                "replay_passed": replay["passed"],
            }
        )

    return {
        "reported_reversals": reported_reversals,
        "reported_reversal_count": len(reported_reversals),
        "witness_replay_failures": replay_failures,
        "asymmetric_partitions": asymmetric,
        "unwitnessed_min_reversals": unwitnessed,
        "tie_reversal_misclassifications": tie_reversal_misclassifications,
    }


def evaluate_gate(reports_dir: Path) -> dict[str, Any]:
    """Evaluate all success and kill criteria from checked-in evidence."""
    canonical_path = reports_dir / "canonical_report.json"
    scale_path = reports_dir / "scale.json"
    manifest_path = reports_dir / "run_manifest.json"
    canonical = _load_json(canonical_path)
    scale = _load_json(scale_path)
    manifest = _load_json(manifest_path)

    if canonical.get("schema") != CANONICAL_SCHEMA:
        raise GateEvidenceError("canonical report schema mismatch")
    if scale.get("schema") != SCALE_SCHEMA:
        raise GateEvidenceError("scale report schema mismatch")
    if manifest.get("schema") != MANIFEST_SCHEMA:
        raise GateEvidenceError("run manifest schema mismatch")
    manifest_pins = manifest.get("pinned_versions")
    if manifest_pins != EXPECTED_PINS:
        raise GateEvidenceError(f"manifest pinned versions mismatch: {manifest_pins!r}")
    report_pins = canonical.get("pinned_versions")
    if report_pins != EXPECTED_PINS:
        raise GateEvidenceError(f"canonical pinned versions mismatch: {report_pins!r}")

    canonical_bytes = canonical_path.read_bytes()
    actual_hash = sha256_bytes(canonical_bytes)
    hash_run_1 = manifest.get("canonical_report_sha256_run1")
    hash_run_2 = manifest.get("canonical_report_sha256_run2")
    repeat_equal = bool(
        manifest.get("repeat_equal") is True
        and hash_run_1 == hash_run_2
        and hash_run_1 == actual_hash
    )

    generated = canonical["generated_comparisons"]
    gold = canonical["gold_comparisons"]
    entries = list(generated) + list(gold)

    # S1: exhaustive validation on generated comparisons
    generated_ns = sorted({int(entry["n_utterances"]) for entry in generated})
    partitions_per_comparison = sorted(
        {len(entry["exhaustive"]["diff_by_mask"]) for entry in generated}
    )
    partition_evaluations = sum(len(entry["exhaustive"]["diff_by_mask"]) for entry in generated)
    dp_extrema_mismatches = _dp_extrema_mismatches(entries)
    exhaustive_partition_mismatches = sum(
        int(entry["exhaustive"].get("direct_block_mismatches", 0)) for entry in entries
    )
    s1_passed = (
        len(generated) == 40
        and generated_ns == [8]
        and partitions_per_comparison == [128]
        and partition_evaluations == 5120
        and dp_extrema_mismatches == 0
    )
    if len(partitions_per_comparison) == 1:
        partitions_per_value: Any = partitions_per_comparison[0]
    else:
        partitions_per_value = partitions_per_comparison
    s1 = {
        "id": "S1",
        "description": (
            "On 40 generated eight-utterance comparisons, evaluate all 128 shared partitions per "
            "comparison and reproduce the exhaustive minimum and maximum error difference for every "
            "boundary-removal count."
        ),
        "threshold": "partition_evaluations == 5120 and dp_extrema_mismatches == 0",
        "observed": {
            "generated_comparisons": len(generated),
            "generated_utterance_counts": generated_ns,
            "partitions_per_comparison": partitions_per_value,
            "partition_evaluations": partition_evaluations,
            "dp_extrema_mismatches": dp_extrema_mismatches,
        },
        "passed": s1_passed,
    }

    # S2: hand-constructed gold fixtures
    category_counts = Counter(str(entry.get("category")) for entry in gold)
    minimum_removal_errors = sum(
        1
        for entry in gold
        if entry["dp"].get("min_reversal_removed") != entry.get("expected_min_removals")
    )
    s2_passed = (
        len(gold) == 12
        and category_counts.get("one_boundary") == 4
        and category_counts.get("two_boundary") == 4
        and category_counts.get("impossible") == 4
        and minimum_removal_errors == 0
    )
    s2 = {
        "id": "S2",
        "description": (
            "Solve 12 hand-constructed fixtures comprising four one-boundary reversals, four "
            "two-boundary reversals and four impossible reversals."
        ),
        "threshold": "gold_cases == 12 (4/4/4) and minimum_removal_errors == 0",
        "observed": {
            "gold_cases": len(gold),
            "category_counts": {
                "one_boundary": category_counts.get("one_boundary", 0),
                "two_boundary": category_counts.get("two_boundary", 0),
                "impossible": category_counts.get("impossible", 0),
            },
            "minimum_removal_errors": minimum_removal_errors,
        },
        "passed": s2_passed,
    }

    # S3: JiWER separate + contiguous integer edit counts on all 52 comparisons
    jiwer_endpoint_checks, jiwer_count_mismatches = _jiwer_metrics(entries)
    s3_passed = (
        len(entries) == 52
        and jiwer_endpoint_checks == 104
        and jiwer_count_mismatches == 0
    )
    s3 = {
        "id": "S3",
        "description": (
            "Match JiWER's separate and explicitly contiguous scoring on all 52 comparisons, "
            "using integer edit counts as the primary oracle."
        ),
        "threshold": "jiwer_endpoint_checks == 104 and jiwer_count_mismatches == 0",
        "observed": {
            "comparisons": len(entries),
            "jiwer_endpoint_checks": jiwer_endpoint_checks,
            "jiwer_count_mismatches": jiwer_count_mismatches,
        },
        "passed": s3_passed,
    }

    # S4: replay every reported reversal under the same shared partition; ties never reversals
    replay_metrics = _replay_metrics(entries)
    tie_misclassifications = (
        _tie_misclassifications(entries) + replay_metrics["tie_reversal_misclassifications"]
    )
    witness_replay_failures = replay_metrics["witness_replay_failures"]
    s4_passed = witness_replay_failures == 0 and tie_misclassifications == 0
    s4 = {
        "id": "S4",
        "description": (
            "Replay every reported reversal under the same partition for both systems and reproduce "
            "its strict winner. No tied result may be classified as a reversal."
        ),
        "threshold": "witness_replay_failures == 0 and tie_misclassifications == 0",
        "observed": {
            "reported_reversals": replay_metrics["reported_reversal_count"],
            "witness_replay_failures": witness_replay_failures,
            "tie_misclassifications": tie_misclassifications,
        },
        "passed": s4_passed,
    }

    # S5: scale resource bounds + repeated canonical report determinism
    scale_seconds = float(scale["scale_seconds"])
    peak_rss_mib = float(scale["peak_rss_mib"])
    scale_utterances = int(scale["utterances"])
    scale_max_words = int(scale["max_words_per_utterance"])
    s5_passed = (
        scale_utterances == 100
        and scale_max_words <= 8
        and scale_seconds <= 60.0
        and peak_rss_mib < 1024.0
        and repeat_equal is True
    )
    s5 = {
        "id": "S5",
        "description": (
            "Complete a 100-utterance fixture with at most eight words per utterance in 60 seconds "
            "and below 1 GiB peak RSS. Repeat the canonical report identically."
        ),
        "threshold": (
            "scale_seconds <= 60 and peak_rss_mib < 1024 and repeat_equal == true "
            "(100 utterances, max_words_per_utterance <= 8)"
        ),
        "observed": {
            "utterances": scale_utterances,
            "max_words_per_utterance": scale_max_words,
            "scale_seconds": scale_seconds,
            "peak_rss_mib": peak_rss_mib,
            "repeat_equal": repeat_equal,
        },
        "passed": s5_passed,
    }

    # Kill criteria
    k1_triggered = dp_extrema_mismatches > 0 or exhaustive_partition_mismatches > 0
    k1 = {
        "id": "K1",
        "description": (
            "Kill on any disagreement with exhaustive enumeration "
            "(dp_extrema_mismatches > 0 or exhaustive_partition_mismatches > 0)."
        ),
        "observed": {
            "dp_extrema_mismatches": dp_extrema_mismatches,
            "exhaustive_partition_mismatches": exhaustive_partition_mismatches,
        },
        "triggered": k1_triggered,
    }
    k2_triggered = jiwer_count_mismatches > 0
    k2 = {
        "id": "K2",
        "description": (
            "Kill on any disagreement with the JiWER endpoint checks (jiwer_count_mismatches > 0)."
        ),
        "observed": {"jiwer_count_mismatches": jiwer_count_mismatches},
        "triggered": k2_triggered,
    }
    asymmetric_partitions = replay_metrics["asymmetric_partitions"]
    k3_triggered = asymmetric_partitions > 0
    k3 = {
        "id": "K3",
        "description": (
            "Kill if a claimed reversal requires different segmentation for the two systems "
            "(asymmetric_partitions > 0)."
        ),
        "observed": {"asymmetric_partitions": asymmetric_partitions},
        "triggered": k3_triggered,
    }
    unwitnessed_min_reversals = replay_metrics["unwitnessed_min_reversals"]
    scale_within_limits = scale_seconds <= 60.0 and peak_rss_mib < 1024.0
    k4_triggered = (
        witness_replay_failures > 0
        or unwitnessed_min_reversals > 0
        or not scale_within_limits
    )
    k4 = {
        "id": "K4",
        "description": (
            "Kill if the implementation fails to produce a replayable minimum-removal witness "
            "or misses either bounded resource target."
        ),
        "observed": {
            "witness_replay_failures": witness_replay_failures,
            "unwitnessed_min_reversals": unwitnessed_min_reversals,
            "scale_seconds": scale_seconds,
            "peak_rss_mib": peak_rss_mib,
            "scale_within_limits": scale_within_limits,
        },
        "triggered": k4_triggered,
    }

    criteria = [s1, s2, s3, s4, s5]
    kill_criteria = [k1, k2, k3, k4]
    all_success_passed = all(bool(item["passed"]) for item in criteria)
    kill_triggered = any(bool(item["triggered"]) for item in kill_criteria)
    gate_passed = all_success_passed and not kill_triggered
    return {
        "schema": "werboundary.gate/v1",
        "seed": canonical.get("seed"),
        "pinned_versions": EXPECTED_PINS,
        "criteria": criteria,
        "kill_criteria": kill_criteria,
        "all_success_passed": all_success_passed,
        "kill_triggered": kill_triggered,
        "gate_passed": gate_passed,
        "evidence": {
            "canonical_report_sha256": actual_hash,
            "canonical_report_repeat_equal": repeat_equal,
            "canonical_report_run_hashes": [hash_run_1, hash_run_2],
            "scale_report_sha256": sha256_bytes(scale_path.read_bytes()),
        },
        "reported_reversals": replay_metrics["reported_reversals"],
    }


def render_gate(gate: dict[str, Any]) -> str:
    return json.dumps(gate, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
