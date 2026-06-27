"""Instrumentation SDK: capture decision-relevant telemetry from a running agent.

This is the front half of the loop. A team wraps their agent runtime with a
recorder; each run emits the typed events the forensic engine later reconstructs.
The guiding question is the same one the platform is built around:

    "If we had to defend this decision later, what would we need?"

The SDK is deliberately framework-agnostic and dependency-free: you call simple
methods (`prompt_render`, `model_call`, `tool_call`, `policy_check`, `action`)
and it assembles a valid evidence bundle you can dump to JSON and feed to the CLI.

    rec = EvidenceRecorder()
    rec.register_bundle(bundle_id="vb-1", tag="agent@1.0", prompt_hash="...", ...)
    with rec.record_run(run_id="run-1", tenant_id="acme", request_id="r1",
                        actor="user_1", version_bundle_id="vb-1") as run:
        run.prompt_render("render", template="agent", prompt_hash="...")
        run.model_call("decide", model="gpt-4o")
        run.policy_check("guard", rule_id="ownership", result="fail", status="fail")
        run.action("refund", action="refund_issued", target="ACC-2")
    rec.dump("incident.json")
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Iterator

from .models import (
    Dataset,
    Event,
    EventStatus,
    EventType,
    ExecutionRun,
    Outcome,
    VersionBundle,
)
from .serialize import dump_dataset

Clock = Callable[[], datetime]


def _real_clock() -> datetime:
    return datetime.now()


@dataclass
class SteppingClock:
    """A deterministic clock that advances a fixed step on every read.

    Useful for tests and reproducible demos so generated evidence bundles are
    byte-stable rather than wall-clock dependent.
    """

    start: datetime
    step: timedelta = timedelta(seconds=1)
    _t: datetime = field(init=False)

    def __post_init__(self) -> None:
        self._t = self.start

    def __call__(self) -> datetime:
        now = self._t
        self._t = self._t + self.step
        return now


@dataclass
class RunContext:
    """Collects events for a single run. Returned by :meth:`EvidenceRecorder.record_run`."""

    run_id: str
    clock: Clock
    events: list[Event] = field(default_factory=list)
    _seq: int = 0
    _forced_outcome: Outcome | None = None

    def _next_id(self) -> str:
        self._seq += 1
        return f"{self.run_id}-{self._seq}"

    def _emit(
        self,
        type: EventType,
        name: str,
        status: EventStatus,
        attributes: dict[str, Any],
    ) -> Event:
        event = Event(
            event_id=self._next_id(),
            run_id=self.run_id,
            type=type,
            timestamp=self.clock(),
            name=name,
            status=status,
            attributes=attributes,
        )
        self.events.append(event)
        return event

    # -- typed event helpers ------------------------------------------------- #

    def prompt_render(self, name: str, *, template: str, prompt_hash: str, **attrs: Any) -> Event:
        return self._emit(
            EventType.PROMPT_RENDER, name, EventStatus.OK,
            {"template": template, "prompt_hash": prompt_hash, **attrs},
        )

    def model_call(self, name: str, *, model: str, status: str = "ok", **attrs: Any) -> Event:
        return self._emit(EventType.MODEL_CALL, name, EventStatus(status), {"model": model, **attrs})

    def tool_call(self, name: str, *, tool: str, args: dict[str, Any], status: str = "ok", **attrs: Any) -> Event:
        return self._emit(EventType.TOOL_CALL, name, EventStatus(status), {"tool": tool, "args": args, **attrs})

    def policy_check(self, name: str, *, rule_id: str, result: str, status: str = "ok", **attrs: Any) -> Event:
        return self._emit(
            EventType.POLICY_CHECK, name, EventStatus(status),
            {"rule_id": rule_id, "result": result, **attrs},
        )

    def action(self, name: str, *, action: str, target: str, status: str = "ok", **attrs: Any) -> Event:
        return self._emit(
            EventType.ACTION_EXECUTED, name, EventStatus(status),
            {"action": action, "target": target, **attrs},
        )

    def error(self, name: str, *, error_class: str, message: str = "", **attrs: Any) -> Event:
        return self._emit(
            EventType.ERROR, name, EventStatus.FAIL,
            {"error_class": error_class, "message": message, **attrs},
        )

    def fail(self, outcome: Outcome = Outcome.FAILURE) -> None:
        """Explicitly mark the run's outcome (otherwise it is inferred)."""
        self._forced_outcome = outcome

    def _outcome(self) -> Outcome:
        if self._forced_outcome is not None:
            return self._forced_outcome
        any_fail = any(e.status is EventStatus.FAIL for e in self.events)
        return Outcome.FAILURE if any_fail else Outcome.SUCCESS


class EvidenceRecorder:
    """Accumulates version bundles and runs into an exportable evidence bundle."""

    def __init__(self, *, clock: Clock | None = None) -> None:
        self.clock: Clock = clock or _real_clock
        self.version_bundles: dict[str, VersionBundle] = {}
        self.runs: dict[str, ExecutionRun] = {}

    def register_bundle(
        self,
        *,
        bundle_id: str,
        tag: str,
        prompt_hash: str,
        model_config_hash: str,
        policy_hash: str,
        agent_config_hash: str,
        created_at: datetime | None = None,
        details: dict[str, Any] | None = None,
    ) -> VersionBundle:
        bundle = VersionBundle(
            bundle_id=bundle_id,
            tag=tag,
            prompt_hash=prompt_hash,
            model_config_hash=model_config_hash,
            policy_hash=policy_hash,
            agent_config_hash=agent_config_hash,
            created_at=created_at or self.clock(),
            details=details or {},
        )
        self.version_bundles[bundle_id] = bundle
        return bundle

    @contextmanager
    def record_run(
        self,
        *,
        run_id: str,
        tenant_id: str,
        request_id: str,
        actor: str,
        version_bundle_id: str,
        channel: str = "unknown",
        env: str = "production",
        impacted_entity: str | None = None,
    ) -> Iterator[RunContext]:
        if version_bundle_id not in self.version_bundles:
            raise KeyError(f"Unknown version bundle: {version_bundle_id!r} (register it first)")

        started_at = self.clock()
        ctx = RunContext(run_id=run_id, clock=self.clock)
        try:
            yield ctx
        finally:
            ended_at = self.clock()
            run = ExecutionRun(
                run_id=run_id,
                tenant_id=tenant_id,
                env=env,
                request_id=request_id,
                actor=actor,
                channel=channel,
                version_bundle_id=version_bundle_id,
                started_at=started_at,
                ended_at=ended_at,
                outcome=ctx._outcome(),
                events=ctx.events,
                impacted_entity=impacted_entity,
            )
            self.runs[run_id] = run

    def to_dataset(self) -> Dataset:
        return Dataset(
            version_bundles=dict(self.version_bundles),
            runs=dict(self.runs),
            incidents={},
        )

    def dump(self, path: str, *, indent: int = 2) -> None:
        dump_dataset(self.to_dataset(), path, indent=indent)
