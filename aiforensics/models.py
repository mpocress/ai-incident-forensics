"""Core data model for AI incident forensics.

These primitives mirror the platform's "system of record" design: an immutable,
append-only record of what an AI system actually did, structured enough to
reconstruct a failure, correlate it with a version change, and evidence the
response afterward.

Everything here is plain stdlib (dataclasses + enums) so the engine has zero
runtime dependencies and can be embedded in a library, a CLI, or a service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class EventType(str, Enum):
    """The decision-relevant steps captured for a single AI run.

    Traditional logs capture system events; these capture *semantic* events --
    the prompt that was rendered, the model that answered, the tool that acted,
    the policy that did (or did not) fire.
    """

    PROMPT_RENDER = "PROMPT_RENDER"
    MODEL_CALL = "MODEL_CALL"
    TOOL_CALL = "TOOL_CALL"
    POLICY_CHECK = "POLICY_CHECK"
    ACTION_EXECUTED = "ACTION_EXECUTED"
    ERROR = "ERROR"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    HUMAN_OVERRIDE = "HUMAN_OVERRIDE"


class EventStatus(str, Enum):
    OK = "ok"
    FAIL = "fail"


class Outcome(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(str, Enum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATED = "mitigated"
    RESOLVED = "resolved"


@dataclass(frozen=True)
class VersionBundle:
    """A snapshot of every versioned artifact that was active for a run.

    AI systems are highly version-sensitive: prompts are iterated, models are
    swapped, policies are tuned. The bundle ties a run to the *exact* set of
    versions in force, so a failure can be attributed to a specific change.
    """

    bundle_id: str
    tag: str  # human-readable, e.g. "refund-agent@1.7.2"
    prompt_hash: str
    model_config_hash: str
    policy_hash: str
    agent_config_hash: str
    created_at: datetime
    # Human-readable detail behind the hashes (prompt text, model id, params...).
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Event:
    """A single append-only fact about what happened during a run."""

    event_id: str
    run_id: str
    type: EventType
    timestamp: datetime
    name: str
    status: EventStatus = EventStatus.OK
    attributes: dict[str, Any] = field(default_factory=dict)
    # Optional causal parent; when absent, the run reads as a linear chain.
    parent_id: str | None = None


@dataclass
class ExecutionRun:
    """One end-to-end execution of the AI system for a single request."""

    run_id: str
    tenant_id: str
    env: str
    request_id: str
    actor: str  # who/what triggered it (hashed user id, service name)
    channel: str
    version_bundle_id: str
    started_at: datetime
    ended_at: datetime
    outcome: Outcome
    events: list[Event] = field(default_factory=list)
    # The real-world entity the run touched (e.g. the account a refund hit).
    impacted_entity: str | None = None

    def ordered_events(self) -> list[Event]:
        return sorted(self.events, key=lambda e: e.timestamp)


@dataclass(frozen=True)
class ActionLogEntry:
    """A mitigation or response action, logged for evidence of control."""

    timestamp: datetime
    actor: str
    action: str
    detail: str = ""


@dataclass
class Incident:
    """A first-class AI incident: the wrapper that turns a bad run into a
    tracked, owned, auditable object."""

    incident_id: str
    title: str
    status: IncidentStatus
    severity: Severity
    owner: str
    created_at: datetime
    primary_run_id: str
    run_ids: list[str] = field(default_factory=list)
    impacted_entities: list[str] = field(default_factory=list)
    action_log: list[ActionLogEntry] = field(default_factory=list)
    summary: str = ""


@dataclass
class Dataset:
    """An in-memory evidence store: runs, the versions behind them, and the
    incidents that reference them. In production this is an append-only ledger;
    here it loads from a JSON bundle."""

    version_bundles: dict[str, VersionBundle] = field(default_factory=dict)
    runs: dict[str, ExecutionRun] = field(default_factory=dict)
    incidents: dict[str, Incident] = field(default_factory=dict)

    def run(self, run_id: str) -> ExecutionRun:
        return self.runs[run_id]

    def bundle(self, bundle_id: str) -> VersionBundle:
        return self.version_bundles[bundle_id]

    def incident(self, incident_id: str) -> Incident:
        return self.incidents[incident_id]

    def runs_using_bundle(self, bundle_id: str) -> list[ExecutionRun]:
        return [r for r in self.runs.values() if r.version_bundle_id == bundle_id]
