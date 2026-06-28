# Technical Architecture

This describes the full platform design and marks, for every component, what this
repository **implements today** versus what remains **planned**. The implemented
parts form a coherent, runnable forensic core; the planned parts are the
infrastructure and enterprise surface around it.

Legend: implemented in this repo (done) · partial · planned / out of scope.

---

## 1. System view

```
 ┌─────────────────────────────────────────────────────────────────────┐
 │                        Customer Production Env                       │
 │  ┌───────────────┐     ┌───────────────────────┐     ┌───────────┐   │
 │  │ AI App / Agent│────▶│  Instrumentation SDK  │────▶│  Events   │   │
 │  │ (runtime)     │     │ (LLM + tools + policy │     │  Buffer   │   │
 │  └───────────────┘     │  + versions + actions)│     │ (batch/rt)│   │
 │          │             └───────────────────────┘     └───────────┘   │
 │          ▼ tool calls / actions / logs                               │
 │   ┌──────────────┐    ┌──────────────────┐    ┌─────────────┐        │
 │   │ Tooling Layer│    │ Policy / Guards  │    │ Flags / CI  │        │
 │   │ (APIs, DBs,  │    │ (internal/extern │    │ / Deploy    │        │
 │   │  payments)   │    │  checks)         │    │             │        │
 │   └──────────────┘    └──────────────────┘    └─────────────┘        │
 └─────────────────────────────────────────────────────────────────────┘
                        │ secure ingest (HTTPS/gRPC)
                        ▼
 ┌─────────────────────────────────────────────────────────────────────┐
 │                       AI Incident Platform                           │
 │  ┌────────────────────┐     ┌───────────────────────────────┐        │
 │  │ Ingest API + Auth  │────▶│ Normaliser / Enrichment       │        │
 │  │ (tenant keys, mTLS)│     │ (schema, PII redaction hooks) │        │
 │  └────────────────────┘     └───────────────────────────────┘        │
 │           │                              │                            │
 │           ▼                              ▼                            │
 │  ┌────────────────────┐     ┌───────────────────────────────┐        │
 │  │ Append-only        │     │ Version Registry              │        │
 │  │ Evidence Ledger    │     │ prompts/models/policies diffs │        │
 │  │ (+ hash chaining)  │     └───────────────────────────────┘        │
 │  └────────────────────┘                  │                           │
 │           │                              ▼                           │
 │           ▼                   ┌───────────────────────────────┐      │
 │  ┌────────────────────┐      │ Reconstruction Engine          │      │
 │  │ Trace Store + Index│◀────▶│ (build exec graph + timeline)  │      │
 │  │ (OLAP/search)      │      └───────────────────────────────┘      │
 │  └────────────────────┘                  │                           │
 │           │                              ▼                           │
 │           ▼                   ┌───────────────────────────────┐      │
 │  ┌────────────────────┐      │ Incident Service               │      │
 │  │ Policy / Detectors │─────▶│ (incident objects + workflow)  │      │
 │  └────────────────────┘                  │                           │
 │                                          ▼                           │
 │                            ┌───────────────────────────────┐         │
 │                            │ Response Control Plane         │         │
 │                            │ (rollbacks, kill-switch,       │         │
 │                            │  routing to human review)      │         │
 │                            └───────────────────────────────┘         │
 │                                          │                           │
 │                                          ▼                           │
 │                            ┌───────────────────────────────┐         │
 │                            │ Reporting & Export             │         │
 │                            │ (audit timeline, md/json/html) │         │
 │                            └───────────────────────────────┘         │
 └─────────────────────────────────────────────────────────────────────┘
```

---

## 2. Components

### A) Instrumentation SDK — [Implemented] (local form)

Captures *decision-relevant* telemetry per run: input context, prompt template +
rendered prompt hash, model/provider + parameters, tool calls, policy checks, action
taken, and final outcome. **Implemented** as `aiforensics.sdk` (`EvidenceRecorder` +
`RunContext`), which emits a valid JSON evidence bundle. The scaled-out form (buffering,
batching, framework adapters) is planned.

### B) Ingest API + Normaliser — [Partial]

