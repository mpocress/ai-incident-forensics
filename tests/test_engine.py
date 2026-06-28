"""End-to-end tests over the bundled refund-incident example."""

from __future__ import annotations

from pathlib import Path

import pytest

from aiforensics import (
    EventStatus,
    EventType,
    Outcome,
    analyse_root_cause,
    compute_blast_radius,
    investigate,
    load_dataset,
    reconstruct_run,
    render_json,
    render_markdown,
)
from aiforensics.loader import DatasetError

DATASET_PATH = Path(__file__).resolve().parent.parent / "examples" / "refund_incident" / "dataset.json"


@pytest.fixture
def dataset():
    return load_dataset(DATASET_PATH)


def test_dataset_loads_and_validates(dataset):
    assert set(dataset.version_bundles) == {"vb-1.7.1", "vb-1.7.2"}
    assert len(dataset.runs) == 4
    assert "INC-2026-0012" in dataset.incidents


def test_reconstruct_finds_semantic_failure(dataset):
    recon = reconstruct_run(dataset.run("run-1001"))
    # Every model and tool call returned OK; the failure is the policy mismatch.
    assert recon.failed
    assert recon.failure_event.type is EventType.POLICY_CHECK
    assert recon.failure_event.status is EventStatus.FAIL
    # The action still executed despite the failed guard (the control gap).
    assert recon.action_event is not None
    assert recon.action_event.attributes["target"] == "ACC-99821"


def test_reconstruct_timeline_is_ordered(dataset):
    recon = reconstruct_run(dataset.run("run-1001"))
    indexes = [e.index for e in recon.timeline]
    assert indexes == sorted(indexes)
    assert recon.timeline[0].type is EventType.PROMPT_RENDER
    assert recon.timeline[-1].type is EventType.ACTION_EXECUTED


def test_known_good_run_has_no_failure(dataset):
    recon = reconstruct_run(dataset.run("run-0991"))
    assert not recon.failed
    assert dataset.run("run-0991").outcome is Outcome.SUCCESS


def test_root_cause_diffs_prompt_policy_and_agent_config(dataset):
    rc = analyse_root_cause(dataset, dataset.run("run-1001"))
    assert rc.known_good_run is not None
    assert rc.known_good_run.run_id == "run-0991"
    changed = {d.label for d in rc.diffs}
    # Prompt, policy and agent enforcement all moved; the model did not.
    assert changed == {"prompt", "policy", "agent_config"}
    assert "model" not in changed


def test_blast_radius_counts_all_runs_under_faulty_bundle(dataset):
    blast = compute_blast_radius(dataset, "vb-1.7.2")
    assert blast.affected_run_count == 3
    assert blast.affected_user_count == 3
    assert blast.failed_run_count == 2
    # One remediation item (a refund) per affected run.
    assert len(blast.remediation_items) == 3
    assert all(item.action == "refund_issued" for item in blast.remediation_items)


def test_blast_radius_only_failures(dataset):
    blast = compute_blast_radius(dataset, "vb-1.7.2", only_failures=True)
    assert blast.affected_run_count == 2


def test_blast_radius_unknown_bundle_raises(dataset):
    with pytest.raises(KeyError):
        compute_blast_radius(dataset, "vb-does-not-exist")


def test_investigate_pipeline_and_markdown(dataset):
    forensics = investigate(dataset, "INC-2026-0012")
    md = render_markdown(forensics)
    assert "# Incident Report: Refund agent issuing refunds to the wrong account" in md
    # The version diff is framed as candidate contributing changes (correlation),
    # not "root cause", and carries the causation caveat.
    assert "Candidate Contributing Changes" in md
    assert "Correlation, not proven causation" in md
    assert "Blast Radius" in md
    assert "Evidence Quality" in md
    # The logged rollback action should appear in the report.
    assert "rollback_prompt" in md


def test_investigate_json_is_serialisable(dataset):
    import json

    forensics = investigate(dataset, "INC-2026-0012")
    payload = json.loads(render_json(forensics))
    assert payload["blast_radius"]["affected_run_count"] == 3
    assert payload["root_cause"]["failing_bundle"] == "refund-agent@1.7.2"
    assert payload["failure_event"]["type"] == "POLICY_CHECK"


def test_missing_file_raises():
    with pytest.raises(DatasetError):
        load_dataset("does/not/exist.json")


def test_dangling_reference_rejected():
    bad = {
        "version_bundles": [],
        "runs": [
            {
                "run_id": "r1",
                "tenant_id": "t",
                "request_id": "q1",
                "actor": "u1",
                "version_bundle_id": "missing",
                "started_at": "2026-06-24T10:00:00",
                "ended_at": "2026-06-24T10:00:01",
                "outcome": "success",
                "events": [],
            }
        ],
        "incidents": [],
    }
    with pytest.raises(DatasetError):
        load_dataset(bad)
