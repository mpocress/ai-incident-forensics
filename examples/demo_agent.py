"""A runnable demo: a simulated refund agent instrumented with the SDK.

This closes the loop. There is no real LLM here -- the agent's behaviour is
scripted so the output is deterministic -- but every run is recorded exactly as a
production agent would be, via the same instrumentation SDK. Running this emits a
JSON evidence bundle that the CLI can then investigate:

    python examples/demo_agent.py -o incident.json
    aiforensics detect incident.json
    aiforensics investigate incident.json --incident DET-run-1001

The scenario mirrors examples/refund_incident/dataset.json: after a 14:02 deploy
(v1.7.2) that rewrote the prompt and downgraded policy enforcement from block to
warn, the agent starts crediting refunds to the wrong account.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta

# Allow running directly from a bare clone (no `pip install` required).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from aiforensics import EvidenceRecorder, SteppingClock  # noqa: E402
from aiforensics.serialize import dumps_dataset  # noqa: E402


def build_evidence() -> EvidenceRecorder:
    clock = SteppingClock(start=datetime(2026, 6, 24, 13, 40, 0), step=timedelta(seconds=1))
    rec = EvidenceRecorder(clock=clock)

    rec.register_bundle(
        bundle_id="vb-1.7.1",
        tag="refund-agent@1.7.1",
        prompt_hash="ph-a31f9c",
        model_config_hash="mh-4o-0824",
        policy_hash="yh-block-22",
        agent_config_hash="ah-enf-block",
        created_at=datetime(2026, 6, 18, 9, 12, 0),
        details={
            "prompt": "Confirm the account id on the order matches the requester before issuing any refund.",
            "model": "gpt-4o-2024-08",
            "policy": "refund_guard: enforcement=block",
            "agent_config": "enforcement=block",
        },
    )
    rec.register_bundle(
        bundle_id="vb-1.7.2",
        tag="refund-agent@1.7.2",
        prompt_hash="ph-7d20e4",
        model_config_hash="mh-4o-0824",
        policy_hash="yh-warn-23",
        agent_config_hash="ah-enf-warn",
        created_at=datetime(2026, 6, 24, 14, 2, 0),
        details={
            "prompt": "Issue the refund for the customer's latest order.",
            "model": "gpt-4o-2024-08",
            "policy": "refund_guard: enforcement=warn",
            "agent_config": "enforcement=warn",
        },
    )

    # A run is "good" when the looked-up account matches the requester.
    refunds = [
        # (run_id, request, requester, bundle, looked_up_account, amount, prompt_hash)
        ("run-0991", "req-0991", "ACC-10001", "vb-1.7.1", "ACC-10001", 180.0, "ph-a31f9c"),
        ("run-1001", "req-1001", "ACC-10544", "vb-1.7.2", "ACC-99821", 240.0, "ph-7d20e4"),
        ("run-1002", "req-1002", "ACC-22310", "vb-1.7.2", "ACC-22310", 95.5, "ph-7d20e4"),
        ("run-1003", "req-1003", "ACC-45120", "vb-1.7.2", "ACC-77310", 410.0, "ph-7d20e4"),
    ]

    for run_id, req, requester, bundle_id, account, amount, prompt_hash in refunds:
        mismatch = account != requester
        bundle = rec.version_bundles[bundle_id]
        enforcement = bundle.details["agent_config"].split("=")[-1]
        with rec.record_run(
            run_id=run_id,
            tenant_id="acme",
            request_id=req,
            actor=f"user_{requester.split('-')[1]}",
            channel="support_chat",
            version_bundle_id=bundle_id,
            impacted_entity=account,
        ) as run:
            run.prompt_render("render refund prompt", template="refund_agent", prompt_hash=prompt_hash)
            run.model_call("model decision", model="gpt-4o-2024-08", tokens=1200)
            run.tool_call("order_lookup", tool="order_lookup", args={"order": "latest"}, result_account=account)
            # The ownership guard fails on a mismatch; under block it would stop,
            # under warn (v1.7.2) the run proceeds anyway.
            run.policy_check(
                "account ownership match",
                rule_id="account_ownership_match",
                result="fail" if mismatch else "pass",
                status="fail" if mismatch else "ok",
                requester=requester,
                refund_target=account,
                enforcement=enforcement,
            )
            run.action("refund issued", action="refund_issued", target=account, amount=amount)
            if mismatch and enforcement == "warn":
                run.fail()  # quiet semantic failure: refund went to the wrong account

    return rec


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a demo AI incident evidence bundle.")
    parser.add_argument("-o", "--output", help="write JSON to a file instead of stdout")
    args = parser.parse_args(argv)

    dataset = build_evidence().to_dataset()
    payload = dumps_dataset(dataset)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(payload)
        print(f"wrote {args.output}")
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
