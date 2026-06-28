"""Detection: turn raw runs into structured incident records.

The platform's key difference from raw alerting is that *detection creates a
structured incident*, not just a notification. This module applies a small set of
rule-based detectors to a dataset and emits first-class :class:`Incident` objects.

The rules here are intentionally simple and explainable -- a quiet, high-impact
semantic failure is exactly the kind of thing that should produce an incident
even though nothing "errored". Heavier ML/anomaly detection is out of scope.

Two design choices matter for honesty:

* **Enforcement-aware, not order-only.** A failed ``POLICY_CHECK`` followed by an
  ``ACTION_EXECUTED`` is *not* automatically a bypass -- the check may be advisory.
  The control-gap rules read the check's recorded ``enforcement`` mode (and, where
  available, confirm the action acted on the same subject the check flagged) so the
  severity reflects what actually happened rather than mere event ordering. When the
  enforcement mode is not recorded, the finding says so explicitly: the bypass is
  *inferred from order*, not observed.
* **All contributing findings, not first-wins.** Forensics wants every contributing
  factor, so :func:`evaluate_run` returns the full (severity-ordered) list. The most
  severe becomes the incident's headline; the rest are retained in the summary.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .models import (
    Event,
    EventStatus,
    EventType,
    ExecutionRun,
    Incident,
    IncidentStatus,
    Outcome,
    Severity,
)

# Enforcement modes (as recorded on a POLICY_CHECK's attributes) that are meant to
# *stop* an action. Anything else -- warn, advisory, monitor, log, off -- is
# non-blocking, so an action proceeding past it is a control gap by design.
BLOCKING_MODES = {"block", "blocking", "enforce", "deny", "hard"}

_SEVERITY_ORDER = {
    Severity.LOW: 0,
    Severity.MEDIUM: 1,
    Severity.HIGH: 2,
    Severity.CRITICAL: 3,
}


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    reason: str


def _failed_policy_then_action(run: ExecutionRun) -> tuple[Event, Event] | None:
    """Return ``(failed_policy_check, action)`` if an action executed *after* a
    failed policy check in the same run, else ``None``."""
    failed_policy: Event | None = None
    for event in run.ordered_events():
        if event.type is EventType.POLICY_CHECK and event.status is EventStatus.FAIL:
            failed_policy = event
        elif event.type is EventType.ACTION_EXECUTED and failed_policy is not None:
            return failed_policy, event
    return None


def _subject_linked(policy: Event, action: Event) -> bool:
    """True when the action demonstrably acted on the same subject the failed check
    flagged -- raising confidence that this is a real bypass rather than an
    unrelated check that happened to precede an unrelated action."""
    subject = (
        policy.attributes.get("refund_target")
        or policy.attributes.get("subject")
        or policy.attributes.get("target")
    )
    action_target = action.attributes.get("target")
    return subject is not None and action_target is not None and subject == action_target


def _rule_control_gap(run: ExecutionRun) -> Finding | None:
    """An action executed after a policy check failed. Severity depends on the
    check's enforcement mode -- the most serious case is a *blocking* control that
    failed to block."""
    pair = _failed_policy_then_action(run)
    if pair is None:
        return None
    policy, action = pair

    enforcement = str(policy.attributes.get("enforcement", "")).strip().lower()
    rule_name = policy.attributes.get("rule_id", policy.name)
    action_name = action.attributes.get("action", action.name)
    link_note = " on the same subject the check flagged" if _subject_linked(policy, action) else ""

    if enforcement in BLOCKING_MODES:
        return Finding(
            "blocking_control_bypassed",
            Severity.CRITICAL,
            f"action '{action_name}' executed{link_note} despite policy '{rule_name}' "
            f"failing under blocking enforcement ('{enforcement}') -- a control that "
            "should have stopped it did not",
        )
    if enforcement:
        return Finding(
            "control_gap",
            Severity.HIGH,
            f"action '{action_name}' executed{link_note} after policy '{rule_name}' "
            f"failed, but enforcement was advisory ('{enforcement}') so nothing blocked it",
        )
    # Enforcement mode was not recorded: we can only infer a bypass from event
    # order, which is weaker evidence. Say so plainly.
    return Finding(
        "control_gap",
        Severity.HIGH,
        f"action '{action_name}' executed{link_note} after policy '{rule_name}' failed; "
        "enforcement mode was not recorded, so the bypass is inferred from event order",
    )


def _rule_policy_violation(run: ExecutionRun) -> Finding | None:
    """Any failed policy check, even if no action followed."""
    for event in run.ordered_events():
        if event.type is EventType.POLICY_CHECK and event.status is EventStatus.FAIL:
            return Finding(
                "policy_violation",
                Severity.MEDIUM,
                f"policy '{event.attributes.get('rule_id', event.name)}' returned fail",
            )
    return None


def _rule_run_failure(run: ExecutionRun) -> Finding | None:
    """The run recorded a failure outcome or an error event."""
    if run.outcome is Outcome.FAILURE:
        return Finding("run_failure", Severity.MEDIUM, "run outcome recorded as failure")
    for event in run.ordered_events():
        if event.type is EventType.ERROR:
            return Finding("run_error", Severity.MEDIUM, f"error event: {event.name}")
    return None


def evaluate_run(run: ExecutionRun) -> list[Finding]:
    """Return *all* contributing findings for a run, most-severe first.

    A control-gap finding already implies a failed policy check, so the standalone
    ``policy_violation`` is only added when no control-gap fired -- otherwise it is
    redundant noise. ``run_failure`` is an independent dimension and is always kept.
    """
    findings: list[Finding] = []

    control_gap = _rule_control_gap(run)
    if control_gap is not None:
        findings.append(control_gap)

    policy_violation = _rule_policy_violation(run)
    if policy_violation is not None and control_gap is None:
        findings.append(policy_violation)

    run_failure = _rule_run_failure(run)
    if run_failure is not None:
        findings.append(run_failure)

    findings.sort(key=lambda f: _SEVERITY_ORDER[f.severity], reverse=True)
    return findings


def primary_finding(run: ExecutionRun) -> Finding | None:
    """The single most severe finding for a run, or ``None`` if it is clean."""
    findings = evaluate_run(run)
    return findings[0] if findings else None


def _title_for(finding: Finding) -> str:
    return {
        "blocking_control_bypassed": "Action executed despite a blocking policy control",
        "control_gap": "Action executed despite a failed policy check",
        "policy_violation": "Policy check failed during run",
        "run_failure": "Run completed with a failure outcome",
        "run_error": "Run raised an error",
    }.get(finding.rule_id, "Detected AI incident")


def detect_incidents(
    dataset, *, owner: str = "auto-detector", now: datetime | None = None
) -> list[Incident]:
    """Scan every run and emit an incident for each that trips one or more rules.

    The incident's severity and title come from the most severe finding; every
    finding is preserved in the summary so multiple contributing factors are not
    hidden behind a single explanation.
    """
    created_at = now or datetime.now()
    incidents: list[Incident] = []
    for run in sorted(dataset.runs.values(), key=lambda r: r.started_at):
        findings = evaluate_run(run)
        if not findings:
            continue
        primary = findings[0]
        summary = "; ".join(f"[{f.rule_id}] {f.reason}" for f in findings) + "."
        incidents.append(
            Incident(
                incident_id=f"DET-{run.run_id}",
                title=_title_for(primary),
                status=IncidentStatus.OPEN,
                severity=primary.severity,
                owner=owner,
                created_at=created_at,
                primary_run_id=run.run_id,
                run_ids=[run.run_id],
                impacted_entities=[run.impacted_entity] if run.impacted_entity else [],
                summary=summary,
            )
        )
    return incidents
