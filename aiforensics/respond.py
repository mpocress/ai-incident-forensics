"""Response actions: log mitigations against an incident, with attribution.

Every mitigation -- a prompt rollback, a tool kill-switch, routing to human
review -- becomes part of the incident's permanent record, so the *response*
itself is evidence of control ("rollback executed at 14:33 by X").

Scope note: this records the action and its attribution. In the full platform a
response would also *integrate* with the customer's feature-flag / config system
to actually execute the rollback or kill-switch. That integration is out of scope
for this core -- here we capture intent and evidence, not live control.
"""

from __future__ import annotations

from datetime import datetime

from .models import ActionLogEntry, Dataset, Incident, IncidentStatus

# Recognised mitigation actions and the incident status they imply.
KNOWN_ACTIONS: dict[str, IncidentStatus] = {
    "rollback_prompt": IncidentStatus.MITIGATED,
    "rollback_model": IncidentStatus.MITIGATED,
    "disable_tool": IncidentStatus.MITIGATED,
    "route_to_human_review": IncidentStatus.MITIGATED,
    "throttle_traffic": IncidentStatus.MITIGATED,
    "resolve": IncidentStatus.RESOLVED,
    "annotate": IncidentStatus.INVESTIGATING,
}


def log_response(
    dataset: Dataset,
    incident_id: str,
    *,
    action: str,
    actor: str,
    detail: str = "",
    now: datetime | None = None,
    advance_status: bool = True,
) -> Incident:
    """Append a mitigation action to an incident's action log.

    Returns the updated incident. Mutates the dataset in place so the caller can
    re-serialise it. Unknown action names are still recorded (the log is open),
    they just do not auto-advance the incident status.
    """

    incident = dataset.incident(incident_id)
    entry = ActionLogEntry(
        timestamp=now or datetime.now(),
        actor=actor,
        action=action,
        detail=detail,
    )
    incident.action_log.append(entry)

    if advance_status and action in KNOWN_ACTIONS:
        incident.status = KNOWN_ACTIONS[action]

    return incident
