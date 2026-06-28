"""Tamper-evident evidence ledger.

The evidence ledger is the spine legal and compliance ultimately trust, so it
must be more than an ordered list: it must be hard to alter after the fact. This
module seals an ordered event stream into a hash chain -- each entry binds the
hash of its event payload to the hash of the previous entry, so changing,
inserting, or deleting any event downstream invalidates every entry after it.

This is a real, verifiable implementation (SHA-256), not a mock. It is the
single-node, local form of the "append-only, hash-chained ledger" the platform
design calls for; distributed storage and per-tenant keys remain out of scope.

**Honest limit on what this proves.** A hash chain proves that the sealed entries
are *internally consistent* -- no entry was altered, inserted, or deleted *relative
to the chain*. It does **not**, on its own, stop an attacker who can rewrite the
whole ledger and re-seal it from scratch: re-running the seal over forged events
produces a perfectly valid chain. Tamper-*evidence* therefore depends on anchoring
the chain head (the final ``entry_hash``) somewhere the attacker cannot also rewrite
-- an out-of-band record, a notarisation/timestamping service, or append-only WORM
storage. ``dump_ledger`` records the head and ``verify`` can check an expected head
(``--expect-head``) so that external anchor can be enforced. Anchoring and signing
the head is the platform-side hardening; this core provides the verifiable chain and
the anchor point.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .models import Dataset, Event
from .serialize import event_to_dict

GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class SealedEntry:
    index: int
    run_id: str
    event_id: str
    timestamp_iso: str
    payload_hash: str
    prev_hash: str
    entry_hash: str


def _payload_hash(event: Event) -> str:
    """Hash a canonical (key-sorted) JSON encoding of the event payload."""
    canonical = json.dumps(event_to_dict(event), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _entry_hash(prev_hash: str, payload_hash: str, index: int) -> str:
    return hashlib.sha256(f"{index}:{prev_hash}:{payload_hash}".encode("utf-8")).hexdigest()


def seal_events(events: list[Event]) -> list[SealedEntry]:
    """Seal an ordered list of events into a hash chain."""
    entries: list[SealedEntry] = []
    prev_hash = GENESIS_HASH
    for index, event in enumerate(events):
        payload_hash = _payload_hash(event)
        entry_hash = _entry_hash(prev_hash, payload_hash, index)
        entries.append(
            SealedEntry(
                index=index,
                run_id=event.run_id,
                event_id=event.event_id,
                timestamp_iso=event.timestamp.isoformat(),
                payload_hash=payload_hash,
                prev_hash=prev_hash,
                entry_hash=entry_hash,
            )
        )
        prev_hash = entry_hash
    return entries


def seal_dataset(dataset: Dataset) -> list[SealedEntry]:
    """Seal every event across every run, ordered globally by timestamp."""
    all_events: list[Event] = []
    for run in dataset.runs.values():
        all_events.extend(run.events)
    all_events.sort(key=lambda e: (e.timestamp, e.run_id, e.event_id))
    return seal_events(all_events)


def chain_head(entries: list[SealedEntry]) -> str:
    """The chain's head hash -- the value to anchor externally so the ledger cannot
    be silently rewritten and re-sealed. Empty chains hash to the genesis value."""
    return entries[-1].entry_hash if entries else GENESIS_HASH


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    entry_count: int
    broken_at: int | None = None
    message: str = ""


def verify_chain(
    entries: list[SealedEntry], *, expect_head: str | None = None
) -> VerificationResult:
    """Recompute the chain and report the first entry (if any) that fails.

    Internal consistency proves no entry was altered *relative to the chain*. To
    also defend against a wholesale rewrite-and-reseal, pass ``expect_head`` with a
    head hash obtained from a trusted out-of-band anchor; verification then fails if
    the recomputed head does not match it.
    """
    prev_hash = GENESIS_HASH
    for entry in entries:
        expected = _entry_hash(prev_hash, entry.payload_hash, entry.index)
        if entry.prev_hash != prev_hash:
            return VerificationResult(
                False, len(entries), entry.index,
                f"entry {entry.index} ({entry.event_id}): prev_hash does not chain",
            )
        if entry.entry_hash != expected:
            return VerificationResult(
                False, len(entries), entry.index,
                f"entry {entry.index} ({entry.event_id}): entry_hash mismatch (payload altered?)",
            )
        prev_hash = entry.entry_hash

    if expect_head is not None and prev_hash != expect_head:
        return VerificationResult(
            False, len(entries), None,
            "chain is internally consistent but its head does not match the expected "
            f"anchor ({prev_hash[:16]}... != {expect_head[:16]}...) -- possible rewrite-and-reseal",
        )
    return VerificationResult(True, len(entries), None, "chain intact")


# -- persistence ------------------------------------------------------------ #

def dump_ledger(entries: list[SealedEntry], path: str | Path) -> None:
    payload = {
        "algorithm": "sha256-chain",
        "genesis": GENESIS_HASH,
        "head": chain_head(entries),
        "entries": [
            {
                "index": e.index,
                "run_id": e.run_id,
                "event_id": e.event_id,
                "timestamp": e.timestamp_iso,
                "payload_hash": e.payload_hash,
                "prev_hash": e.prev_hash,
                "entry_hash": e.entry_hash,
            }
            for e in entries
        ],
    }
    Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_ledger(path: str | Path) -> list[SealedEntry]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        SealedEntry(
            index=e["index"],
            run_id=e["run_id"],
            event_id=e["event_id"],
            timestamp_iso=e["timestamp"],
            payload_hash=e["payload_hash"],
            prev_hash=e["prev_hash"],
            entry_hash=e["entry_hash"],
        )
        for e in raw["entries"]
    ]