Multi-tenant auth, schema validation, idempotency, and PII redaction hooks.
**Implemented:** schema normalisation and validation on load (`aiforensics.loader`,
with reference-integrity checks). **Planned:** the network API, tenant auth, mTLS,
and redaction hooks.

### C) Evidence Ledger (append-only) — [Implemented]

The system-of-record spine: an immutable, time-ordered, tamper-evident record.
**Implemented** as `aiforensics.ledger` — a SHA-256 hash chain (`seal_dataset`,
`verify_chain`) where each entry binds its event payload hash to the previous entry,
so any downstream alteration is detectable. **Planned:** durable distributed storage
and compression.

### D) Trace Store + Index (query layer) — [Planned]

Fast search and OLAP-style aggregation over traces. Out of scope for the core; the
in-memory `Dataset` covers example-scale querying.

### E) Version Registry — [Implemented] (model) / [Partial] (sourcing)

Tracks versioned artifacts and diffs (prompts, model configs, policy configs, agent
config). **Implemented:** the `VersionBundle` model and the diff engine
(`aiforensics.diff`). **Planned:** automatic sourcing from CI hooks / Git integration.

### F) Reconstruction Engine — [Implemented]

Builds the execution graph (model calls, tool calls, policy checks, actions) and the
incident timeline, correlates to "what changed since last known-good", and identifies
the failure point. **Implemented** as `aiforensics.reconstruct` + `aiforensics.diff`.

### G) Incident Service + Workflow — [Implemented] (core) / [Partial] (workflow)

First-class incident objects: title, severity, owner, status, linked runs, action
log. **Implemented:** the `Incident` model, rule-based detection (`aiforensics.detect`),
and an append-only action log. **Planned:** ticketing integrations (Jira/Slack),
assignment, and SLA workflow.

### H) Response Control Plane — [Partial] (logging) / [Planned] (live control)

**Implemented:** `aiforensics.respond` records mitigations (rollback, kill-switch,
route-to-human) into the incident action log with attribution, and advances incident
status — the *evidence of control*. **Planned / out of scope:** actually executing
those controls by integrating with the customer's feature-flag and config systems.
This boundary is intentional: live control should integrate with, not replace, the
customer's existing rollout mechanisms.

### I) Reporting & Export — [Implemented]

Audit-support incident report (timeline + candidate contributing changes + blast
radius + action log + evidence-quality checks), labelled by evidence basis (observed
vs inferred). **Implemented** as `aiforensics.report` in Markdown, JSON, and
self-contained HTML. **Planned:** PDF export.

---

## 3. Core data model

| Object | Fields (abridged) |
| ------ | ----------------- |
| `ExecutionRun` | `run_id`, `tenant_id`, `env`, `request_id`, `actor`, `channel`, `version_bundle_id`, `started_at/ended_at`, `outcome`, `impacted_entity` |
| `Event` | `event_id`, `run_id`, `type`, `timestamp`, `name`, `status`, `attributes`, `parent_id` |
| `VersionBundle` | `bundle_id`, `tag`, `prompt_hash`, `model_config_hash`, `policy_hash`, `agent_config_hash`, `created_at`, `details` |
| `Incident` | `incident_id`, `status`, `severity`, `owner`, `created_at`, `primary_run_id`, `run_ids`, `impacted_entities`, `action_log[]`, `summary` |

`Event.type` ∈ `PROMPT_RENDER`, `MODEL_CALL`, `TOOL_CALL`, `POLICY_CHECK`,
`ACTION_EXECUTED`, `ERROR`, `HUMAN_REVIEW`, `HUMAN_OVERRIDE`.

See [`examples/refund_incident/dataset.json`](../examples/refund_incident/dataset.json)
for a complete worked bundle.

---

## 4. Security, privacy, and tenancy — [Planned] (planned)

These are non-negotiable for a real deployment and are **not** implemented in this
core: strict tenant isolation (row-level + per-tenant encryption keys); encryption in
transit and at rest; field-level redaction / allowlists so the customer controls what
leaves their environment; configurable retention windows; RBAC plus an audit log of
viewer access; and, for regulated buyers, bring-your-own-key (BYOK) and a
customer-managed storage mode. They are documented here to make the boundary explicit.
