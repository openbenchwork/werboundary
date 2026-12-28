"""Command-line interface for werboundary."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from werboundary import __version__
from werboundary.analysis import analyze_comparison, build_canonical_report, render_json
from werboundary.experiment import run_experiment, run_scale_measurement
from werboundary.gatecheck import evaluate_gate, render_gate
from werboundary.normalize import (
    InputError,
    comparison_from_block,
    group_blocks,
    load_jsonl,
)


def _print_gate(gate: dict[str, Any]) -> None:
    print(
        f"gate_passed={gate['gate_passed']} "
        f"all_success_passed={gate['all_success_passed']} "
        f"kill_triggered={gate['kill_triggered']}"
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


def _cmd_analyze(args: argparse.Namespace) -> int:
    try:
        utterances = load_jsonl(args.input)
        blocks = group_blocks(utterances)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    block_reports: list[dict[str, Any]] = []
    for block_name, block_utterances in blocks:
        try:
            comparison = comparison_from_block(block_name, block_utterances)
        except InputError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if args.exhaustive and len(comparison.utterances) > 12:
            print(
                "error: --exhaustive is limited to at most 12 utterances for user inputs",
                file=sys.stderr,
            )
            return 2
        entry = analyze_comparison(comparison, run_exhaustive=bool(args.exhaustive), run_jiwer=False)
        reversal = entry["reversal"]
        block_reports.append(entry)
        if reversal is None:
            print(
                f"{block_name}: n={entry['n_utterances']} baseline={entry['baseline']['winner']} "
                f"WER_A={entry['baseline']['wer_a']:.6f} WER_B={entry['baseline']['wer_b']:.6f} "
                "no strict-winner reversal under any shared partition"
            )
        else:
            witness = reversal["witness"]
            print(
                f"{block_name}: n={entry['n_utterances']} baseline={entry['baseline']['winner']} "
                f"WER_A={entry['baseline']['wer_a']:.6f} WER_B={entry['baseline']['wer_b']:.6f} "
                f"min_removed_boundaries={reversal['min_removed_boundaries']} "
                f"removed={witness['removed_boundaries']} new_winner={witness['winner']} "
                f"edits_A={witness['edits_a']} edits_B={witness['edits_b']}"
            )
    payload = {
        "schema": "werboundary.analysis/v1",
        "input": str(args.input),
        "blocks": block_reports,
        "summaries": [
            {
                "block": entry["id"],
                "utterances": entry["n_utterances"],
                "baseline": entry["baseline"],
                "min_reversal_removed": entry["dp"]["min_reversal_removed"],
                "reversal": entry["reversal"],
            }
            for entry in block_reports
        ],
    }
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(render_json(payload), encoding="utf-8")
    return 0


def _cmd_canonical(args: argparse.Namespace) -> int:
    report = build_canonical_report(seed=args.seed, generated_count=args.generated_count)
    text = render_json(report)
    output_path = Path(args.report)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="utf-8")
    print(
        json.dumps(
            {
                "report": str(output_path),
                "generated_comparisons": len(report["generated_comparisons"]),
                "gold_comparisons": len(report["gold_comparisons"]),
            },
            sort_keys=True,
        )
    )
    return 0


def _cmd_scale(args: argparse.Namespace) -> int:
    payload = run_scale_measurement(seed=args.seed, report_path=Path(args.report))
    print(
        json.dumps(
            {
                "report": str(args.report),
                "utterances": payload["utterances"],
                "max_words_per_utterance": payload["max_words_per_utterance"],
                "scale_seconds": payload["scale_seconds"],
                "peak_rss_mib": payload["peak_rss_mib"],
                "min_reversal_removed": payload["min_reversal_removed"],
            },
            sort_keys=True,
        )
    )
    return 0


def _cmd_gate(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir) if args.out_dir else Path("reports")
    report_path = Path(args.report) if args.report else out_dir / "gate.json"
    result = run_experiment(
        seed=args.seed,
        out_dir=out_dir,
        gate_report_path=report_path,
        generated_count=args.generated_count,
    )
    gate = result["gate"]
    _print_gate(gate)
    return 0 if gate["gate_passed"] else 2


def _cmd_check(args: argparse.Namespace) -> int:
    reports_dir = Path(args.reports_dir)
    gate = evaluate_gate(reports_dir)
    text = render_gate(gate)
    out = Path(args.report) if args.report else reports_dir / "gate.json"
    if args.check:
        if not out.is_file():
            print(f"error: missing gate report {out}", file=sys.stderr)
            return 1
        if out.read_text(encoding="utf-8") != text:
            print("error: gate report is stale relative to checked-in evidence", file=sys.stderr)
            return 1
        if not gate["gate_passed"]:
            print("error: gate is fresh but gate_passed=false", file=sys.stderr)
            return 1
        print(json.dumps({"fresh": True, "gate_passed": True}, sort_keys=True))
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    _print_gate(gate)
    return 0 if gate["gate_passed"] else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="werboundary", description=__doc__)
    parser.add_argument("--version", action="version", version=f"werboundary {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze = subparsers.add_parser(
        "analyze",
        help="Analyze local paired-transcript JSONL (exact shared-boundary sensitivity).",
    )
    analyze.add_argument("input", help="Path to local JSONL file")
    analyze.add_argument("--output", help="Optional path for a JSON analysis report")
    analyze.add_argument(
        "--exhaustive",
        action="store_true",
        help="Also enumerate all shared partitions (small blocks up to 12 utterances)",
    )
    analyze.set_defaults(func=_cmd_analyze)

    canonical = subparsers.add_parser(
        "canonical",
        help="Build the deterministic canonical gate evidence report.",
    )
    canonical.add_argument("--seed", type=int, default=1729)
    canonical.add_argument("--generated-count", type=int, default=40)
    canonical.add_argument("--report", default="reports/canonical_report.json")
    canonical.set_defaults(func=_cmd_canonical)

    scale = subparsers.add_parser("scale", help="Measure the 100-utterance scale fixture.")
    scale.add_argument("--seed", type=int, default=1729)
    scale.add_argument("--report", default="scale.json")
    scale.set_defaults(func=_cmd_scale)

    gate = subparsers.add_parser(
        "gate",
        help="Run the full pre-registered gate experiment and emit evidence plus gate report.",
    )
    gate.add_argument("--seed", type=int, default=1729)
    gate.add_argument("--generated-count", type=int, default=40)
    gate.add_argument("--out-dir", default=None, help="Directory for evidence reports (default: reports)")
    gate.add_argument(
        "--report",
        default=None,
        help="Path for gate JSON (default: <out-dir>/gate.json)",
    )
    gate.set_defaults(func=_cmd_gate)

    check = subparsers.add_parser(
        "check",
        help="Recompute the gate from checked-in evidence and write/verify gate.json.",
    )
    check.add_argument("--reports-dir", default="reports")
    check.add_argument("--report", default=None)
    check.add_argument("--check", action="store_true", help="Verify freshness without writing")
    check.set_defaults(func=_cmd_check)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
