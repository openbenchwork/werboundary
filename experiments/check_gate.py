#!/usr/bin/env python3
"""Recompute the pre-registered werboundary gate from checked-in evidence.

Reads ``reports/canonical_report.json``, ``reports/scale.json`` and
``reports/run_manifest.json``, recomputes every success and kill condition from
the raw evidence, and emits ``reports/gate.json``.  ``--check`` verifies that
the checked-in gate report and findings are fresh and that the gate passed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from werboundary.gatecheck import evaluate_gate, render_gate  # noqa: E402
from werboundary.reporting import render_findings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports-dir", default=str(ROOT / "reports"))
    parser.add_argument("--report", default=None, help="gate JSON path (default: <reports-dir>/gate.json)")
    parser.add_argument("--check", action="store_true", help="verify freshness without writing")
    args = parser.parse_args(argv)

    reports_dir = Path(args.reports_dir)
    out_path = Path(args.report) if args.report else reports_dir / "gate.json"
    gate = evaluate_gate(reports_dir)
    gate_text = render_gate(gate)

    if args.check:
        if not out_path.is_file():
            print(f"reports/gate.json missing at {out_path}", file=sys.stderr)
            return 1
        if out_path.read_text(encoding="utf-8") != gate_text:
            print("reports/gate.json is stale relative to checked-in evidence", file=sys.stderr)
            return 1
        findings_path = reports_dir / "findings.md"
        canonical = json.loads((reports_dir / "canonical_report.json").read_text(encoding="utf-8"))
        scale = json.loads((reports_dir / "scale.json").read_text(encoding="utf-8"))
        manifest = json.loads((reports_dir / "run_manifest.json").read_text(encoding="utf-8"))
        expected_findings = render_findings(canonical, scale, manifest, gate)
        if not findings_path.is_file() or findings_path.read_text(encoding="utf-8") != expected_findings:
            print("reports/findings.md is stale relative to checked-in evidence", file=sys.stderr)
            return 1
        if not gate["gate_passed"]:
            print("gate is fresh but gate_passed=false", file=sys.stderr)
            return 1
        print(json.dumps({"fresh": True, "gate_passed": True}, sort_keys=True))
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(gate_text, encoding="utf-8")
    print(
        json.dumps(
            {
                "gate_passed": gate["gate_passed"],
                "all_success_passed": gate["all_success_passed"],
                "kill_triggered": gate["kill_triggered"],
                "gate_report": str(out_path),
            },
            sort_keys=True,
        )
    )
    for criterion in gate["criteria"]:
        print(
            f"  {criterion['id']}: passed={criterion['passed']} "
            f"observed={json.dumps(criterion['observed'], sort_keys=True)}"
        )
    for kill in gate["kill_criteria"]:
        print(
            f"  {kill['id']}: triggered={kill['triggered']} "
            f"observed={json.dumps(kill['observed'], sort_keys=True)}"
        )
    return 0 if gate["gate_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
