"""Status-, Handle- und Preview-Fehlerpfade der Delivery."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from foley_engine import delivery
from foley_engine import export_managed
from foley_engine.store import StoreError

UUID = "00000000-0000-4000-8000-000000000001"


class _Cursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _DB:
    def __init__(self, row):
        self.row = row

    def execute(self, sql, params=None):
        return _Cursor(self.row)


def _p(row=None):
    return SimpleNamespace(id=UUID, db=_DB(row), root=None)


def _target(tmp_path):
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    return target


def _item(cid, name="a_v001.wav"):
    return {
        "candidate_id": cid, "revision_id": "r1", "artifact_id": "a1",
        "format_hash": "f" * 64, "sample_rate": 48000, "channels": 2,
        "frames": 10, "name": name, "path": name,
        "audio_sha256": "a" * 64, "sidecar_sha256": "b" * 64,
        "size_bytes": 1, "sidecar_size_bytes": 1,
        "stable_fingerprint": "", "action": "new",
    }


def _preview_deps(monkeypatch, tmp_path, ids, *, kind="folder",
                   mode="full", detail=None, revision=None, review=None,
                   artifact=None, blocked=None, resolve=None):
    target = _target(tmp_path)
    monkeypatch.setattr(delivery, "_validate_preview_args",
                        lambda *a, **k: {"candidate_ids": ids,
                                         "target": target, "kind": kind,
                                         "mode": mode, "zip_name": None})
    if detail is not None:
        monkeypatch.setattr(delivery, "_library_detail", detail)
    if revision is not None:
        monkeypatch.setattr(delivery, "_current_revision_row", revision)
    if review is not None:
        monkeypatch.setattr(delivery, "_latest_review", review)
    monkeypatch.setattr(delivery, "_qc_severities", lambda *a: {})
    if artifact is not None:
        monkeypatch.setattr(delivery, "_artifact_for_revision", artifact)
    if blocked is not None:
        monkeypatch.setattr(delivery, "_blocked_for", blocked)
    if resolve is not None:
        monkeypatch.setattr(delivery, "_resolve_pair", resolve)
    return target


def test_status_and_handle_errors(monkeypatch, tmp_path):
    with pytest.raises(delivery.ExportError) as caught:
        delivery.status(None, {}, {"kind": "bad"})
    assert caught.value.code == "BAD_KIND"
    with pytest.raises(delivery.ExportError) as caught:
        delivery.status(None, {}, {"kind": "folder", "target": 1})
    assert caught.value.code == "BAD_TARGET"

    target = _target(tmp_path)
    monkeypatch.setattr(delivery.ledger, "schema_ready", lambda *a: False)
    assert delivery.status(_p(), {}, {"kind": "folder",
                                      "target": str(target)})["pending"] is False

    with pytest.raises(delivery.ExportError) as caught:
        delivery.handle(None, {}, 1, {})
    assert caught.value.code == "BAD_METHOD"
    monkeypatch.setattr(delivery, "verify", lambda *a: {"verified": True})
    monkeypatch.setattr(delivery, "recover", lambda *a: {"recovered": True})
    assert delivery.handle(None, {}, "export.verify", {"kind": "folder"}) == {
        "verified": True}
    assert delivery.handle(None, {}, "export.recover", {"kind": "folder"}) == {
        "recovered": True}
    with pytest.raises(delivery.ExportError) as caught:
        delivery.handle(None, {}, "unknown.method", {})
    assert caught.value.code == "UNKNOWN_METHOD"
    monkeypatch.setattr(export_managed, "handle",
                        lambda *a: {"managed": True})
    assert delivery.handle(None, {}, "export.preview",
                           {"kind": "managed"}) == {"managed": True}


def test_preview_managed_and_ledger_error(monkeypatch, tmp_path):
    target = _preview_deps(monkeypatch, tmp_path, [UUID], kind="managed")
    monkeypatch.setattr(export_managed, "handle",
                        lambda *a: {"managed_preview": True})
    assert delivery.preview(None, {}, {"kind": "managed"}) == {
        "managed_preview": True}

    target = _preview_deps(monkeypatch, tmp_path, [UUID], mode="delta")
    monkeypatch.setattr(delivery.ledger, "schema_ready", lambda *a: True)
    monkeypatch.setattr(delivery.ledger, "baseline_map",
                        lambda *a: (_ for _ in ()).throw(
                            delivery.ledger.LedgerError("corrupt")))
    with pytest.raises(delivery.ExportError) as caught:
        delivery.preview(_p({"id": "tid"}), {}, {"kind": "folder"})
    assert caught.value.code == "LEDGER_CORRUPT"


def test_preview_blocked_item_paths(monkeypatch, tmp_path):
    _preview_deps(monkeypatch, tmp_path, [UUID],
                  detail=lambda *a: (_ for _ in ()).throw(ValueError("bad")))
    result = delivery.preview(_p(), {}, {"kind": "folder"})
    assert result["blocked"][0]["code"] == "candidate_error"

    _preview_deps(monkeypatch, tmp_path, [UUID],
                  detail=lambda *a: {"candidate_id": UUID, "decision": "x"},
                  revision=lambda *a: None)
    result = delivery.preview(_p(), {}, {"kind": "folder"})
    assert result["blocked"][0]["code"] == "no_current_revision"

    _preview_deps(
        monkeypatch, tmp_path, [UUID],
        detail=lambda *a: {"candidate_id": UUID, "decision": "accepted"},
        revision=lambda *a: {"revision_id": "r1"},
        review=lambda *a: {"decision": "accepted", "ack": []},
        artifact=lambda *a: {"id": "art1"},
        blocked=lambda *a, **k: [],
        resolve=lambda *a: (_ for _ in ()).throw(
            delivery.ExportError("PAIR_BAD")))
    result = delivery.preview(_p(), {}, {"kind": "folder"})
    assert result["blocked"][0]["reasons"][0]["code"] == "PAIR_BAD"

    _preview_deps(
        monkeypatch, tmp_path, [UUID],
        detail=lambda *a: {"candidate_id": UUID, "decision": "accepted"},
        revision=lambda *a: {"revision_id": "r1"},
        review=lambda *a: {"decision": "accepted", "ack": []},
        artifact=lambda *a: {"id": "art1"},
        blocked=lambda *a, **k: [],
        resolve=lambda *a: (_ for _ in ()).throw(StoreError("X", "store")))
    result = delivery.preview(_p(), {}, {"kind": "folder"})
    assert result["blocked"][0]["reasons"][0]["code"] == "X"


def test_preview_collision_and_retained_paths(monkeypatch, tmp_path):
    ids = [UUID, "00000000-0000-4000-8000-000000000002"]
    _preview_deps(
        monkeypatch, tmp_path, ids,
        detail=lambda p, cid: {"candidate_id": cid, "decision": "accepted"},
        revision=lambda *a: {"revision_id": "r1"},
        review=lambda *a: {"decision": "accepted", "ack": []},
        artifact=lambda *a: {"id": "art1"},
        blocked=lambda *a, **k: [],
        resolve=lambda p, t, dto, art, rev: _item(dto["candidate_id"]))
    result = delivery.preview(_p(), {}, {"kind": "folder"})
    assert any(b["reasons"][0]["code"] == "name_collision"
               for b in result["blocked"])

    baseline = {"old": {"path_key": "a_v001.wav", "logical_path": "a_v001.wav",
                        "stable_fingerprint": "s", "audio_sha256": "a"}}
    _preview_deps(
        monkeypatch, tmp_path, [UUID], mode="delta",
        detail=lambda *a: {"candidate_id": UUID, "decision": "accepted"},
        revision=lambda *a: {"revision_id": "r1"},
        review=lambda *a: {"decision": "accepted", "ack": []},
        artifact=lambda *a: {"id": "art1"},
        blocked=lambda *a, **k: [],
        resolve=lambda *a: _item(UUID))
    monkeypatch.setattr(delivery.ledger, "schema_ready", lambda *a: True)
    monkeypatch.setattr(delivery.ledger, "baseline_map",
                        lambda *a: baseline)
    monkeypatch.setattr(delivery, "_resolve_baseline_state",
                        lambda *a: {})
    result = delivery.preview(_p({"id": "tid"}), {}, {"kind": "folder"})
    assert any(b["reasons"][0]["code"] == "name_collision_retained"
               for b in result["blocked"])
