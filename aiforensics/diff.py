"""Version diffing: answer "what changed since last known-good?".

After an incident the first question is always whether it correlates with a
recent change -- a prompt edit, a model swap, a loosened policy. This module
diffs the failing run's version bundle against the most recent successful run's
bundle and surfaces the exact fields that moved.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Dataset, ExecutionRun, Outcome, VersionBundle

# The hash fields that define a bundle's identity, paired with the human-readable
# key in ``details`` that explains them.
_HASH_FIELDS: list[tuple[str, str]] = [
    ("prompt_hash", "prompt"),
    ("model_config_hash", "model"),
    ("policy_hash", "policy"),
    ("agent_config_hash", "agent_config"),
]


@dataclass(frozen=True)
class FieldDiff:
    field: str  # e.g. "prompt_hash"
    label: str  # e.g. "prompt"
    old: str
    new: str
    old_detail: str
    new_detail: str

    @property
    def changed(self) -> bool:
        return self.old != self.new


def diff_bundles(known_good: VersionBundle, failing: VersionBundle) -> list[FieldDiff]:
    """Return the changed fields between two bundles (known-good -> failing)."""

    diffs: list[FieldDiff] = []
    for field_name, label in _HASH_FIELDS:
        old = getattr(known_good, field_name)
        new = getattr(failing, field_name)
        if old != new:
            diffs.append(
                FieldDiff(
                    field=field_name,
                    label=label,
                    old=old,
                    new=new,
                    old_detail=str(known_good.details.get(label, "")),
                    new_detail=str(failing.details.get(label, "")),
                )
            )
    return diffs


def find_last_known_good(
    dataset: Dataset, failing_run: ExecutionRun
) -> ExecutionRun | None:
    """The most recent successful run *before* the failing run that used a
    different version bundle -- i.e. the last good state we can diff against."""

    candidates = [
        r
        for r in dataset.runs.values()
        if r.outcome is Outcome.SUCCESS
        and r.started_at < failing_run.started_at
        and r.version_bundle_id != failing_run.version_bundle_id
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda r: r.started_at)


@dataclass
class RootCause:
    failing_run: ExecutionRun
    known_good_run: ExecutionRun | None
    failing_bundle: VersionBundle
    known_good_bundle: VersionBundle | None
    diffs: list[FieldDiff]

    @property
    def has_change(self) -> bool:
        return bool(self.diffs)


def analyse_root_cause(dataset: Dataset, failing_run: ExecutionRun) -> RootCause:
    """Correlate a failing run with the last known-good version state."""

    failing_bundle = dataset.bundle(failing_run.version_bundle_id)
    known_good_run = find_last_known_good(dataset, failing_run)
    if known_good_run is None:
        return RootCause(failing_run, None, failing_bundle, None, [])

    known_good_bundle = dataset.bundle(known_good_run.version_bundle_id)
    diffs = diff_bundles(known_good_bundle, failing_bundle)
    return RootCause(
        failing_run=failing_run,
        known_good_run=known_good_run,
        failing_bundle=failing_bundle,
        known_good_bundle=known_good_bundle,
        diffs=diffs,
    )
