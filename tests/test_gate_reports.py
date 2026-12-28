from __future__ import annotations

import json
import shutil
import tomllib
from pathlib import Path

import pytest

from werboundary.analysis import sha256_bytes
from werboundary.gatecheck import GateEvidenceError, evaluate_gate, render_gate
from werboundary.reporting import render_findings

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

pytestmark = pytest.mark.gate


def test_checked_in_gate_has_required_structure_and_passes() -> None:
    gate = json.loads((REPORTS / "gate.json").read_text(encoding="utf-8"))
    assert gate["schema"] == "werboundary.gate/v1"
    assert [item["id"] for item in gate["criteria"]] == ["S1", "S2", "S3", "S4", "S5"]
    for criterion in gate["criteria"]:
        assert set(criterion) >= {"id", "description", "threshold", "observed", "passed"}
        assert isinstance(criterion["description"], str) and criterion["description"]
        assert isinstance(criterion["threshold"], str) and criterion["threshold"]
        assert isinstance(criterion["observed"], dict)
        assert criterion["passed"] is True
    assert [item["id"] for item in gate["kill_criteria"]] == ["K1", "K2", "K3", "K4"]
    for kill in gate["kill_criteria"]:
        assert set(kill) >= {"id", "description", "observed", "triggered"}
        assert isinstance(kill["observed"], dict)
        assert kill["triggered"] is False
    assert gate["all_success_passed"] is True
    assert gate["kill_triggered"] is False
    assert gate["gate_passed"] is True
    assert gate["pinned_versions"] == {"jiwer": "4.0.0", "rapidfuzz": "3.14.1"}


def test_gate_json_is_fresh_recomputation_from_checked_in_evidence() -> None:
    gate = evaluate_gate(REPORTS)
    assert gate["gate_passed"] is True
    assert gate["all_success_passed"] is True
    assert gate["kill_triggered"] is False
    assert render_gate(gate) == (REPORTS / "gate.json").read_text(encoding="utf-8")
    observed = {item["id"]: item["observed"] for item in gate["criteria"]}
    assert observed["S1"]["partition_evaluations"] == 5120
    assert observed["S1"]["dp_extrema_mismatches"] == 0
    assert observed["S2"]["gold_cases"] == 12
    assert observed["S2"]["minimum_removal_errors"] == 0
    assert observed["S3"]["jiwer_endpoint_checks"] == 104
    assert observed["S3"]["jiwer_count_mismatches"] == 0
    assert observed["S4"]["witness_replay_failures"] == 0
    assert observed["S4"]["tie_misclassifications"] == 0
    assert observed["S5"]["scale_seconds"] <= 60.0
    assert observed["S5"]["peak_rss_mib"] < 1024.0
    assert observed["S5"]["repeat_equal"] is True


def test_manifest_hashes_match_canonical_report_and_repeat() -> None:
    manifest = json.loads((REPORTS / "run_manifest.json").read_text(encoding="utf-8"))
    canonical_bytes = (REPORTS / "canonical_report.json").read_bytes()
    actual_hash = sha256_bytes(canonical_bytes)
    assert manifest["repeat_equal"] is True
    assert manifest["canonical_report_sha256_run1"] == actual_hash
    assert manifest["canonical_report_sha256_run2"] == actual_hash
    assert manifest["pinned_versions"] == {"jiwer": "4.0.0", "rapidfuzz": "3.14.1"}
    canonical = json.loads(canonical_bytes)
    assert canonical["schema"] == "werboundary.canonical/v1"
    assert len(canonical["generated_comparisons"]) == 40
    assert len(canonical["gold_comparisons"]) == 12


def test_findings_match_rendering_from_checked_in_reports() -> None:
    canonical = json.loads((REPORTS / "canonical_report.json").read_text(encoding="utf-8"))
    scale = json.loads((REPORTS / "scale.json").read_text(encoding="utf-8"))
    manifest = json.loads((REPORTS / "run_manifest.json").read_text(encoding="utf-8"))
    gate = evaluate_gate(REPORTS)
    rendered = render_findings(canonical, scale, manifest, gate)
    assert rendered == (REPORTS / "findings.md").read_text(encoding="utf-8")
    assert "**Gate result: PASS**" in rendered
    assert "no audio, no ASR model weights" in rendered
    assert "Prior art" in rendered


