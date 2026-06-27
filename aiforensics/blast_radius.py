"""Blast-radius analysis: once a faulty version is identified, work out who else
it touched.

This is the semantic question infrastructure tooling cannot answer: not "how many
requests errored" but "how many runs executed under the faulty prompt, how many
distinct users were affected, over what window, and which downstream actions now
need remediation".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .models import Dataset, EventType, ExecutionRun, Outcome


@dataclass(frozen=True)
class RemediationItem:
    """A real-world action taken by an affected run that may need reversing."""

    run_id: str
    action: str
    target: str
    impacted_entity: str | None


@dataclass
class BlastRadius:
    faulty_bundle_id: str
    affected_runs: list[ExecutionRun] = field(default_factory=list)
    remediation_items: list[RemediationItem] = field(default_factory=list)

    @property
    def affected_run_count(self) -> int:
        return len(self.affected_runs)

    @property
    def affected_user_count(self) -> int:
        return len({r.actor for r in self.affected_runs})

    @property
    def failed_run_count(self) -> int:
        return sum(1 for r in self.affected_runs if r.outcome is Outcome.FAILURE)

    @property
    def window(self) -> tuple[datetime, datetime] | None:
        if not self.affected_runs:
            return None
        starts = [r.started_at for r in self.affected_runs]
        ends = [r.ended_at for r in self.affected_runs]
        return (min(starts), max(ends))

    @property
    def window_iso(self) -> tuple[str, str] | None:
        w = self.window
        return (w[0].isoformat(), w[1].isoformat()) if w else None


def _remediation_items(run: ExecutionRun) -> list[RemediationItem]:
    """Extract the concrete actions a run executed -- these are what a responder
    may need to reverse (a refund issued, a record written, an email sent)."""

    items: list[RemediationItem] = []
    for event in run.ordered_events():
        if event.type is EventType.ACTION_EXECUTED:
            items.append(
                RemediationItem(
                    run_id=run.run_id,
                    action=str(event.attributes.get("action", event.name)),
                    target=str(event.attributes.get("target", "?")),
                    impacted_entity=run.impacted_entity,
                )
            )
    return items


def compute_blast_radius(
    dataset: Dataset,
    faulty_bundle_id: str,
    *,
    only_failures: bool = False,
) -> BlastRadius:
    """Compute the blast radius of a faulty version bundle across the dataset.

    By default every run that executed under the faulty bundle is in scope, since
    a quiet failure can look successful. Set ``only_failures`` to narrow to runs
    whose outcome was already recorded as a failure.
    """

    if faulty_bundle_id not in dataset.version_bundles:
        raise KeyError(f"Unknown version bundle: {faulty_bundle_id}")

    runs = dataset.runs_using_bundle(faulty_bundle_id)
    if only_failures:
        runs = [r for r in runs if r.outcome is Outcome.FAILURE]

    runs.sort(key=lambda r: r.started_at)

    remediation: list[RemediationItem] = []
    for run in runs:
        remediation.extend(_remediation_items(run))

    return BlastRadius(
        faulty_bundle_id=faulty_bundle_id,
        affected_runs=runs,
        remediation_items=remediation,
    )
