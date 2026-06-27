"""Reporting & export: assemble the forensic findings into an audit-ready
incident report.

This is the artifact that travels -- to an internal risk committee, an auditor,
or legal. It pulls together the reconstructed timeline, the root-cause version
diff, the blast radius, and the logged response actions into a single defensible
narrative, emitted as Markdown or JSON.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .blast_radius import BlastRadius, compute_blast_radius
from .diff import RootCause, analyse_root_cause
from .models import Dataset, Incident
from .reconstruct import Reconstruction, reconstruct_run


@dataclass
class IncidentForensics:
    """The full forensic picture for one incident -- the output of the pipeline."""

    incident: Incident
    reconstruction: Reconstruction
    root_cause: RootCause
    blast_radius: BlastRadius


def investigate(dataset: Dataset, incident_id: str) -> IncidentForensics:
    """Run the end-to-end pipeline for an incident: reconstruct the primary run,
    attribute the root cause to a version change, and compute the blast radius."""

    incident = dataset.incident(incident_id)
    primary_run = dataset.run(incident.primary_run_id)

    reconstruction = reconstruct_run(primary_run)
    root_cause = analyse_root_cause(dataset, primary_run)
    blast = compute_blast_radius(dataset, primary_run.version_bundle_id)

    return IncidentForensics(
        incident=incident,
        reconstruction=reconstruction,
        root_cause=root_cause,
        blast_radius=blast,
    )


# --------------------------------------------------------------------------- #
# Markdown rendering
# --------------------------------------------------------------------------- #

def _md_timeline(recon: Reconstruction) -> list[str]:
    lines = ["| # | Time | Step | Status | Detail |", "| - | ---- | ---- | ------ | ------ |"]
    for entry in recon.timeline:
        marker = " **<-- failure**" if entry.is_failure else ""
        lines.append(
            f"| {entry.index} | {entry.timestamp_iso} | {entry.type.value} | "
            f"{entry.status.value}{marker} | {entry.detail} |"
        )
    return lines


def _md_root_cause(rc: RootCause) -> list[str]:
    if rc.known_good_run is None:
        return ["No prior known-good run was available to diff against."]
    if not rc.has_change:
        return [
            f"Failing run used `{rc.failing_bundle.tag}`; the last known-good run "
            f"`{rc.known_good_run.run_id}` used `{rc.known_good_bundle.tag}`. "
            "No versioned artifacts changed between them."
        ]
    lines = [
        f"Last known-good run `{rc.known_good_run.run_id}` ran under "
        f"`{rc.known_good_bundle.tag}`; the failing run ran under "
        f"`{rc.failing_bundle.tag}`. The following changed:",
        "",
        "| Artifact | Known-good | Failing |",
        "| -------- | ---------- | ------- |",
    ]
    for d in rc.diffs:
        old = d.old_detail or d.old
        new = d.new_detail or d.new
        lines.append(f"| {d.label} | {old} | {new} |")
    return lines


def _md_blast(blast: BlastRadius) -> list[str]:
    window = blast.window_iso
    lines = [
        f"- **Runs under faulty version:** {blast.affected_run_count}",
        f"- **Distinct users affected:** {blast.affected_user_count}",
        f"- **Runs with recorded failure:** {blast.failed_run_count}",
    ]
    if window:
        lines.append(f"- **Exposure window:** {window[0]} -> {window[1]}")
    if blast.remediation_items:
        lines += ["", "**Downstream actions requiring review:**", ""]
        lines += ["| Run | Action | Target | Entity |", "| --- | ------ | ------ | ------ |"]
        for item in blast.remediation_items:
            lines.append(
                f"| {item.run_id} | {item.action} | {item.target} | {item.impacted_entity or '-'} |"
            )
    return lines


def render_markdown(forensics: IncidentForensics) -> str:
    inc = forensics.incident
    lines: list[str] = [
        f"# Incident Report: {inc.title}",
        "",
        f"- **Incident ID:** {inc.incident_id}",
        f"- **Severity:** {inc.severity.value}",
        f"- **Status:** {inc.status.value}",
        f"- **Owner:** {inc.owner}",
        f"- **Opened:** {inc.created_at.isoformat()}",
        f"- **Primary run:** {inc.primary_run_id}",
    ]
    if inc.impacted_entities:
        lines.append(f"- **Impacted entities:** {', '.join(inc.impacted_entities)}")
    lines += ["", "## 1. Summary", "", inc.summary or "_No summary provided._"]

    lines += ["", "## 2. Execution Timeline", ""]
    lines += _md_timeline(forensics.reconstruction)
    if forensics.reconstruction.failure_event is not None:
        fe = forensics.reconstruction.failure_event
        lines += ["", f"Failure point: **{fe.name}** ({fe.type.value})."]

    lines += ["", "## 3. Root Cause (Version Diff)", ""]
    lines += _md_root_cause(forensics.root_cause)

    lines += ["", "## 4. Blast Radius", ""]
    lines += _md_blast(forensics.blast_radius)

    lines += ["", "## 5. Response Action Log", ""]
    if inc.action_log:
        lines += ["| Time | Actor | Action | Detail |", "| ---- | ----- | ------ | ------ |"]
        for a in inc.action_log:
            lines.append(f"| {a.timestamp.isoformat()} | {a.actor} | {a.action} | {a.detail} |")
    else:
        lines.append("_No response actions logged._")

    lines += [
        "",
        "---",
        "",
        "_Generated by aiforensics. This report is reconstructed from an "
        "append-only evidence record and is intended as audit-ready documentation "
        "of an AI incident._",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# JSON rendering
# --------------------------------------------------------------------------- #

def to_dict(forensics: IncidentForensics) -> dict[str, Any]:
    inc = forensics.incident
    rc = forensics.root_cause
    blast = forensics.blast_radius
    recon = forensics.reconstruction
    return {
        "incident": {
            "incident_id": inc.incident_id,
            "title": inc.title,
            "severity": inc.severity.value,
            "status": inc.status.value,
            "owner": inc.owner,
            "created_at": inc.created_at.isoformat(),
            "primary_run_id": inc.primary_run_id,
            "impacted_entities": inc.impacted_entities,
            "summary": inc.summary,
        },
        "timeline": [
            {
                "index": e.index,
                "timestamp": e.timestamp_iso,
                "type": e.type.value,
                "name": e.name,
                "status": e.status.value,
                "detail": e.detail,
            }
            for e in recon.timeline
        ],
        "failure_event": (
            None
            if recon.failure_event is None
            else {
                "event_id": recon.failure_event.event_id,
                "type": recon.failure_event.type.value,
                "name": recon.failure_event.name,
            }
        ),
        "root_cause": {
            "failing_bundle": rc.failing_bundle.tag,
            "known_good_bundle": rc.known_good_bundle.tag if rc.known_good_bundle else None,
            "changes": [
                {"artifact": d.label, "old": d.old_detail or d.old, "new": d.new_detail or d.new}
                for d in rc.diffs
            ],
        },
        "blast_radius": {
            "faulty_bundle_id": blast.faulty_bundle_id,
            "affected_run_count": blast.affected_run_count,
            "affected_user_count": blast.affected_user_count,
            "failed_run_count": blast.failed_run_count,
            "window": list(blast.window_iso) if blast.window_iso else None,
            "remediation_items": [
                {
                    "run_id": r.run_id,
                    "action": r.action,
                    "target": r.target,
                    "impacted_entity": r.impacted_entity,
                }
                for r in blast.remediation_items
            ],
        },
        "action_log": [
            {
                "timestamp": a.timestamp.isoformat(),
                "actor": a.actor,
                "action": a.action,
                "detail": a.detail,
            }
            for a in inc.action_log
        ],
    }


def render_json(forensics: IncidentForensics, *, indent: int = 2) -> str:
    return json.dumps(to_dict(forensics), indent=indent)
