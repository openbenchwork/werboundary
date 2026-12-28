#!/usr/bin/env python3
"""Deterministically run the full werboundary gate experiment and write reports."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from werboundary.experiment import run_experiment  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=1729)
    parser.add_argument("--generated-count", type=int, default=40)
    parser.add_argument("--out-dir", default=str(ROOT / "reports"))
    parser.add_argument("--gate-report", default=None)
    args = parser.parse_args(argv)
    result = run_experiment(
        seed=args.seed,
        out_dir=args.out_dir,
        gate_report_path=args.gate_report,
        generated_count=args.generated_count,
    )
    gate = result["gate"]
    print(
        json.dumps(
            {
                "out_dir": result["out_dir"],
                "gate_report": result["gate_report_path"],
                "gate_passed": gate["gate_passed"],
                "all_success_passed": gate["all_success_passed"],
                "kill_triggered": gate["kill_triggered"],
                "repeat_equal": result["manifest"]["repeat_equal"],
                "scale_seconds": result["scale"]["scale_seconds"],
                "peak_rss_mib": result["scale"]["peak_rss_mib"],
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
