"""Produktnaher RPC-Test fuer die Batch-Methoden ueber stdio.

Reale Aussenflaeche: ``python -m foley_engine controller --stdio`` in einem
Subprozess, JSON Lines auf stdin/stdout. Es werden keine internen Module
importiert und nichts gemockt. Die Fixtures ``workdir`` und ``media`` werden
aus ``test_rpc_product`` wiederverwendet (synthetisches Impuls-MKV).

Abgedeckt:

* ``import.commit`` einer echten MKV-Quelle ueber RPC.
* ``batch.create`` / ``batch.start`` mit Idempotenz-Token.
* Gebundenes Polling auf ``batch.status`` bis zu einem echten Endzustand;
  es wird keine Prozentzahl erfunden, sondern auf Jobs/Items gepollt.
* ``batch.list`` enthaelt den Batch mit denselben Zaehlern.
* Mindestens ein automatischer Kandidat entsteht; die Kandidaten-IDs aus
  ``batch.status`` sind exakt die IDs aus ``candidates.list`` und ihre
  Artefakte sind ueber ``media.info`` aufloesbar.
"""

from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
ENGINE = HERE.parents[1]
for _p in (str(ENGINE), str(ENGINE.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from test_rpc_product import ControllerProcess, media, workdir  # noqa: E402, F401


TERMINAL = frozenset({
    "completed", "completed_with_issues", "cancelled", "interrupted",
})
POLL_TIMEOUT_S = 120.0
POLL_INTERVAL_S = 0.05


def _poll_terminal(ctl: ControllerProcess, batch_id: str) -> dict:
    deadline = time.monotonic() + POLL_TIMEOUT_S
    last: dict = {}
    while time.monotonic() < deadline:
        last = ctl.ok("batch.status", {"batch_id": batch_id})
        if last["state"] in TERMINAL:
            return last
        time.sleep(POLL_INTERVAL_S)
    raise AssertionError(
        "Batch erreichte keinen Endzustand innerhalb der Poll-Grenze: "
        f"state={last.get('state')!r} items={last.get('items')!r}"
    )


def _import_media(ctl: ControllerProcess, path: Path) -> dict:
    imp = ctl.ok("import.commit", {
        "paths": [str(path)],
        "copy_mode": "copy",
        "recurse": False,
        "mutation_token": "imp-batch-" + uuid.uuid4().hex,
    })
    assert not imp["errors"], imp
    assert len(imp["items"]) == 1
    track = imp["items"][0]
    assert track["rate"] == 48000 and track["frames"] > 0
    return track


def _assert_schema(ctl: ControllerProcess, method: str, payload: dict) -> None:
    """Validiert die Antwort erneut gegen das Vertrags-Result-Schema."""
    import jsonschema

    spec = __import__("json").loads(
        (ENGINE / "contracts" / "batch.json").read_text(encoding="utf-8"))
    schema = spec[method]["result"]
    errs = list(jsonschema.Draft202012Validator(schema).iter_errors(payload))
    assert not errs, [e.message for e in errs]


def test_batch_rpc_vertical(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    mkvs: Path = workdir["media"]

    hello = ctl.ok("hello", {"protocol_version": 1})
    assert hello["protocol_version"] == 1

    created = ctl.ok("project.create", {
        "root": str(workdir["project"]), "name": "Batch-RPC"})
    assert created["project_id"]

    track = _import_media(ctl, mkvs)
    assignment_id = track["assignment_id"]

    # Batch anlegen (idempotent) und starten.
    create_params = {
        "assignment_ids": [assignment_id],
        "profile": "event",
        "mutation_token": "bc-" + uuid.uuid4().hex,
    }
    batch_dto = ctl.ok("batch.create", create_params)
    _assert_schema(ctl, "batch.create", batch_dto)
    batch_id = batch_dto["batch_id"]
    assert ctl.ok("batch.create", create_params) == batch_dto

    start_params = {
        "batch_id": batch_id,
        "mutation_token": "bs-" + uuid.uuid4().hex,
    }
    started = ctl.ok("batch.start", start_params)
    _assert_schema(ctl, "batch.start", started)
    assert started["state"] in {"running", "queued"}
    assert ctl.ok("batch.start", start_params) == started

    # Gebundenes Polling bis zum echten Endzustand.
    final = _poll_terminal(ctl, batch_id)
    _assert_schema(ctl, "batch.status", final)
    assert final["total"] == 1
    assert final["succeeded"] + final["failed"] == 1
    assert final["state"] in {"completed", "completed_with_issues"}

    item = final["items"][0]
    assert item["assignment_id"] == assignment_id
    assert item["state"] == "succeeded", item
    assert item["error_code"] is None
    candidate_ids = item["candidate_ids"]
    assert len(candidate_ids) >= 1, "kein automatischer Kandidat erzeugt"

    # Derselbe Batch erscheint in batch.list mit identischen Zaehlern.
    listing = ctl.ok("batch.list", {})
    _assert_schema(ctl, "batch.list", listing)
    listed = {b["batch_id"]: b for b in listing["batches"]}
    assert batch_id in listed
    assert listed[batch_id]["state"] == final["state"]
    assert listed[batch_id]["succeeded"] == final["succeeded"]
    assert listed[batch_id]["failed"] == final["failed"]

    # Kandidaten aus batch.status sind exakt die der Kandidatenliste und ihre
    # Artefakte sind aufloesbar (echte gerenderte Dateien, keine Stubs).
    cand_list = ctl.ok("candidates.list", {"limit": 50, "offset": 0})
    by_id = {c["candidate_id"]: c for c in cand_list["items"]}
    for cid in candidate_ids:
        assert cid in by_id, f"Batch-Kandidat {cid} fehlt in candidates.list"
        info = ctl.ok("media.info",
                      {"artifact_id": by_id[cid]["artifact_id"]})
        assert len(info["sha256"]) == 64

    # Aufraeumen ueber die oeffentliche RPC-Flaeche.
    closed = ctl.ok("project.close", {})
    assert closed["closed"] is True
