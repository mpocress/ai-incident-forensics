"""Tests for the v1.0 additions: SDK, hash-chained ledger, detection, response,
serialisation round-trip, and HTML/demo output."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from aiforensics import (
    EvidenceRecorder,
    Outcome,
    Severity,
    SteppingClock,
    dataset_to_dict,
    detect_incidents,
    dump_dataset,
    investigate,
    load_dataset,
    log_response,
    render_html,
    seal_dataset,
    verify_chain,
)
from aiforensics.models import IncidentStatus

DATASET_PATH = Path(__file__).resolve().parent.parent / "examples" / "refund_incident" / "dataset.json"


@pytest.fixture
def dataset():
    return load_dataset(DATASET_PATH)


# -- serialisation round-trip ------------------------------------------------ #

def test_serialize_round_trips(dataset):
    again = load_dataset(dataset_to_dict(dataset))
    assert set(again.runs) == set(dataset.runs)
    assert set(again.version_bundles) == set(dataset.version_bundles)
    r1 = dataset.run("run-1001")
    r2 = again.run("run-1001")
    assert len(r1.events) == len(r2.events)
    assert r1.outcome is r2.outcome


def test_dump_dataset_writes_loadable_file(dataset, tmp_path):
    out = tmp_path / "ds.json"
    dump_dataset(dataset, out)
    reloaded = load_dataset(out)
    assert "INC-2026-0012" in reloaded.incidents


# -- instrumentation SDK ----------------------------------------------------- #

def test_sdk_records_a_run_and_infers_failure():
    clock = SteppingClock(start=datetime(2026, 1, 1, 0, 0, 0), step=timedelta(seconds=1))
    rec = EvidenceRecorder(clock=clock)
    rec.register_bundle(
        bundle_id="vb-1", tag="agent@1", prompt_hash="p", model_config_hash="m",
        policy_hash="y", agent_config_hash="a",
    )
    with rec.record_run(run_id="run-x", tenant_id="t", request_id="q1", actor="u1", version_bundle_id="vb-1") as run:
        run.prompt_render("render", template="agent", prompt_hash="p")
        run.model_call("decide", model="gpt-4o")
        run.policy_check("guard", rule_id="ownership", result="fail", status="fail")
        run.action("act", action="refund_issued", target="ACC-2")

    ds = rec.to_dataset()
    recorded = ds.run("run-x")
    assert recorded.outcome is Outcome.FAILURE  # inferred from the failed policy check
    assert len(recorded.events) == 4
    # The SDK output must be valid input to the loader.
    reloaded = load_dataset(dataset_to_dict(ds))
    assert reloaded.run("run-x").version_bundle_id == "vb-1"


def test_sdk_rejects_unregistered_bundle():
    rec = EvidenceRecorder()
    with pytest.raises(KeyError):
        with rec.record_run(run_id="r", tenant_id="t", request_id="q", actor="u", version_bundle_id="nope"):
            pass


# -- tamper-evident ledger --------------------------------------------------- #

def test_ledger_seals_and_verifies(dataset):
    entries = seal_dataset(dataset)
    assert len(entries) > 0
    result = verify_chain(entries)
    assert result.ok
    assert result.broken_at is None


def test_ledger_detects_tampering(dataset):
    entries = seal_dataset(dataset)
    # Forge a payload hash on a middle entry, as if an event were altered.
    idx = len(entries) // 2
    tampered = list(entries)
    forged = tampered[idx]
    tampered[idx] = type(forged)(
        index=forged.index, run_id=forged.run_id, event_id=forged.event_id,
        timestamp_iso=forged.timestamp_iso, payload_hash="deadbeef" * 8,
        prev_hash=forged.prev_hash, entry_hash=forged.entry_hash,
    )
    result = verify_chain(tampered)
    assert not result.ok
    assert result.broken_at == idx


# -- detection --------------------------------------------------------------- #

def test_detect_flags_control_gap_as_high(dataset):
    incidents = detect_incidents(dataset, now=datetime(2026, 6, 24, 15, 0, 0))
    by_run = {i.primary_run_id: i for i in incidents}
    # Runs 1001 and 1003 execute a refund after a failed ownership check.
    assert "run-1001" in by_run
    assert by_run["run-1001"].severity is Severity.HIGH
    assert "control_gap" in by_run["run-1001"].summary
    # The clean known-good run is not flagged.
    assert "run-0991" not in by_run


# -- response ---------------------------------------------------------------- #

def test_log_response_appends_and_advances_status(dataset):
    before = len(dataset.incident("INC-2026-0012").action_log)
    inc = log_response(
        dataset, "INC-2026-0012", action="rollback_prompt", actor="tester",
        detail="rolled back", now=datetime(2026, 6, 24, 15, 5, 0),
    )
    assert len(inc.action_log) == before + 1
    assert inc.status is IncidentStatus.MITIGATED


# -- HTML report ------------------------------------------------------------- #

def test_render_html_is_self_contained(dataset):
    html = render_html(investigate(dataset, "INC-2026-0012"))
    assert html.startswith("<!doctype html>")
    assert "Incident Report" in html
    assert "Blast Radius" in html


# -- demo agent -------------------------------------------------------------- #

def _load_demo_module():
    import importlib.util

    demo_path = Path(__file__).resolve().parent.parent / "examples" / "demo_agent.py"
    spec = importlib.util.spec_from_file_location("demo_agent", demo_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_agent_output_matches_curated_dataset():
    """The SDK-driven demo should reproduce the curated example's structure."""
    generated = _load_demo_module().build_evidence().to_dataset()
    curated = load_dataset(DATASET_PATH)

    assert set(generated.runs) == set(curated.runs)
    assert set(generated.version_bundles) == set(curated.version_bundles)
    for run_id in curated.runs:
        assert generated.run(run_id).outcome is curated.run(run_id).outcome
    # And the generated bundle must round-trip through the loader.
    assert json.loads(json.dumps(dataset_to_dict(generated)))
