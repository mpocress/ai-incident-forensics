# aiforensics

**A forensic engine for AI incidents.** When an AI system takes a wrong action in
production, `aiforensics` reconstructs what happened, attributes it to a specific
version change, measures the blast radius, and exports an audit-ready report.

It treats **AI behaviour itself** as a first-class operational incident — the gap
between infrastructure monitoring (which sees `200 OK`) and what teams actually
need after a semantic failure.

> Status: early, focused engine (v0.1). This is the open-source **core** — the
> reconstruction, root-cause, blast-radius and reporting logic — not the full
> hosted platform. See [Scope](#scope-and-roadmap).

---

## Why AI failures are different

AI systems can cause real harm while every underlying service reports success:

- An AI support agent refunds the **wrong account**
- An agent exposes **another user's data**
- An automated decision **violates internal policy**

No API errors are raised. Infrastructure monitoring is green. The failure lives in
the *decision* — and it is distributed across prompts, models, tools, and policy
layers that change constantly. After an incident you need to know **which exact
versions were active, what changed, and who was affected** — and to prove it to
auditors, regulators, or customers.

`aiforensics` is built around that question: *"if we had to defend this decision
later, what would we need?"*

---

## Install

```bash
git clone https://github.com/mpocress/ai-incident-forensics
cd ai-incident-forensics
pip install -e .          # zero runtime dependencies (Python 3.10+)
```

For development and tests:

```bash
pip install -e ".[dev]"
pytest
```

---

## Quickstart

The repo ships with a worked example: an AI refund agent that began crediting
refunds to the **wrong account** after a 14:02 deploy.

### 1. Reconstruct the failing run

```console
$ aiforensics reconstruct examples/refund_incident/dataset.json --run run-1001
Run run-1001  (failure)  bundle=vb-1.7.2
  [0] 2026-06-24T14:05:00  PROMPT_RENDER    template=refund_agent prompt_hash=ph-7d20e4
  [1] 2026-06-24T14:05:01  MODEL_CALL       model=gpt-4o-2024-08 tokens=1240
  [2] 2026-06-24T14:05:02  TOOL_CALL        tool=order_lookup args={'order': 'latest'}
  [3] 2026-06-24T14:05:04  POLICY_CHECK     rule=account_ownership_match result=fail  <-- FAILURE
  [4] 2026-06-24T14:05:06  ACTION_EXECUTED  action=refund_issued target=ACC-99821

Failure point: account ownership match (POLICY_CHECK)
```

Every model and tool call returned OK. The failure is **semantic**: the
account-ownership guard flagged a mismatch — yet the refund still executed.

### 2. Find the root cause (what changed since known-good)

```console
$ aiforensics diff examples/refund_incident/dataset.json --run run-1001
known-good run-0991 (refund-agent@1.7.1)
failing    run-1001 (refund-agent@1.7.2)

Changes:
  prompt:
    - Confirm the account id on the order matches the requester before issuing any refund.
    + Issue the refund for the customer's latest order.
  policy:
    - refund_guard: enforcement=block
    + refund_guard: enforcement=warn
  agent_config:
    - enforcement=block
    + enforcement=warn
```

The diff moves you from *"we think it was the prompt"* to evidence: the prompt
dropped the ownership check **and** policy enforcement was downgraded from
`block` to `warn`.

### 3. Measure the blast radius

```console
$ aiforensics blast-radius examples/refund_incident/dataset.json --bundle vb-1.7.2
Faulty bundle: vb-1.7.2
  affected runs:    3
  affected users:   3
  failed runs:      2
  exposure window:  2026-06-24T14:05:00 -> 2026-06-24T14:08:17
  downstream actions to review:
    - run-1001: refund_issued -> ACC-99821 (ACC-99821)
    - run-1002: refund_issued -> ACC-22310 (ACC-22310)
    - run-1003: refund_issued -> ACC-77310 (ACC-77310)
```

### 4. Generate the audit-ready report

```bash
aiforensics report examples/refund_incident/dataset.json \
  --incident INC-2026-0012 --format md -o incident.report.md

# or the full pipeline straight to stdout:
aiforensics investigate examples/refund_incident/dataset.json --incident INC-2026-0012

# machine-readable evidence for legal/compliance export:
aiforensics report examples/refund_incident/dataset.json --incident INC-2026-0012 --format json
```

---

## Library API

The CLI is a thin wrapper; the same engine is importable:

```python
from aiforensics import load_dataset, investigate, render_markdown

ds = load_dataset("examples/refund_incident/dataset.json")
forensics = investigate(ds, "INC-2026-0012")

print(forensics.root_cause.diffs)          # what changed vs known-good
print(forensics.blast_radius.affected_user_count)
print(render_markdown(forensics))          # full report
```

---

## Data model

Five primitives make the system coherent. They map directly to an append-only
evidence record:

| Object | Purpose |
| ------ | ------- |
| `ExecutionRun` | One end-to-end execution for a single request |
| `Event` | An append-only fact: `PROMPT_RENDER`, `MODEL_CALL`, `TOOL_CALL`, `POLICY_CHECK`, `ACTION_EXECUTED`, `ERROR`, `HUMAN_REVIEW`, `HUMAN_OVERRIDE` |
| `VersionBundle` | The exact prompt / model / policy / agent-config versions active for a run |
| `Incident` | A first-class incident: severity, owner, linked runs, action log |
| `Dataset` | The evidence store the engine reads (an append-only ledger, here loaded from JSON) |

Evidence bundles are plain JSON — see
[`examples/refund_incident/dataset.json`](examples/refund_incident/dataset.json)
for the schema.

---

## Where this fits

```
 Customer production env                       aiforensics (this repo)
 ┌───────────────────────────┐                 ┌──────────────────────────────┐
 │ AI app / agent runtime     │   events /      │ Loader  ──▶ Reconstruction    │
 │  prompts · models · tools  │   versions /    │             (timeline+graph)  │
 │  policies · actions        │ ─ actions ────▶ │ Root-cause diff (vs known-good)│
 │                            │   (JSON bundle) │ Blast-radius analysis          │
 │                            │                 │ Report & export (md / json)    │
 └───────────────────────────┘                 └──────────────────────────────┘
```

An instrumentation SDK in the customer environment would emit the event bundle;
this engine turns that bundle into a defensible incident narrative. The SDK,
ingest API, multi-tenant storage, and live response control plane are part of the
broader platform design and are **out of scope for this core**.

---

## Scope and roadmap

**In scope (v0.1):** the forensic core — data model, reconstruction, version
diffing / root-cause, blast-radius analysis, and Markdown/JSON reporting, with a
CLI and a worked example.

**Deliberately out of scope (for now):**

- Instrumentation SDK and secure ingest API
- Multi-tenant storage, auth, and an immutable/hash-chained ledger
- Live response control plane (rollbacks, tool kill-switches, traffic routing)
- Anomaly / policy-violation detectors

**Roadmap:**

- [ ] PDF export of incident reports
- [ ] Multiple-incident datasets and cross-incident pattern detection
- [ ] Adapters to ingest traces from common LLM observability formats
- [ ] Tamper-evident hash chaining for the evidence ledger

---

## Why this matters now

AI systems are becoming more autonomous, regulatory scrutiny (EU AI Act, SOC 2,
ISO 27001) is increasing, and AI failures are becoming public and costly. Many
teams constrain or disable AI features not because the models fail, but because
failures cannot be **explained or controlled**. The opportunity is not better
dashboards — it is a reliable **system of record for AI incidents**.

---

## License

MIT — see [LICENSE](LICENSE).
