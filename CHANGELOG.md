# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres
to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `validate` command and `validate_dataset()` — evidence-quality / completeness
  checks (duplicate ids, clock skew, out-of-order events, dangling causal links,
  partial instrumentation around actions).
- Enforcement-aware detection: a failed policy check followed by an action is rated
  `blocking_control_bypassed` (critical) only when the check's enforcement mode was
  blocking, `control_gap` (high) when advisory, and is explicitly marked as
  *inferred from event order* when the enforcement mode is missing. Where possible,
  detection confirms the action acted on the same subject the check flagged.
- Multi-finding detection: `evaluate_run()` now returns all contributing findings
  (most severe first) and incidents retain them in the summary instead of first-wins.
- Ledger external anchoring: `seal` prints the chain head, `verify --expect-head`
  enforces it (defends against a wholesale rewrite-and-reseal), and the ledger file
  records `head`. New `chain_head()` helper.
- Reports now carry an **Evidence Quality** section and label each section by
  evidence basis (observed vs inferred); JSON output gains `evidence_quality`,
  `root_cause.basis`/`caveat`, and a top-level `disclaimer`.

### Changed

- Honest-language pass: the version diff is presented as **candidate contributing
  changes** (correlation, not proven causation); reports are described as
  **audit-support** rather than "audit-ready". README gains an "Evidence basis and
  honest limits" section. No change to what the engine computes.

## [0.1.0] - 2026-06-28

Initial public release — the open-source core of an AI incident response and
forensics engine. A complete closed loop from instrumentation to audit-ready
report, shipped as a zero-dependency Python library and CLI.

### Added

- Typed data model and JSON evidence bundles with reference-integrity validation.
- Local instrumentation SDK (`EvidenceRecorder`) and a runnable demo agent.
- Reconstruction engine: timeline, execution graph, and failure-point detection
  (including semantic failures that return no API error).
- Root-cause version diffing against the last known-good run (prompt, model,
  policy, agent config).
- Blast-radius analysis: affected runs, distinct users, exposure window, and the
  downstream actions needing remediation.
- Rule-based detection that emits structured incident records.
- Response logging with attribution (`respond`).
- Tamper-evident SHA-256 hash-chained evidence ledger (`seal` / `verify`).
- Reporting in Markdown, JSON, and HTML, plus a CLI (`reconstruct`, `diff`,
  `blast-radius`, `detect`, `respond`, `seal`, `verify`, `report`, `investigate`).
- Test suite (22 tests) and CI across Python 3.10–3.12 with `ruff`, `mypy`, and an
  end-to-end CLI smoke test.

[Unreleased]: https://github.com/mpocress/ai-incident-forensics/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/mpocress/ai-incident-forensics/releases/tag/v0.1.0
