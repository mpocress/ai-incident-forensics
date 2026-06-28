# Security Policy

## Supported versions

This project is at an early stage (`v0.1.x`). Security fixes are applied to the
latest released version only.

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |
| < 0.1   | No        |

## Reporting a vulnerability

Please **do not** open a public issue for security problems.

Instead, report privately through GitHub's
[private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability):
open the repository's **Security** tab and choose **Report a vulnerability**.

Please include:

- a description of the issue and its impact,
- steps to reproduce, and
- any suggested remediation.

You can expect an initial acknowledgement within a few days. Once a fix is
available, a patched release will be published and the report credited (if you
wish).

## Scope notes

`aiforensics` is a local, zero-dependency forensic engine that reads evidence
bundles from disk. It does not open network sockets, run a server, or execute
remediation against live systems. Evidence bundles are treated as **trusted
input**; do not run the tool on bundles from an untrusted source without review.
