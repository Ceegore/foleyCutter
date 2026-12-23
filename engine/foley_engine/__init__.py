"""Foley Sound Studio -- Engine-Kern.

Oeffentliche Paketkonstanten und Hilfsfunktionen. Kein Code in diesem Modul
darf beim Import Prozesse starten, DB oeffnen oder Netzwerk nutzen.
"""

from __future__ import annotations

BUILD = "engine-p0b-p1d"
PROTOCOL_VERSION = 1
CONTRACT_ID = "foley-rpc/1"
SCHEMA_VERSION = 1

FEATURES = (
    "ui.language",
    "doctor",
    "project.create",
    "project.open",
    "project.close",
    "get_state",
    "shutdown",
    "import.preview",
    "import.commit",
    "tracks.list",
    "editor.commit",
    "proposal.list",
    "proposal.adopt",
    "proposal.dismiss",
    "candidates.list",
    "candidates.detail",
    "media.info",
    "media.peaks",
    "editor.save_draft",
    "editor.get_draft",
    "editor.reset",
    "review.set",
    "review.bulk",
    "review.undo",
    "review.action",
    "export.preview",
    "export.start",
    "export.verify",
    "verify.export",
)

__all__ = [
    "BUILD",
    "PROTOCOL_VERSION",
    "CONTRACT_ID",
    "SCHEMA_VERSION",
    "FEATURES",
]
