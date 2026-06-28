# FAQ — AI Incident Response & Forensics

> Conceptual FAQ for the platform vision. Where a capability is implemented in this
> repository's core, it is noted. See [ARCHITECTURE.md](ARCHITECTURE.md) for the full
> implemented-vs-planned breakdown.

## 1. What problem does this solve?

The lack of operational control, root-cause visibility, and post-incident evidence
when AI systems fail in production. When an AI system causes harm — a wrong decision,
a policy violation, a data exposure — teams struggle to reconstruct what happened,
identify the true root cause, measure how many users or actions were affected, respond
safely, and provide credible evidence to regulators, auditors, or customers. Existing
tools were not designed to treat AI behaviour itself as an operational incident.

## 2. What happens if teams don't have this?

Slow, manual investigation ("log archaeology"); conflicting or incomplete explanations
across teams; increased legal and regulatory exposure; loss of confidence in deploying
autonomous AI; and overly constrained or disabled AI systems. Many organisations end up
turning off AI features not because the models fail, but because failures cannot be
explained or controlled.

## 3. How is this different from LLM observability tools?

Observability focuses on model calls and outputs — it helps you *see* what happened.
This focuses on incident lifecycle management and accountability — it helps you
respond, control, and prove governance.

| Capability | LLM Observability | This Platform |
| --- | --- | --- |
| Trace model calls | Yes | Yes |
| Prompt/version diffs | Partial | Yes |
| End-to-end agent execution | No | Yes |
| Incident creation & ownership | No | Yes |
| Mitigations with attribution | No | Logged (live execution is roadmap) |
| Blast-radius analysis | No | Yes |
| Audit-support incident reports | No | Yes |

## 4. Why can't traditional monitoring and logging handle this?

Traditional monitoring is built for system failures, not semantic ones. AI failures
often occur when APIs return `200 OK`, latency is normal, and infrastructure is
healthy — the failure lives in decision logic, prompt framing, policy interpretation,
or model behaviour. Logs, where they exist, lack semantic context, version awareness,
unified execution graphs, and incident-level structure.

## 5. What counts as an "AI incident"?

Any production behaviour that violates policy or compliance requirements, causes
incorrect or harmful user impact, exposes or mishandles sensitive data, creates legal/
regulatory/reputational risk, or requires rollback, mitigation, or explanation. Not all
incidents are outages — many are quiet, high-impact failures found after the fact.

## 6. How are incidents detected?

Via policy/guardrail violations, human escalation, customer complaints mapped to AI
actions, evaluation/reconciliation failures, or anomalous behaviour. The key difference
is that detection creates a *structured incident record*, not just an alert.
*(Implemented: rule-based detection in `aiforensics.detect`.)*

## 7. What does "reconstruction" mean in practice?

A complete, version-accurate view of the system at the time of failure: model and
configuration, prompt template and rendered prompt, agent logic, tool calls and
arguments, policy checks and outcomes, external interactions, and request context — all
linked into a single execution graph and timeline. *(Implemented: `aiforensics.reconstruct`.)*

## 8. How does this help with root-cause analysis?

By correlating failures with the exact prompt, model, and policy versions, highlighting
what changed relative to known-good behaviour, surfacing patterns across failing runs,
and showing where decision logic broke down — moving teams from speculation to evidence.
*(Implemented: `aiforensics.diff`.)*

## 9. How does this help with blast-radius analysis?

Once a failure is identified, it answers: which runs used the faulty version, how many
users or actions were affected, over what window, and which downstream actions need
remediation — a semantic blast radius infrastructure tools cannot provide.
*(Implemented: `aiforensics.blast_radius`.)*

## 10. How does this help during an active incident?

Teams can quickly identify the failure point, compare against known-good runs, roll back
prompts/models/policies, disable tools or route to human review, and log all mitigations
automatically — so the response itself becomes evidence of control. *(Implemented:
response logging in `aiforensics.respond`; live execution of controls is planned.)*

## 11. How does this support compliance, audits, and legal review?

It generates audit-support evidence by default: incident timelines, candidate
contributing-change summaries, version diffs, mitigation actions, and
impact/blast-radius assessments, exportable to support the EU AI Act, SOC 2 /
ISO 27001, internal risk committees, and legal discovery. The reports aid an audit;
they are not by themselves a chain-of-custody system (access control, retention, and
PII redaction are platform concerns). *(Implemented: Markdown/JSON/HTML reports in
`aiforensics.report`, labelled by evidence basis.)*

## 12. Who is this for?

Primary: applied AI / LLM engineers and AI platform / MLOps leads. Secondary:
engineering managers and heads of AI, and responsible-AI, governance, risk, and
compliance teams. Best-fit organisations run AI systems that take real-world actions,
handle sensitive data, or face regulatory, contractual, or reputational risk.

## 13. Which industries benefit most?

Those with high-consequence AI decisions: financial services, healthcare, legal and
compliance-driven SaaS, enterprise internal AI platforms, and customer-support
automation at scale.

## 14. Is this meant to replace human oversight?

No. It supports human decision-making by making failures visible, providing full
context, and enforcing structured response workflows. Human judgement remains essential
— but no longer blind or under-informed.

## 15. How does this reduce risk rather than add overhead?

By shortening root-cause analysis and incident response, reducing manual debugging and
documentation, preventing repeat failures through version attribution, and providing
defensible evidence of control — shifting teams from reactive damage control to
operational confidence.

## 16. What makes this defensible as a product?

Deep integration into AI execution paths, an immutable and accumulating forensic
history, workflow lock-in across engineering, leadership, and compliance, and alignment
with emerging regulatory standards. Once embedded, it becomes the system of record for
AI operations.

## 17. Why is this needed now?

Three forces are converging: AI systems are becoming more autonomous, regulatory
scrutiny is increasing, and AI failures are becoming public and costly. Teams are
slowing or blocking deployment not because AI doesn't work, but because failures cannot
be controlled or explained.

---

This is not about better dashboards. It is about accountability, control, and trust in
production AI systems — a forensic ledger that integrates with existing systems.
