"""Evidence-quality / completeness checks.

A forensic conclusion is only as trustworthy as the record it is drawn from. This
module inspects an evidence bundle for the kinds of gaps that would undermine a
reconstruction -- duplicate ids, clock skew, out-of-order events, dangling causal
links, and signs of incomplete instrumentation -- and reports them as *quality
findings* rather than hard errors.

The distinction matters: :mod:`aiforensics.loader` raises on structural problems
that make the data unusable (a run pointing at a missing bundle). The checks here
are softer -- the data loads fine, but a responder should know the reconstruction
rests on an imperfect record. Surfacing that honestly is the point; silently
reporting a confident timeline over incomplete evidence is the failure mode.

These checks do **not** prove the record is complete or truthful -- they cannot,
since the engine trusts whatever the instrumentation emitted. They catch the
detectable defects, and the report states plainly that completeness beyond these
checks is assumed.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Dataset, EventType, ExecutionRun


@dataclass(frozen=True)
class CompletenessFinding:
    code: str
    level: str  # "error" (reconstruction may be wrong) or "warn" (quality concern)
    run_id: str | None
    message: str


def _check_run(run: ExecutionRun) -> list[CompletenessFinding]:
    findings: list[CompletenessFinding] = []
    events = run.events  # raw recorded order, *not* re-sorted

    if not events:
        findings.append(
            CompletenessFinding("empty_run", "warn", run.run_id, "run records no events")
        )
        return findings

    if run.ended_at < run.started_at:
        findings.append(
            CompletenessFinding(
                "run_window_inverted", "error", run.run_id,
                f"ended_at {run.ended_at.isoformat()} precedes started_at {run.started_at.isoformat()}",
            )
        )

    # Duplicate event ids within the run.
    seen: set[str] = set()
    for e in events:
        if e.event_id in seen:
            findings.append(
                CompletenessFinding(
                    "duplicate_event_id", "error", run.run_id,
                    f"event id {e.event_id!r} appears more than once",
                )
            )
        seen.add(e.event_id)

    # Events whose timestamps fall outside the run's own window (clock skew).
    for e in events:
        if e.timestamp < run.started_at or e.timestamp > run.ended_at:
            findings.append(
                CompletenessFinding(
                    "event_outside_window", "warn", run.run_id,
                    f"event {e.event_id} at {e.timestamp.isoformat()} is outside the run window",
                )
            )

    # Recorded order should already be chronological; if sorting changes it, the
    # stream was recorded out of order (a sign of dropped/buffered events).
    if [e.event_id for e in events] != [e.event_id for e in run.ordered_events()]:
        findings.append(
            CompletenessFinding(
                "events_out_of_order", "warn", run.run_id,
                "recorded event order is not chronological",
            )
        )

    # Dangling causal links.
    ids = {e.event_id for e in events}
    for e in events:
        if e.parent_id is not None and e.parent_id not in ids:
            findings.append(
                CompletenessFinding(
                    "dangling_parent", "warn", run.run_id,
                    f"event {e.event_id} references unknown parent {e.parent_id}",
                )
            )

    # Signs of incomplete instrumentation around a consequential action.
    types = {e.type for e in events}
    if EventType.ACTION_EXECUTED in types:
        if EventType.MODEL_CALL not in types:
            findings.append(
                CompletenessFinding(
                    "action_without_model_call", "warn", run.run_id,
                    "an action executed but no model call was recorded -- instrumentation may be partial",
                )
            )
        if EventType.POLICY_CHECK not in types:
            findings.append(
                CompletenessFinding(
                    "action_without_policy_check", "warn", run.run_id,
                    "an action executed but no policy check was recorded -- no guard evidence",
                )
            )

    return findings


def validate_dataset(dataset: Dataset) -> list[CompletenessFinding]:
    """Return evidence-quality findings across the dataset (empty == clean)."""
    findings: list[CompletenessFinding] = []

    # Event ids should be unique across the whole dataset, not just within a run.
    global_seen: set[str] = set()
    for run in dataset.runs.values():
        for e in run.events:
            if e.event_id in global_seen:
                findings.append(
                    CompletenessFinding(
                        "duplicate_event_id_global", "error", run.run_id,
                        f"event id {e.event_id!r} is reused across runs",
                    )
                )
            global_seen.add(e.event_id)

    for run in sorted(dataset.runs.values(), key=lambda r: r.started_at):
        findings.extend(_check_run(run))

    return findings


def has_blocking_issues(findings: list[CompletenessFinding]) -> bool:
    """True if any finding is severe enough to cast doubt on the reconstruction."""
    return any(f.level == "error" for f in findings)
