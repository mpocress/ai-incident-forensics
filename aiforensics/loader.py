"""Load a JSON evidence bundle into the typed data model.

The on-disk format is a single JSON object with three arrays -- ``version_bundles``,
``runs`` (each carrying its own ``events``), and ``incidents``. Keeping ingest in
one place means the rest of the engine only ever sees validated dataclasses.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import (
    ActionLogEntry,
    Dataset,
    Event,
    EventStatus,
    EventType,
    ExecutionRun,
    Incident,
    IncidentStatus,
    Outcome,
    Severity,
    VersionBundle,
)


class DatasetError(ValueError):
    """Raised when an evidence bundle is malformed."""


def _ts(value: str, *, context: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise DatasetError(f"Invalid ISO timestamp {value!r} in {context}") from exc


def _require(obj: dict[str, Any], key: str, *, context: str) -> Any:
    if key not in obj:
        raise DatasetError(f"Missing required field {key!r} in {context}")
    return obj[key]


def _version_bundle(obj: dict[str, Any]) -> VersionBundle:
    bid = _require(obj, "bundle_id", context="version_bundle")
    return VersionBundle(
        bundle_id=bid,
        tag=obj.get("tag", bid),
        prompt_hash=_require(obj, "prompt_hash", context=f"bundle {bid}"),
        model_config_hash=_require(obj, "model_config_hash", context=f"bundle {bid}"),
        policy_hash=_require(obj, "policy_hash", context=f"bundle {bid}"),
        agent_config_hash=_require(obj, "agent_config_hash", context=f"bundle {bid}"),
        created_at=_ts(_require(obj, "created_at", context=f"bundle {bid}"), context=f"bundle {bid}"),
        details=obj.get("details", {}),
    )


def _event(obj: dict[str, Any], run_id: str) -> Event:
    eid = _require(obj, "event_id", context=f"event in run {run_id}")
    return Event(
        event_id=eid,
        run_id=run_id,
        type=EventType(_require(obj, "type", context=f"event {eid}")),
        timestamp=_ts(_require(obj, "timestamp", context=f"event {eid}"), context=f"event {eid}"),
        name=_require(obj, "name", context=f"event {eid}"),
        status=EventStatus(obj.get("status", "ok")),
        attributes=obj.get("attributes", {}),
        parent_id=obj.get("parent_id"),
    )


def _run(obj: dict[str, Any]) -> ExecutionRun:
    rid = _require(obj, "run_id", context="run")
    return ExecutionRun(
        run_id=rid,
        tenant_id=_require(obj, "tenant_id", context=f"run {rid}"),
        env=obj.get("env", "production"),
        request_id=_require(obj, "request_id", context=f"run {rid}"),
        actor=_require(obj, "actor", context=f"run {rid}"),
        channel=obj.get("channel", "unknown"),
        version_bundle_id=_require(obj, "version_bundle_id", context=f"run {rid}"),
        started_at=_ts(_require(obj, "started_at", context=f"run {rid}"), context=f"run {rid}"),
        ended_at=_ts(_require(obj, "ended_at", context=f"run {rid}"), context=f"run {rid}"),
        outcome=Outcome(_require(obj, "outcome", context=f"run {rid}")),
        events=[_event(e, rid) for e in obj.get("events", [])],
        impacted_entity=obj.get("impacted_entity"),
    )


def _action(obj: dict[str, Any]) -> ActionLogEntry:
    return ActionLogEntry(
        timestamp=_ts(_require(obj, "timestamp", context="action_log entry"), context="action_log entry"),
        actor=_require(obj, "actor", context="action_log entry"),
        action=_require(obj, "action", context="action_log entry"),
        detail=obj.get("detail", ""),
    )


def _incident(obj: dict[str, Any]) -> Incident:
    iid = _require(obj, "incident_id", context="incident")
    return Incident(
        incident_id=iid,
        title=_require(obj, "title", context=f"incident {iid}"),
        status=IncidentStatus(obj.get("status", "open")),
        severity=Severity(_require(obj, "severity", context=f"incident {iid}")),
        owner=_require(obj, "owner", context=f"incident {iid}"),
        created_at=_ts(_require(obj, "created_at", context=f"incident {iid}"), context=f"incident {iid}"),
        primary_run_id=_require(obj, "primary_run_id", context=f"incident {iid}"),
        run_ids=obj.get("run_ids", []),
        impacted_entities=obj.get("impacted_entities", []),
        action_log=[_action(a) for a in obj.get("action_log", [])],
        summary=obj.get("summary", ""),
    )


def load_dataset(source: str | Path | dict[str, Any]) -> Dataset:
    """Load an evidence bundle from a JSON file path or an already-parsed dict."""

    if isinstance(source, dict):
        raw = source
    else:
        path = Path(source)
        if not path.exists():
            raise DatasetError(f"Dataset file not found: {path}")
        raw = json.loads(path.read_text(encoding="utf-8"))

    bundles = [_version_bundle(b) for b in raw.get("version_bundles", [])]
    runs = [_run(r) for r in raw.get("runs", [])]
    incidents = [_incident(i) for i in raw.get("incidents", [])]

    dataset = Dataset(
        version_bundles={b.bundle_id: b for b in bundles},
        runs={r.run_id: r for r in runs},
        incidents={i.incident_id: i for i in incidents},
    )

    _validate_references(dataset)
    return dataset


def _validate_references(dataset: Dataset) -> None:
    """Catch dangling references early -- a run pointing at a missing bundle, or
    an incident pointing at a missing run -- so the engine never half-fails later."""

    for run in dataset.runs.values():
        if run.version_bundle_id not in dataset.version_bundles:
            raise DatasetError(
                f"Run {run.run_id} references unknown version bundle {run.version_bundle_id}"
            )
    for inc in dataset.incidents.values():
        if inc.primary_run_id not in dataset.runs:
            raise DatasetError(
                f"Incident {inc.incident_id} references unknown primary run {inc.primary_run_id}"
            )
        for rid in inc.run_ids:
            if rid not in dataset.runs:
                raise DatasetError(
                    f"Incident {inc.incident_id} references unknown run {rid}"
                )
