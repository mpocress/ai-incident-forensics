# Problem Analysis and Proposal

> This document sets out the problem and the product vision behind `aiforensics`.
> The repository implements the **forensic core** of this vision (reconstruction,
> root-cause attribution, blast radius, a tamper-evident evidence ledger, detection,
> response logging, and reporting). The broader platform — instrumentation at scale,
> multi-tenant ingest, storage, and a live response control plane — is described here
> as direction, not as shipped software. See [ARCHITECTURE.md](ARCHITECTURE.md) for
> the implemented-vs-planned breakdown.

---

## 1. Overview

As AI systems move from advisory roles into production environments where they take
real actions, a new class of operational risk is emerging. When these systems fail,
teams struggle to understand what happened, respond effectively, and demonstrate
control to internal stakeholders, customers, or regulators.

This document outlines the underlying problem, why existing tooling is insufficient,
and the opportunity for a dedicated AI incident response and forensics platform.

---

## 2. The Core Pain Point

**When AI systems fail in production, teams lack a reliable way to reconstruct
events, respond quickly, and provide credible evidence of control afterward.**

Unlike traditional infrastructure failures, AI failures often occur while systems
appear healthy. The failure is semantic or behavioural rather than technical, and
the consequences are frequently customer-facing, regulatory, or legal.

---

## 3. Why AI Failures Are Different

### 3.1 Semantic failures rather than system failures

AI systems can produce harmful outcomes even when all underlying services function
correctly. Examples include:

- An AI customer support agent refunding the wrong account
- An agent exposing another user's data
- An automated decision violating internal policy

In these cases no API errors are raised, infrastructure monitoring reports success,
and the failure exists in the decision or behaviour itself.

### 3.2 Distributed and hard to attribute

Modern AI systems span multiple components: model versions, prompt templates, agent
logic, tool calls, policy layers, and external services. When something goes wrong,
teams must manually answer whether it was caused by a prompt change, a model update,
a tool invocation, or a policy misconfiguration. There is no unified execution record
that captures all of these elements together.

### 3.3 Highly version-sensitive

AI systems change frequently — prompts are iterated, models are upgraded or swapped,
policies are adjusted, agent logic evolves. After an incident, teams need to know
which exact versions were active, what changed recently, and whether the incident
correlates with a specific update. In practice this information is often incomplete
or scattered across systems.

### 3.4 Visible to regulators and auditors

Regulatory and compliance expectations are increasing:

- The EU AI Act requires tracking and reporting of incidents for high-risk AI systems
- SOC 2 and ISO audits increasingly ask how AI incidents are detected and managed
- Legal teams require evidence to defend decisions or outcomes
- Customers expect explanations when AI systems cause harm

Without a clear system of record, organisations struggle to provide credible answers.

---

## 4. What Breaks Today

### 4.1 Typical incident scenario

An AI-powered customer support agent issues a refund to the wrong account. In
practice: infrastructure monitoring shows no errors; LLM observability confirms the
model responded successfully; logs are voluminous but lack semantic context; engineers
are unsure which prompt or version was active; agent execution steps are not visible
end-to-end; root-cause analysis is slow and manual; and incident documentation is
reconstructed from memory. The result is delayed resolution, customer dissatisfaction,
and compliance risk.

### 4.2 Limitations of existing tooling

- **Infrastructure monitoring** tracks latency, errors and uptime, but does not
  capture AI behaviour, decision paths, or semantic failures.
- **LLM observability** traces model calls and outputs, but does not manage incident
  lifecycles, mitigation actions, or compliance reporting.
- **Manual processes** are flexible but error-prone, and lack auditability,
  consistency, and automation.

**Key gap:** there is no system that treats AI behaviour itself as a first-class
operational incident, from detection through resolution and compliance.

---

## 5. Cost of the Problem

**Engineering impact:** hours spent manually debugging AI behaviour; senior engineers
pulled into unclear incidents; increased on-call fatigue; slower iteration due to fear
of regressions.

**Organisational risk:** inability to demonstrate control during audits; increased
legal exposure when outcomes cannot be reconstructed; brand and trust damage from
visible AI failures; teams disabling AI functionality entirely to reduce risk.

---

## 6. Proposed Solution — AI Incident Response and Forensics Platform

A dedicated system of record for AI incidents that provides:

- **Detection** — identification of anomalous or policy-violating AI behaviour, and
  automatic creation of AI incident records rather than raw alerts.
- **Reconstruction** — end-to-end execution graphs across models, prompts, tools, and
  policies; version tracking with diffs; representative failing traces tied to real
  user impact.
- **Response** — controlled rollback of prompts or models; tool enable/disable;
  traffic throttling or routing to human review; all actions logged with timestamps
  and attribution.
- **Evidence and compliance** — automatically generated incident timelines;
  audit-ready reports aligned with regulatory requirements; exportable evidence for
  legal and compliance teams.

---

## 7. Value to Stakeholders

- **AI and platform engineers** — faster root-cause analysis, reduced on-call burden,
  clear execution visibility, less manual documentation.
- **Engineering leadership** — demonstrable control over AI systems, reduced
  operational and reputational risk, greater confidence deploying autonomous systems.
- **Compliance and risk teams** — consistent incident records, reduced manual
  reporting effort, improved audit readiness.

---

## 8. Target Users

Primary users operate AI systems that take real-world actions, handle sensitive user
data, or are subject to regulatory or contractual obligations. Relevant roles include
applied AI / LLM engineers, AI platform and MLOps leads, engineering managers for AI
products, and responsible-AI / governance leads.

Industries with particularly strong relevance: financial services, healthcare, legal
and compliance-driven SaaS, and enterprise platforms deploying internal AI agents.

---

## 9. Why Now

- AI systems are becoming more autonomous
- Regulatory scrutiny is increasing
- High-profile AI failures are becoming public
- Existing tooling was not designed for AI decision forensics

Many teams currently avoid autonomous AI designs precisely because they lack
confidence in incident control. Addressing this gap enables safer deployment rather
than forced constraint.

---

## 10. Conclusion

AI systems that act in production create a new category of operational risk. When
failures occur, organisations lack the tools to reconstruct events, respond
confidently, and prove control. There is a clear gap between existing observability
tools and the needs of teams operating high-stakes AI systems.

The opportunity lies not in better dashboards, but in providing a reliable **system
of record for AI incidents**.
