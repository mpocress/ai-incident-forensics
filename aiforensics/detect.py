"""Detection: turn raw runs into structured incident records.

The platform's key difference from raw alerting is that *detection creates a
structured incident*, not just a notification. This module applies a small set of
rule-based detectors to a dataset and emits first-class :class:`Incident` objects.

The rules here are intentionally simple and explainable -- a quiet, high-impact
semantic failure is exactly the kind of thing that should produce an incident
even though nothing "errored". Heavier ML/anomaly detection is out of scope.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .models import (
    EventStatus,
    EventType,
    ExecutionRun,
    Incident,
    IncidentStatus,
    Outcome,
    Severity,
)


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    reason: str


# A rule inspects one run and returns a Finding if it fires.
Rule = Callable[[ExecutionRun], "Finding | None"]


def _rule_control_gap(run: ExecutionRun) -> Finding | None:
    """An action executed *after* a policy check failed -- the guard fired but
    did not block. The most serious pattern: a known-bad decision shipped."""
    events = run.ordered_events()
    policy_failed = False
    for event in events:
        if event.type is EventType.POLICY_CHECK and event.status is EventStatus.FAIL:
            policy_failed = True
        elif event.type is EventType.ACTION_EXECUTED and policy_failed:
            return Finding(
                "control_gap",
                Severity.HIGH,
                f"action '{event.attributes.get('action', event.name)}' executed after a failed policy check",
            )
    return None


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


# Ordered by priority: the first rule to fire wins for a given run, so the most
# serious explanation is the one attached to the incident.
RULES: list[Rule] = [_rule_control_gap, _rule_policy_violation, _rule_run_failure]


def evaluate_run(run: ExecutionRun) -> Finding | None:
    for rule in RULES:
        finding = rule(run)
        if finding is not None:
            return finding
    return None


def _title_for(finding: Finding, run: ExecutionRun) -> str:
    return {
        "control_gap": "Action executed despite a failed policy check",
        "policy_violation": "Policy check failed during run",
        "run_failure": "Run completed with a failure outcome",
        "run_error": "Run raised an error",
    }.get(finding.rule_id, "Detected AI incident")


def detect_incidents(
    dataset, *, owner: str = "auto-detector", now: datetime | None = None
) -> list[Incident]:
    """Scan every run and emit an incident for each that trips a rule."""
    created_at = now or datetime.now()
    incidents: list[Incident] = []
    for run in sorted(dataset.runs.values(), key=lambda r: r.started_at):
        finding = evaluate_run(run)
        if finding is None:
            continue
        incidents.append(
            Incident(
                incident_id=f"DET-{run.run_id}",
                title=_title_for(finding, run),
                status=IncidentStatus.OPEN,
                severity=finding.severity,
                owner=owner,
                created_at=created_at,
                primary_run_id=run.run_id,
                run_ids=[run.run_id],
                impacted_entities=[run.impacted_entity] if run.impacted_entity else [],
                summary=f"[{finding.rule_id}] {finding.reason}.",
            )
        )
    return incidents
