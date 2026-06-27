"""Reconstruction engine: turn an append-only event stream into the thing humans
actually need after a failure -- an ordered timeline and an execution graph, with
the failure point identified.

This is the heart of the platform. Infrastructure monitoring can tell you a run
returned ``200 OK``; reconstruction tells you the agent rendered prompt v1.7.2,
called the refund tool with the wrong account id, and that the policy check that
should have caught it never fired.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Event, EventStatus, EventType, ExecutionRun


@dataclass(frozen=True)
class TimelineEntry:
    """One step in the human-readable narrative of a run."""

    index: int
    timestamp_iso: str
    type: EventType
    name: str
    status: EventStatus
    detail: str

    @property
    def is_failure(self) -> bool:
        return self.status is EventStatus.FAIL


@dataclass
class ExecutionGraph:
    """Nodes are events; edges are causal (parent -> child) or, where no parent
    is declared, the sequential order of execution."""

    nodes: list[Event] = field(default_factory=list)
    edges: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Reconstruction:
    run: ExecutionRun
    timeline: list[TimelineEntry]
    graph: ExecutionGraph
    failure_event: Event | None
    action_event: Event | None

    @property
    def failed(self) -> bool:
        return self.failure_event is not None


def _summarise(event: Event) -> str:
    """Render a compact, decision-relevant one-liner for an event."""

    attrs = event.attributes
    if event.type is EventType.PROMPT_RENDER:
        return f"template={attrs.get('template', '?')} prompt_hash={attrs.get('prompt_hash', '?')}"
    if event.type is EventType.MODEL_CALL:
        return f"model={attrs.get('model', '?')} tokens={attrs.get('tokens', '?')}"
    if event.type is EventType.TOOL_CALL:
        args = attrs.get("args", {})
        return f"tool={attrs.get('tool', event.name)} args={args}"
    if event.type is EventType.POLICY_CHECK:
        result = attrs.get("result", "?")
        return f"rule={attrs.get('rule_id', '?')} result={result}"
    if event.type is EventType.ACTION_EXECUTED:
        return f"action={attrs.get('action', event.name)} target={attrs.get('target', '?')}"
    if event.type is EventType.ERROR:
        return f"class={attrs.get('error_class', '?')} message={attrs.get('message', '')}"
    return attrs.get("detail", "")


def _build_graph(events: list[Event]) -> ExecutionGraph:
    graph = ExecutionGraph(nodes=list(events))
    by_id = {e.event_id for e in events}
    prev: Event | None = None
    for event in events:
        if event.parent_id and event.parent_id in by_id:
            graph.edges.append((event.parent_id, event.event_id))
        elif prev is not None:
            # Fall back to sequential ordering when no explicit parent is given.
            graph.edges.append((prev.event_id, event.event_id))
        prev = event
    return graph


def _detect_failure(events: list[Event]) -> Event | None:
    """The failure point is the first event that failed.

    Crucially this catches *semantic* failures -- a policy check that returned a
    ``fail`` result, or an action flagged wrong -- not just thrown errors. A run
    can have ``outcome=failure`` even when every model and tool call returned OK.
    """

    for event in events:
        if event.status is EventStatus.FAIL:
            return event
    return None


def _last_action(events: list[Event]) -> Event | None:
    actions = [e for e in events if e.type is EventType.ACTION_EXECUTED]
    return actions[-1] if actions else None


def reconstruct_run(run: ExecutionRun) -> Reconstruction:
    """Reconstruct a single run into a timeline + execution graph."""

    events = run.ordered_events()
    timeline = [
        TimelineEntry(
            index=i,
            timestamp_iso=event.timestamp.isoformat(),
            type=event.type,
            name=event.name,
            status=event.status,
            detail=_summarise(event),
        )
        for i, event in enumerate(events)
    ]
    return Reconstruction(
        run=run,
        timeline=timeline,
        graph=_build_graph(events),
        failure_event=_detect_failure(events),
        action_event=_last_action(events),
    )
