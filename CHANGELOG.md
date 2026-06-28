# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres
to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
