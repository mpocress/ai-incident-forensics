"""Command-line interface for aiforensics.

    aiforensics reconstruct  DATASET --run RUN_ID
    aiforensics diff         DATASET --run RUN_ID
    aiforensics blast-radius DATASET --bundle BUNDLE_ID
    aiforensics detect       DATASET [-o FILE]
    aiforensics validate     DATASET                  # evidence-quality checks
    aiforensics respond      DATASET --incident INC_ID --action A --actor WHO [-o FILE]
    aiforensics report       DATASET --incident INC_ID [--format md|json|html] [-o FILE]
    aiforensics investigate  DATASET --incident INC_ID   # full pipeline -> stdout
    aiforensics seal         DATASET [-o LEDGER]
    aiforensics verify       LEDGER [--expect-head HASH]

The ``investigate`` command is the headline: point it at an evidence bundle and
an incident id and it prints the audit-support report.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .blast_radius import compute_blast_radius
from .detect import detect_incidents
from .diff import analyse_root_cause
from .ledger import chain_head, dump_ledger, load_ledger, seal_dataset, verify_chain
from .loader import DatasetError, load_dataset
from .reconstruct import reconstruct_run
from .report import investigate, render_html, render_json, render_markdown
from .respond import log_response
from .serialize import dump_dataset
from .validate import validate_dataset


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
    if rc.known_good_run is None or rc.known_good_bundle is None:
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


def _cmd_detect(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    incidents = detect_incidents(dataset)
    if not incidents:
        print("No incidents detected.")
        return 0
    print(f"Detected {len(incidents)} incident(s):")
    for inc in incidents:
        print(f"  {inc.incident_id}  [{inc.severity.value}]  {inc.title}  ({inc.primary_run_id})")
        print(f"      {inc.summary}")
    if args.output:
        for inc in incidents:
            dataset.incidents[inc.incident_id] = inc
        dump_dataset(dataset, args.output)
        print(f"\nwrote dataset with detected incidents to {args.output}")
    return 0


def _cmd_respond(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    if args.incident not in dataset.incidents:
        print(f"error: unknown incident {args.incident!r}", file=sys.stderr)
        return 2
    incident = log_response(
        dataset, args.incident, action=args.action, actor=args.actor, detail=args.detail or ""
    )
    print(f"logged '{args.action}' by {args.actor} on {incident.incident_id} (status: {incident.status.value})")
    if args.output:
        dump_dataset(dataset, args.output)
        print(f"wrote updated dataset to {args.output}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    findings = validate_dataset(dataset)
    if not findings:
        print("OK  no evidence-quality issues detected (checks are best-effort).")
        return 0
    errors = sum(1 for f in findings if f.level == "error")
    print(f"{len(findings)} evidence-quality finding(s); {errors} error-level:")
    for f in findings:
        print(f"  [{f.level}] {f.code}  ({f.run_id or '-'}): {f.message}")
    # error-level findings cast doubt on the reconstruction; signal via exit code.
    return 1 if errors else 0


def _cmd_seal(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    entries = seal_dataset(dataset)
    head = chain_head(entries)
    if args.output:
        dump_ledger(entries, args.output)
        print(f"sealed {len(entries)} events into {args.output}")
    else:
        for e in entries:
            print(f"[{e.index}] {e.event_id}  {e.entry_hash[:16]}...")
    print(f"chain head: {head}")
    print("anchor this head externally (out-of-band / WORM) so the ledger cannot be "
          "silently rewritten and re-sealed; verify later with --expect-head.")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    entries = load_ledger(args.ledger)
    result = verify_chain(entries, expect_head=args.expect_head)
    if result.ok:
        suffix = " and head matches anchor" if args.expect_head else ""
        print(f"OK  chain intact ({result.entry_count} entries){suffix}")
        print(f"chain head: {chain_head(entries)}")
        return 0
    print(f"TAMPERED  {result.message}", file=sys.stderr)
    return 1


def _cmd_report(args: argparse.Namespace) -> int:
    dataset = _load(args.dataset)
    if args.incident not in dataset.incidents:
        print(f"error: unknown incident {args.incident!r}", file=sys.stderr)
        return 2
    forensics = investigate(dataset, args.incident)
    renderers = {"json": render_json, "html": render_html, "md": render_markdown}
    out = renderers[args.format](forensics)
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

    p_detect = sub.add_parser("detect", help="scan runs and emit structured incidents")
    p_detect.add_argument("dataset")
    p_detect.add_argument("-o", "--output", help="write dataset with detected incidents to a file")
    p_detect.set_defaults(func=_cmd_detect)

    p_validate = sub.add_parser("validate", help="run evidence-quality / completeness checks")
    p_validate.add_argument("dataset")
    p_validate.set_defaults(func=_cmd_validate)

    p_respond = sub.add_parser("respond", help="log a mitigation action against an incident")
    p_respond.add_argument("dataset")
    p_respond.add_argument("--incident", required=True)
    p_respond.add_argument("--action", required=True, help="e.g. rollback_prompt, route_to_human_review")
    p_respond.add_argument("--actor", required=True)
    p_respond.add_argument("--detail", help="free-text detail")
    p_respond.add_argument("-o", "--output", help="write the updated dataset to a file")
    p_respond.set_defaults(func=_cmd_respond)

    p_report = sub.add_parser("report", help="generate an audit-support incident report")
    p_report.add_argument("dataset")
    p_report.add_argument("--incident", required=True)
    p_report.add_argument("--format", choices=["md", "json", "html"], default="md")
    p_report.add_argument("-o", "--output", help="write to a file instead of stdout")
    p_report.set_defaults(func=_cmd_report)

    p_seal = sub.add_parser("seal", help="seal a dataset's events into a tamper-evident hash chain")
    p_seal.add_argument("dataset")
    p_seal.add_argument("-o", "--output", help="write the sealed ledger to a file")
    p_seal.set_defaults(func=_cmd_seal)

    p_verify = sub.add_parser("verify", help="verify a sealed ledger has not been tampered with")
    p_verify.add_argument("ledger")
    p_verify.add_argument(
        "--expect-head",
        help="expected chain head hash from a trusted out-of-band anchor; fails if it does not match",
    )
    p_verify.set_defaults(func=_cmd_verify)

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
