"""Reporting & export: assemble the forensic findings into an audit-support
incident report.

This is the artifact that travels -- to an internal risk committee, an auditor,
or legal. It pulls together the reconstructed timeline, the candidate contributing
changes (version diff), the blast radius, and the logged response actions into a
single narrative, emitted as Markdown, JSON, or HTML.

Honesty about evidence basis is built in. Each section is labelled by how much
weight it can bear:

* **Observed** -- a direct record of what happened (the timeline).
* **Inferred (correlation)** -- the version artifacts that changed vs the last
  known-good run. This is *correlation, not proven causation*, and the known-good
  run is a heuristic baseline (the most recent prior success), not a controlled
  comparison.
* **Inferred (version scope)** -- runs sharing the faulty version. Same version
  implies *potential* exposure, not confirmed identical impact.

The report is audit-*support*: it organises reconstructed evidence to aid an audit
or review. It is not, by itself, a chain-of-custody system, and it relies on the
completeness of the underlying record (see the Evidence Quality section).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .blast_radius import BlastRadius, compute_blast_radius
from .diff import RootCause, analyse_root_cause
from .models import Dataset, Incident
from .reconstruct import Reconstruction, reconstruct_run
from .validate import CompletenessFinding, validate_dataset

_ROOT_CAUSE_CAVEAT = (
    "Correlation, not proven causation. These are the version artifacts that "
    "changed between the last known-good run and the failing run; the known-good "
    "run is a heuristic baseline (the most recent prior success), not a controlled "
    "comparison. Treat them as candidate contributing changes to investigate."
)


@dataclass
class IncidentForensics:
    """The full forensic picture for one incident -- the output of the pipeline."""

    incident: Incident
    reconstruction: Reconstruction
    root_cause: RootCause
    blast_radius: BlastRadius
    completeness: list[CompletenessFinding] = field(default_factory=list)


def investigate(dataset: Dataset, incident_id: str) -> IncidentForensics:
    """Run the end-to-end pipeline for an incident: reconstruct the primary run,
    surface candidate contributing changes vs the last known-good version, compute
    the blast radius, and assess the quality of the underlying evidence."""

    incident = dataset.incident(incident_id)
    primary_run = dataset.run(incident.primary_run_id)

    reconstruction = reconstruct_run(primary_run)
    root_cause = analyse_root_cause(dataset, primary_run)
    blast = compute_blast_radius(dataset, primary_run.version_bundle_id)
    completeness = validate_dataset(dataset)

    return IncidentForensics(
        incident=incident,
        reconstruction=reconstruction,
        root_cause=root_cause,
        blast_radius=blast,
        completeness=completeness,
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
    if rc.known_good_run is None or rc.known_good_bundle is None:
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
        f"`{rc.failing_bundle.tag}`. The following changed and are candidate "
        "contributing factors:",
        "",
        "| Artifact | Known-good | Failing |",
        "| -------- | ---------- | ------- |",
    ]
    for d in rc.diffs:
        old = d.old_detail or d.old
        new = d.new_detail or d.new
        lines.append(f"| {d.label} | {old} | {new} |")
    return lines


def _md_completeness(findings: list[CompletenessFinding]) -> list[str]:
    if not findings:
        return [
            "No evidence-quality issues detected by automated checks (duplicate ids, "
            "clock skew, ordering, dangling links, partial instrumentation).",
            "",
            "_Note: these checks catch detectable defects only. Completeness and "
            "truthfulness of the recorded evidence beyond them are assumed._",
        ]
    lines = ["| Level | Check | Run | Detail |", "| ----- | ----- | --- | ------ |"]
    for f in findings:
        lines.append(f"| {f.level} | {f.code} | {f.run_id or '-'} | {f.message} |")
    lines += [
        "",
        "_`error`-level findings cast doubt on the reconstruction itself; `warn` "
        "flags a quality concern. These checks catch detectable defects only._",
    ]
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

    lines += ["", "## 2. Execution Timeline", "", "_Evidence basis: observed._", ""]
    lines += _md_timeline(forensics.reconstruction)
    if forensics.reconstruction.failure_event is not None:
        fe = forensics.reconstruction.failure_event
        lines += ["", f"Failure point: **{fe.name}** ({fe.type.value})."]

    lines += [
        "",
        "## 3. Candidate Contributing Changes (Version Diff)",
        "",
        "_Evidence basis: inferred correlation._",
        "",
        f"> {_ROOT_CAUSE_CAVEAT}",
        "",
    ]
    lines += _md_root_cause(forensics.root_cause)

    lines += [
        "",
        "## 4. Blast Radius",
        "",
        "_Evidence basis: inferred from version scope. Same version implies "
        "potential exposure, not confirmed identical impact._",
        "",
    ]
    lines += _md_blast(forensics.blast_radius)

    lines += ["", "## 5. Response Action Log", ""]
    if inc.action_log:
        lines += ["| Time | Actor | Action | Detail |", "| ---- | ----- | ------ | ------ |"]
        for a in inc.action_log:
            lines.append(f"| {a.timestamp.isoformat()} | {a.actor} | {a.action} | {a.detail} |")
    else:
        lines.append("_No response actions logged._")

    lines += ["", "## 6. Evidence Quality", ""]
    lines += _md_completeness(forensics.completeness)

    lines += [
        "",
        "---",
        "",
        "_Generated by aiforensics. This report reconstructs an AI incident from an "
        "append-only evidence record to **support** an audit or review. It is not by "
        "itself a chain-of-custody record, and it relies on the completeness of the "
        "underlying evidence (see Evidence Quality). Sections are labelled by evidence "
        "basis: observed facts vs inferred correlation._",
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
            "basis": "inferred_correlation",
            "caveat": _ROOT_CAUSE_CAVEAT,
            "failing_bundle": rc.failing_bundle.tag,
            "known_good_bundle": rc.known_good_bundle.tag if rc.known_good_bundle else None,
            "known_good_run": rc.known_good_run.run_id if rc.known_good_run else None,
            "candidate_changes": [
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
        "evidence_quality": [
            {"level": f.level, "code": f.code, "run_id": f.run_id, "message": f.message}
            for f in forensics.completeness
        ],
        "disclaimer": (
            "Audit-support, not a chain-of-custody record. The timeline is observed; "
            "candidate contributing changes are inferred correlation, not proven "
            "causation; blast radius is version-scoped potential exposure. Findings "
            "rely on the completeness of the recorded evidence (see evidence_quality)."
        ),
    }


def render_json(forensics: IncidentForensics, *, indent: int = 2) -> str:
    return json.dumps(to_dict(forensics), indent=indent)


# --------------------------------------------------------------------------- #
# HTML rendering (zero-dependency, self-contained)
# --------------------------------------------------------------------------- #

def _esc(value: object) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


_HTML_STYLE = """
  body { font: 15px/1.5 -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
         max-width: 860px; margin: 2rem auto; padding: 0 1rem; color: #18181b; }
  h1 { font-size: 1.6rem; } h2 { margin-top: 2rem; font-size: 1.2rem;
       border-bottom: 1px solid #e4e4e7; padding-bottom: .3rem; }
  table { border-collapse: collapse; width: 100%; margin: .5rem 0; font-size: 14px; }
  th, td { border: 1px solid #e4e4e7; padding: .4rem .6rem; text-align: left; }
  th { background: #fafafa; }
  .meta { color: #52525b; } .fail { color: #b91c1c; font-weight: 600; }
  code { background: #f4f4f5; padding: .1rem .3rem; border-radius: .25rem; }
  footer { margin-top: 2rem; color: #71717a; font-size: 13px; }
""".strip()


def render_html(forensics: IncidentForensics) -> str:
    inc = forensics.incident
    recon = forensics.reconstruction
    rc = forensics.root_cause
    blast = forensics.blast_radius

    rows = []
    for e in recon.timeline:
        cls = ' class="fail"' if e.is_failure else ""
        rows.append(
            f"<tr{cls}><td>{e.index}</td><td class='meta'>{_esc(e.timestamp_iso)}</td>"
            f"<td>{_esc(e.type.value)}</td><td>{_esc(e.status.value)}</td><td>{_esc(e.detail)}</td></tr>"
        )
    timeline_table = (
        "<table><thead><tr><th>#</th><th>Time</th><th>Step</th><th>Status</th><th>Detail</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
    )

    if rc.known_good_run is None or rc.known_good_bundle is None:
        rc_html = "<p>No prior known-good run was available to diff against.</p>"
    elif not rc.has_change:
        rc_html = "<p>No versioned artifacts changed between the known-good and failing runs.</p>"
    else:
        diff_rows = "".join(
            f"<tr><td>{_esc(d.label)}</td><td>{_esc(d.old_detail or d.old)}</td>"
            f"<td>{_esc(d.new_detail or d.new)}</td></tr>"
            for d in rc.diffs
        )
        rc_html = (
            f"<p>Known-good <code>{_esc(rc.known_good_bundle.tag)}</code> &rarr; "
            f"failing <code>{_esc(rc.failing_bundle.tag)}</code>.</p>"
            "<table><thead><tr><th>Artifact</th><th>Known-good</th><th>Failing</th></tr></thead>"
            f"<tbody>{diff_rows}</tbody></table>"
        )

    window = blast.window_iso
    blast_html = (
        "<ul>"
        f"<li><b>Runs under faulty version:</b> {blast.affected_run_count}</li>"
        f"<li><b>Distinct users affected:</b> {blast.affected_user_count}</li>"
        f"<li><b>Runs with recorded failure:</b> {blast.failed_run_count}</li>"
        + (f"<li><b>Exposure window:</b> {_esc(window[0])} &rarr; {_esc(window[1])}</li>" if window else "")
        + "</ul>"
    )

    actions_html = "<p>No response actions logged.</p>"
    if inc.action_log:
        action_rows = "".join(
            f"<tr><td class='meta'>{_esc(a.timestamp.isoformat())}</td><td>{_esc(a.actor)}</td>"
            f"<td>{_esc(a.action)}</td><td>{_esc(a.detail)}</td></tr>"
            for a in inc.action_log
        )
        actions_html = (
            "<table><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Detail</th></tr></thead>"
            f"<tbody>{action_rows}</tbody></table>"
        )

    if not forensics.completeness:
        quality_html = (
            "<p>No evidence-quality issues detected by automated checks. "
            "<span class='meta'>These checks catch detectable defects only; "
            "completeness beyond them is assumed.</span></p>"
        )
    else:
        quality_rows = "".join(
            f"<tr><td>{_esc(f.level)}</td><td>{_esc(f.code)}</td>"
            f"<td>{_esc(f.run_id or '-')}</td><td>{_esc(f.message)}</td></tr>"
            for f in forensics.completeness
        )
        quality_html = (
            "<table><thead><tr><th>Level</th><th>Check</th><th>Run</th><th>Detail</th></tr></thead>"
            f"<tbody>{quality_rows}</tbody></table>"
        )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Incident Report {_esc(inc.incident_id)}</title>
<style>{_HTML_STYLE}</style></head><body>
<h1>Incident Report: {_esc(inc.title)}</h1>
<p class="meta">{_esc(inc.incident_id)} &middot; severity {_esc(inc.severity.value)} &middot;
status {_esc(inc.status.value)} &middot; owner {_esc(inc.owner)} &middot;
opened {_esc(inc.created_at.isoformat())}</p>
<h2>1. Summary</h2><p>{_esc(inc.summary or "No summary provided.")}</p>
<h2>2. Execution Timeline</h2><p class="meta">Evidence basis: observed.</p>{timeline_table}
<h2>3. Candidate Contributing Changes (Version Diff)</h2>
<p class="meta">Evidence basis: inferred correlation. {_esc(_ROOT_CAUSE_CAVEAT)}</p>{rc_html}
<h2>4. Blast Radius</h2><p class="meta">Evidence basis: inferred from version scope &mdash;
same version implies potential exposure, not confirmed identical impact.</p>{blast_html}
<h2>5. Response Action Log</h2>{actions_html}
<h2>6. Evidence Quality</h2>{quality_html}
<footer>Generated by aiforensics &mdash; reconstructed from an append-only evidence
record to <b>support</b> an audit or review. Not by itself a chain-of-custody record;
relies on the completeness of the underlying evidence. Sections are labelled by
evidence basis (observed vs inferred).</footer>
</body></html>"""
