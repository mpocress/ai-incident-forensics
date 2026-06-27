"""Serialise the typed model back to the JSON evidence-bundle format.

The inverse of :mod:`aiforensics.loader`. Needed wherever the engine *produces*
or *mutates* a dataset rather than just reading one -- the instrumentation SDK
(which records new runs), the detector (which appends incidents), and the
``respond`` command (which appends mitigation actions).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import (
    ActionLogEntry,
    Dataset,
    Event,
    ExecutionRun,
    Incident,
    VersionBundle,
)


def event_to_dict(event: Event) -> dict[str, Any]:
    out: dict[str, Any] = {
        "event_id": event.event_id,
        "type": event.type.value,
        "timestamp": event.timestamp.isoformat(),
        "name": event.name,
        "status": event.status.value,
        "attributes": event.attributes,
    }
    if event.parent_id is not None:
        out["parent_id"] = event.parent_id
    return out


def bundle_to_dict(bundle: VersionBundle) -> dict[str, Any]:
    return {
        "bundle_id": bundle.bundle_id,
        "tag": bundle.tag,
        "prompt_hash": bundle.prompt_hash,
        "model_config_hash": bundle.model_config_hash,
        "policy_hash": bundle.policy_hash,
        "agent_config_hash": bundle.agent_config_hash,
        "created_at": bundle.created_at.isoformat(),
        "details": bundle.details,
    }


def run_to_dict(run: ExecutionRun) -> dict[str, Any]:
    out: dict[str, Any] = {
        "run_id": run.run_id,
        "tenant_id": run.tenant_id,
        "env": run.env,
        "request_id": run.request_id,
        "actor": run.actor,
        "channel": run.channel,
        "version_bundle_id": run.version_bundle_id,
        "started_at": run.started_at.isoformat(),
        "ended_at": run.ended_at.isoformat(),
        "outcome": run.outcome.value,
        "events": [event_to_dict(e) for e in run.ordered_events()],
    }
    if run.impacted_entity is not None:
        out["impacted_entity"] = run.impacted_entity
    return out


def action_to_dict(action: ActionLogEntry) -> dict[str, Any]:
    return {
        "timestamp": action.timestamp.isoformat(),
        "actor": action.actor,
        "action": action.action,
        "detail": action.detail,
    }


def incident_to_dict(incident: Incident) -> dict[str, Any]:
    return {
        "incident_id": incident.incident_id,
        "title": incident.title,
        "status": incident.status.value,
        "severity": incident.severity.value,
        "owner": incident.owner,
        "created_at": incident.created_at.isoformat(),
        "primary_run_id": incident.primary_run_id,
        "run_ids": incident.run_ids,
        "impacted_entities": incident.impacted_entities,
        "action_log": [action_to_dict(a) for a in incident.action_log],
        "summary": incident.summary,
    }


def dataset_to_dict(dataset: Dataset) -> dict[str, Any]:
    return {
        "version_bundles": [bundle_to_dict(b) for b in dataset.version_bundles.values()],
        "runs": [run_to_dict(r) for r in dataset.runs.values()],
        "incidents": [incident_to_dict(i) for i in dataset.incidents.values()],
    }


def dumps_dataset(dataset: Dataset, *, indent: int = 2) -> str:
    return json.dumps(dataset_to_dict(dataset), indent=indent)


def dump_dataset(dataset: Dataset, path: str | Path, *, indent: int = 2) -> None:
    Path(path).write_text(dumps_dataset(dataset, indent=indent), encoding="utf-8")
