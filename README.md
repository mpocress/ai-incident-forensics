# aiforensics

[![CI](https://github.com/mpocress/ai-incident-forensics/actions/workflows/ci.yml/badge.svg)](https://github.com/mpocress/ai-incident-forensics/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

**A forensic engine for AI incidents.** When an AI system takes a wrong action in
production, `aiforensics` reconstructs what happened, surfaces the version changes
that most likely contributed, measures the blast radius, and exports an
audit-support report — with each finding labelled by how much weight it can bear
(observed fact vs inferred correlation). See [Evidence basis and honest
limits](#evidence-basis-and-honest-limits).

It treats **AI behaviour itself** as a first-class operational incident — the gap
between infrastructure monitoring (which sees `200 OK`) and what teams actually
need after a semantic failure.

> Status: focused, runnable engine (v0.1). This is the open-source **core** — a
> complete closed loop from instrumentation to audit-support report — not the full
> hosted platform. See [Scope](#scope-and-roadmap).
>
> **Docs:** [Proposal & problem analysis](docs/PROPOSAL.md) ·
> [Technical architecture (implemented vs planned)](docs/ARCHITECTURE.md) ·
> [FAQ](docs/FAQ.md)

---

## Why AI failures are different

AI systems can cause real harm while every underlying service reports success:

- An AI support agent refunds the **wrong account**
- An agent exposes **another user's data**
- An automated decision **violates internal policy**

No API errors are raised. Infrastructure monitoring is green. The failure lives in
the *decision* — and it is distributed across prompts, models, tools, and policy
layers that change constantly. After an incident you need to know **which exact
versions were active, what changed, and who was affected** — and to evidence it for
auditors, regulators, or customers.

`aiforensics` is built around that question: *"if we had to defend this decision
later, what would we need?"*

---

## How this differs from LLM observability

Observability tools help you *see* model calls and outputs. `aiforensics` is built
for the **incident lifecycle** — reconstruction, accountability, and audit-support
evidence after a semantic failure.

| Capability | LLM observability | aiforensics |
| ---------- | ----------------- | ----------- |
| Trace model calls | Yes | Yes |
| Prompt / version diffs | Partial | Yes |
| End-to-end agent execution graph | No | Yes |
| Incident creation & ownership | No | Yes |
| Blast-radius analysis | No | Yes |
| Mitigations with attribution | No | Logged (live execution is roadmap) |
| Tamper-evident evidence ledger | No | Yes (hash chain; anchor head externally) |
| Evidence-quality / completeness checks | No | Yes |
| Audit-support incident reports | No | Yes |

> On the *Mitigations* row: this core **records** mitigations and their attribution
> as evidence of control. Actually *executing* a rollback or kill-switch against the
> customer's feature-flag / config systems is part of the hosted platform and is out
> of scope here — see [Scope](#scope-and-roadmap).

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

### 2. Surface candidate contributing changes (what changed since known-good)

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

The diff narrows *"we think it was the prompt"* to concrete candidates: the prompt
dropped the ownership check **and** policy enforcement was downgraded from `block`
to `warn`. These are correlated changes to investigate, not a proven cause — the
known-good run is a heuristic baseline (the most recent prior success), so the tool
reports candidate contributing factors rather than asserting causation.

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

### 4. Generate the audit-support report

```bash
aiforensics report examples/refund_incident/dataset.json \
  --incident INC-2026-0012 --format md -o incident.report.md

# or the full pipeline straight to stdout:
aiforensics investigate examples/refund_incident/dataset.json --incident INC-2026-0012

# machine-readable (json) or self-contained (html) for export:
aiforensics report examples/refund_incident/dataset.json --incident INC-2026-0012 --format html -o report.html
```

See a committed example of the output:
[**docs/sample-incident-report.md**](docs/sample-incident-report.md) — the full
report for the refund incident above (timeline, candidate contributing changes,
blast radius, and evidence-quality checks).

---

## The full loop: instrument → detect → respond → seal → verify

The example dataset is hand-written, but it does not have to be. The bundled
instrumentation SDK records a (simulated) agent and emits the same evidence bundle,
which then flows through detection, response, and a tamper-evident ledger:

```bash
# 1. A simulated refund agent records itself via the SDK -> evidence bundle
python examples/demo_agent.py -o incident.json

# 2. Check the evidence quality before trusting any reconstruction
aiforensics validate incident.json      # -> OK, or flags duplicate ids / clock skew / gaps

# 3. Detection turns bad runs into structured incidents (enforcement-aware)
aiforensics detect incident.json -o incident.json
#   DET-run-1001  [high]  Action executed despite a failed policy check  (run-1001)
#   DET-run-1003  [high]  Action executed despite a failed policy check  (run-1003)

# 4. Log a mitigation against an incident (evidence of control, with attribution)
aiforensics respond incident.json --incident DET-run-1001 \
  --action rollback_prompt --actor j.okafor --detail "rolled back to 1.7.1" -o incident.json

# 5. Seal the evidence into a SHA-256 hash chain, then verify it is intact
aiforensics seal incident.json -o ledger.json    # prints the chain head to anchor
aiforensics verify ledger.json --expect-head <HEAD>   # -> OK  chain intact + head matches
#   ...alter any sealed event and verify exits non-zero: "TAMPERED ..."
#   ...the --expect-head anchor also catches a wholesale rewrite-and-reseal.
```

Instrumenting your own agent uses the same recorder:

```python
from aiforensics import EvidenceRecorder

rec = EvidenceRecorder()
rec.register_bundle(bundle_id="vb-1", tag="agent@1.0", prompt_hash="...",
                    model_config_hash="...", policy_hash="...", agent_config_hash="...")
with rec.record_run(run_id="run-1", tenant_id="acme", request_id="r1",
                    actor="user_1", version_bundle_id="vb-1") as run:
    run.prompt_render("render", template="agent", prompt_hash="...")
    run.model_call("decide", model="gpt-4o")
    run.policy_check("guard", rule_id="ownership", result="fail", status="fail")
    run.action("refund", action="refund_issued", target="ACC-2")
rec.dump("incident.json")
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
 │ AI app / agent runtime     │   events /      │ SDK ▶ Loader ▶ Reconstruction │
 │  prompts · models · tools  │   versions /    │       Detect · Candidate-change diff│
 │  policies · actions        │ ─ actions ────▶ │       Blast radius · Respond   │
 │   (Instrumentation SDK)    │   (JSON bundle) │       Ledger (seal/verify)     │
 │                            │                 │       Report (md / json / html)│
 └───────────────────────────┘                 └──────────────────────────────┘
```

The bundled instrumentation SDK emits the event bundle and this engine turns it
into a defensible incident narrative — the whole loop runs locally from `git
clone`. The *scaled* platform surface (network ingest API, multi-tenant storage,
and a **live** response control plane that executes rollbacks against customer
infra) is part of the broader design and is **out of scope for this core**; see
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the implemented-vs-planned map.

---

## Evidence basis and honest limits

This is a forensic *analysis* tool that reasons over a recorded evidence bundle. It
is deliberate about not claiming more than the evidence supports:

- **Findings are labelled by basis.** Reports separate **observed** facts (the
  timeline) from **inferred** conclusions (candidate contributing changes, blast
  radius). The version diff is **correlation, not proven causation**.
- **"Known-good" is a heuristic baseline** — the most recent prior successful run,
  not a controlled comparison. It can differ from the failing run in ways unrelated
  to the incident, so its diff is a starting point for investigation.
- **Detection is enforcement-aware, not order-only.** A failed policy check followed
  by an action is only called a *blocking bypass* when the check's recorded
  enforcement mode was blocking; an advisory check is a *control gap*; and when the
  enforcement mode is missing, the finding explicitly says the bypass is **inferred
  from event order**. Where possible it also confirms the action hit the same subject
  the check flagged.
- **Trusted input, with quality checks.** The engine trusts what the instrumentation
  recorded; it provides *integrity* (tamper-evidence) of that record, not proof the
  record was complete or truthful. `validate` surfaces detectable gaps (duplicate
  ids, clock skew, out-of-order events, partial instrumentation), and the report
  states that completeness beyond those checks is assumed.
- **The hash chain needs an external anchor.** It detects post-seal edits, but a
  wholesale rewrite-and-reseal only fails verification if you anchor the chain head
  out-of-band (`seal` prints it; `verify --expect-head` enforces it).
- **Reports are audit-*support*, not chain-of-custody.** They organise reconstructed
  evidence to aid a review; access control, retention, PII redaction, and signed
  custody are platform concerns (out of scope below).

## Scope and roadmap

**Implemented (v0.1):**

- Typed data model + JSON evidence bundles with reference-integrity validation
- Evidence-quality / completeness checks (`validate`): duplicate ids, clock skew,
  ordering, dangling links, partial instrumentation
- Local instrumentation SDK (`EvidenceRecorder`) + a runnable demo agent
- Reconstruction (timeline + execution graph + failure detection)
- Version diffing surfaced as **candidate contributing changes** vs last known-good
  (correlation, with the causation caveat stated in-report)
- Blast-radius analysis
- Enforcement-aware, multi-finding rule-based detection (creates structured incidents)
- Response logging with attribution (`respond`)
- Tamper-evident SHA-256 hash-chained evidence ledger with external head anchoring
  (`seal` / `verify --expect-head`)
- Markdown / JSON / HTML reporting (evidence-basis labelled), a CLI, tests, and CI

**Deliberately out of scope (platform surface):**

- Secure network ingest API, multi-tenant auth, mTLS, PII redaction hooks
- Durable distributed storage and an OLAP trace/search index
- **Live** response control plane (actually executing rollbacks / kill-switches by
  integrating with the customer's feature-flag and config systems)
- Encryption at rest, RBAC, retention windows, BYOK

**Roadmap:**

- [ ] Structured multi-finding records on incidents (beyond the summary text)
- [ ] Condition-based blast radius (filter version scope by policy path, action
      class, user segment) rather than version-bundle scope alone
- [ ] Counterfactual replay against prior prompts/policies to test causal hypotheses
- [ ] PDF export of incident reports
- [ ] Cross-incident pattern detection
- [ ] Adapters to ingest traces from common LLM observability formats
- [ ] Version-registry sourcing from CI hooks / Git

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
