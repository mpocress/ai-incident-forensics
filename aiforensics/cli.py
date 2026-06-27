"""Command-line interface for aiforensics.

    aiforensics reconstruct  DATASET --run RUN_ID
    aiforensics diff         DATASET --run RUN_ID
    aiforensics blast-radius DATASET --bundle BUNDLE_ID
    aiforensics report       DATASET --incident INC_ID [--format md|json] [-o FILE]
    aiforensics investigate  DATASET --incident INC_ID   # full pipeline -> stdout

The ``investigate`` command is the headline: point it at an evidence bundle and
an incident id and it prints the audit-ready report.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .blast_radius import compute_blast_radius
from .diff import analyse_root_cause
from .loader import DatasetError, load_dataset
from .reconstruct import reconstruct_run
from .report import investigate, render_json, render_markdown


def _load(path: str):
    try:
        return load_dataset(path)
    except DatasetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)


def _cmd_reconstruct(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    run = dataset.runs.get(args.run)
    if run is None:
        print(f"error: unknown run {args.run!r}", file=sys.stderr)
        return 2
    recon = reconstruct_run(run)
    print(f"Run {run.run_id}  ({run.outcome.value})  bundle={run.version_bundle_id}")
    for entry in recon.timeline:
        marker = "  <-- FAILURE" if entry.is_failure else ""
        print(f"  [{entry.index}] {entry.timestamp_iso}  {entry.type.value:<16} {entry.detail}{marker}")
    if recon.failure_event is not None:
        print(f"\nFailure point: {recon.failure_event.name} ({recon.failure_event.type.value})")
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    run = dataset.runs.get(args.run)
    if run is None:
        print(f"error: unknown run {args.run!r}", file=sys.stderr)
        return 2
    rc = analyse_root_cause(dataset, run)
    if rc.known_good_run is None:
        print("No prior known-good run to diff against.")
        return 0
    print(f"known-good {rc.known_good_run.run_id} ({rc.known_good_bundle.tag})")
    print(f"failing    {rc.failing_run.run_id} ({rc.failing_bundle.tag})")
    if not rc.has_change:
        print("\nNo versioned artifacts changed between them.")
        return 0
    print("\nChanges:")
    for d in rc.diffs:
        print(f"  {d.label}:")
        print(f"    - {d.old_detail or d.old}")
        print(f"    + {d.new_detail or d.new}")
    return 0


def _cmd_blast_radius(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    try:
        blast = compute_blast_radius(dataset, args.bundle, only_failures=args.only_failures)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Faulty bundle: {args.bundle}")
    print(f"  affected runs:    {blast.affected_run_count}")
    print(f"  affected users:   {blast.affected_user_count}")
    print(f"  failed runs:      {blast.failed_run_count}")
    if blast.window_iso:
        print(f"  exposure window:  {blast.window_iso[0]} -> {blast.window_iso[1]}")
    if blast.remediation_items:
        print("  downstream actions to review:")
        for item in blast.remediation_items:
            print(f"    - {item.run_id}: {item.action} -> {item.target} ({item.impacted_entity or '-'})")
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    if args.incident not in dataset.incidents:
        print(f"error: unknown incident {args.incident!r}", file=sys.stderr)
        return 2
    forensics = investigate(dataset, args.incident)
    out = render_json(forensics) if args.format == "json" else render_markdown(forensics)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        print(out)
    return 0


def _cmd_investigate(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    if args.incident not in dataset.incidents:
        print(f"error: unknown incident {args.incident!r}", file=sys.stderr)
        return 2
    forensics = investigate(dataset, args.incident)
    print(render_markdown(forensics))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aiforensics",
        description="Forensic engine for AI incidents: reconstruct, attribute, "
        "measure blast radius, and report.",
    )
    parser.add_argument("--version", action="version", version=f"aiforensics {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_rec = sub.add_parser("reconstruct", help="print a run's timeline and failure point")
    p_rec.add_argument("dataset")
    p_rec.add_argument("--run", required=True)
    p_rec.set_defaults(func=_cmd_reconstruct)

    p_diff = sub.add_parser("diff", help="diff a failing run against the last known-good version")
    p_diff.add_argument("dataset")
    p_diff.add_argument("--run", required=True)
    p_diff.set_defaults(func=_cmd_diff)

    p_blast = sub.add_parser("blast-radius", help="measure the blast radius of a faulty version bundle")
    p_blast.add_argument("dataset")
    p_blast.add_argument("--bundle", required=True)
    p_blast.add_argument("--only-failures", action="store_true", help="count only runs already marked failed")
    p_blast.set_defaults(func=_cmd_blast_radius)

    p_report = sub.add_parser("report", help="generate an audit-ready incident report")
    p_report.add_argument("dataset")
    p_report.add_argument("--incident", required=True)
    p_report.add_argument("--format", choices=["md", "json"], default="md")
    p_report.add_argument("-o", "--output", help="write to a file instead of stdout")
    p_report.set_defaults(func=_cmd_report)

    p_inv = sub.add_parser("investigate", help="run the full pipeline and print the report")
    p_inv.add_argument("dataset")
    p_inv.add_argument("--incident", required=True)
    p_inv.set_defaults(func=_cmd_investigate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
