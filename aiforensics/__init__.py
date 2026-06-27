"""aiforensics -- a forensic engine for AI incidents.

Treat AI behaviour as a first-class operational concern: reconstruct what an AI
system did, attribute a failure to a specific version change, measure the blast
radius, and export an audit-ready incident report.

The public API mirrors the four forensic stages:

    >>> from aiforensics import load_dataset, investigate, render_markdown
    >>> ds = load_dataset("examples/refund_incident/dataset.json")
    >>> forensics = investigate(ds, "INC-2026-0012")
    >>> print(render_markdown(forensics))
"""

from __future__ import annotations

from .blast_radius import BlastRadius, compute_blast_radius
from .diff import RootCause, analyse_root_cause, diff_bundles, find_last_known_good
from .loader import DatasetError, load_dataset
from .models import (
    ActionLogEntry,
    Dataset,
    Event,
    EventStatus,
    EventType,
    ExecutionRun,
    Incident,
    IncidentStatus,
    Outcome,
    Severity,
    VersionBundle,
)
from .reconstruct import ExecutionGraph, Reconstruction, TimelineEntry, reconstruct_run
from .report import (
    IncidentForensics,
    investigate,
    render_json,
    render_markdown,
    to_dict,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # loading
    "load_dataset",
    "DatasetError",
    # model
    "Dataset",
    "Event",
    "EventStatus",
    "EventType",
    "ExecutionRun",
    "Incident",
    "IncidentStatus",
    "Outcome",
    "Severity",
    "VersionBundle",
    "ActionLogEntry",
    # reconstruction
    "reconstruct_run",
    "Reconstruction",
    "TimelineEntry",
    "ExecutionGraph",
    # root cause
    "analyse_root_cause",
    "RootCause",
    "diff_bundles",
    "find_last_known_good",
    # blast radius
    "compute_blast_radius",
    "BlastRadius",
    # pipeline + reporting
    "investigate",
    "IncidentForensics",
    "render_markdown",
    "render_json",
    "to_dict",
]
