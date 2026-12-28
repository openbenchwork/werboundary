"""Experiment orchestration: scale measurement, canonical repetition, manifests and reports."""

from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from werboundary.analysis import (
    MANIFEST_SCHEMA,
    SCALE_SCHEMA,
    build_canonical_report,
    digest_payload,
    pinned_versions,
    render_json,
    scale_result_summary,
    sha256_bytes,
)
from werboundary.gatecheck import evaluate_gate, render_gate
from werboundary.reporting import render_findings

ROOT = Path(__file__).resolve().parents[2]


def peak_rss_mib() -> float:
    """Peak resident set size of this process in MiB."""
    usage = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if sys.platform == "darwin":
        return usage / (1024.0 * 1024.0)
    return usage / 1024.0


def run_scale_measurement(seed: int, report_path: Path) -> dict[str, Any]:
    """Measure the 100-utterance scale fixture in this fresh process."""
    started = time.perf_counter()
    summary = scale_result_summary(seed=seed)
    elapsed = time.perf_counter() - started
    rss = peak_rss_mib()
    payload = {
        "schema": SCALE_SCHEMA,
        "seed": seed,
        "utterances": summary["utterances"],
        "max_words_per_utterance": summary["max_words_per_utterance"],
        "total_reference_words": summary["total_reference_words"],
        "baseline": summary["baseline"],
        "per_k": summary["per_k"],
        "min_reversal_removed": summary["min_reversal_removed"],
        "reversal_possible": summary["reversal_possible"],
        "reversal": summary["reversal"],
        "result_digest": digest_payload(summary),
        "analysis_seconds": round(elapsed, 6),
        "scale_seconds": round(elapsed, 6),
        "peak_rss_mib": round(rss, 3),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_json(payload), encoding="utf-8")
    return payload


def run_experiment(
    *,
    seed: int = 1729,
    out_dir: str | Path = ROOT / "reports",
    gate_report_path: str | Path | None = None,
    generated_count: int = 40,
) -> dict[str, Any]:
    """Run the full pre-registered experiment and write all checked-in reports."""
    out_path = Path(out_dir).resolve()
    out_path.mkdir(parents=True, exist_ok=True)
    gate_path = (
        Path(gate_report_path).resolve() if gate_report_path is not None else out_path / "gate.json"
    )

    canonical_one = render_json(build_canonical_report(seed=seed, generated_count=generated_count))
    canonical_two = render_json(build_canonical_report(seed=seed, generated_count=generated_count))
    hash_run_1 = sha256_bytes(canonical_one.encode("utf-8"))
    hash_run_2 = sha256_bytes(canonical_two.encode("utf-8"))
    repeat_equal = canonical_one == canonical_two
    (out_path / "canonical_report.json").write_text(canonical_one, encoding="utf-8")
    canonical = json.loads(canonical_one)

    scale_path = out_path / "scale.json"
    command = [
        sys.executable,
        "-m",
        "werboundary",
        "scale",
        "--seed",
        str(seed),
        "--report",
        str(scale_path),
    ]
    env = dict(os.environ)
    env.setdefault("PYTHONHASHSEED", "0")
    started = time.perf_counter()
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    wall_seconds = time.perf_counter() - started
    if completed.returncode != 0 or not scale_path.is_file():
        raise RuntimeError(
            f"scale measurement subprocess failed (exit {completed.returncode}):\n"
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )
    scale = json.loads(scale_path.read_text(encoding="utf-8"))
    scale["subprocess_wall_seconds"] = round(wall_seconds, 6)
    scale["scale_seconds"] = round(wall_seconds, 6)
    scale_path.write_text(render_json(scale), encoding="utf-8")

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "seed": seed,
        "pinned_versions": pinned_versions(),
        "canonical_report_sha256_run1": hash_run_1,
        "canonical_report_sha256_run2": hash_run_2,
        "repeat_equal": repeat_equal,
        "generated_comparisons": generated_count,
        "gold_fixtures": 12,
    }
    (out_path / "run_manifest.json").write_text(render_json(manifest), encoding="utf-8")

    gate = evaluate_gate(out_path)
    gate_text = render_gate(gate)
    gate_path.parent.mkdir(parents=True, exist_ok=True)
    gate_path.write_text(gate_text, encoding="utf-8")
    default_gate = out_path / "gate.json"
    if default_gate.resolve() != gate_path.resolve():
        default_gate.write_text(gate_text, encoding="utf-8")
    findings = render_findings(canonical, scale, manifest, gate)
    (out_path / "findings.md").write_text(findings, encoding="utf-8")
    return {
        "canonical_report": canonical,
        "scale": scale,
        "manifest": manifest,
        "gate": gate,
        "out_dir": str(out_path),
        "gate_report_path": str(gate_path),
    }