def test_gate_fails_closed_on_tampered_canonical_report(tmp_path: Path) -> None:
    copied = tmp_path / "reports"
    shutil.copytree(REPORTS, copied)
    canonical_path = copied / "canonical_report.json"
    canonical_path.write_bytes(canonical_path.read_bytes() + b"\n")
    gate = evaluate_gate(copied)
    assert gate["gate_passed"] is False
    s5 = next(item for item in gate["criteria"] if item["id"] == "S5")
    assert s5["observed"]["repeat_equal"] is False
    assert s5["passed"] is False


def test_gate_fails_closed_on_exceeded_scale_budget(tmp_path: Path) -> None:
    copied = tmp_path / "reports"
    shutil.copytree(REPORTS, copied)
    scale_path = copied / "scale.json"
    scale = json.loads(scale_path.read_text(encoding="utf-8"))
    scale["scale_seconds"] = 61.0
    scale["peak_rss_mib"] = 1024.0
    scale_path.write_text(json.dumps(scale, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    gate = evaluate_gate(copied)
    assert gate["gate_passed"] is False
    assert gate["kill_triggered"] is True
    s5 = next(item for item in gate["criteria"] if item["id"] == "S5")
    k4 = next(item for item in gate["kill_criteria"] if item["id"] == "K4")
    assert s5["passed"] is False
    assert k4["triggered"] is True


def test_missing_evidence_raises_gate_evidence_error(tmp_path: Path) -> None:
    copied = tmp_path / "reports"
    shutil.copytree(REPORTS, copied)
    (copied / "scale.json").unlink()
    with pytest.raises(GateEvidenceError, match="missing evidence file"):
        evaluate_gate(copied)


def test_check_gate_cli_script_check_and_stale_detection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "werboundary_check_gate_script", ROOT / "experiments" / "check_gate.py"
    )
    assert spec is not None and spec.loader is not None
    check_gate_script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check_gate_script)

    copied = tmp_path / "reports"
    shutil.copytree(REPORTS, copied)
    assert check_gate_script.main(["--reports-dir", str(copied), "--check"]) == 0
    assert json.loads(capsys.readouterr().out)["fresh"] is True

    gate_path = copied / "gate.json"
    gate_path.write_text(gate_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert check_gate_script.main(["--reports-dir", str(copied), "--check"]) == 1
    assert "stale" in capsys.readouterr().err

    assert check_gate_script.main(["--reports-dir", str(copied)]) == 0
    assert gate_path.read_text(encoding="utf-8") == (REPORTS / "gate.json").read_text(encoding="utf-8")


def test_packaging_pins_and_pre_registered_gate_text() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    assert project["name"] == "werboundary"
    assert project["version"] == "0.1.0"
    assert project["license"] == "Apache-2.0"
    assert set(project["dependencies"]) == {"jiwer==4.0.0", "rapidfuzz==3.14.1"}
    assert project["requires-python"] == ">=3.12,<3.13"
    assert project["scripts"]["werboundary"] == "werboundary.cli:main"
    assert (ROOT / ".python-version").read_text(encoding="utf-8").strip() == "3.12"
    assert (ROOT / "uv.lock").is_file()
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in license_text
    assert "Version 2.0" in license_text
    gate_text = (ROOT / "GATE.md").read_text(encoding="utf-8")
    for phrase in (
        "partition_evaluations == 5120",
        "dp_extrema_mismatches == 0",
        "gold_cases == 12",
        "minimum_removal_errors == 0",
        "jiwer_endpoint_checks == 104",
        "jiwer_count_mismatches == 0",
        "witness_replay_failures == 0",
        "tie_misclassifications == 0",
        "scale_seconds <= 60",
        "peak_rss_mib < 1024",
        "repeat_equal == true",
        "asymmetric_partitions > 0",
    ):
        assert phrase in gate_text
