"""Klassifikation, Target-Recovery, Verify und Recovery-Validierung."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import delivery
from foley_engine import export_managed

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"
U3 = "00000000-0000-4000-8000-000000000003"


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
    return SimpleNamespace(id=U1, db=_DB(row))


def _manifest():
    entry = {"candidate_id": U1, "revision_id": U2, "artifact_id": U3,
             "format_hash": "f" * 64, "sample_rate": 48000, "channels": 1,
             "frames": 1, "name": "a_v001.wav", "path": "a_v001.wav",
             "audio_sha256": "a" * 64, "sidecar_sha256": "b" * 64,
             "size_bytes": 1, "sidecar_size_bytes": 1,
             "stable_fingerprint": "d" * 64, "action": "new"}
    doc = delivery.mf.build({
        "run_id": U1, "project_id": U2, "target_id": U3,
        "logical_target_id": "target", "delivery_kind": "folder",
        "mode": "full", "created_at": "2026-01-01T00:00:00Z"}, [entry])
    return doc, delivery.mf.dumps(doc)


def test_classify_published_paths(tmp_path, monkeypatch):
    target = tmp_path / "folder"
    target.mkdir()
    doc, raw = _manifest()
    (target / "manifest.json").write_bytes(raw)
    monkeypatch.setattr(delivery, "verify_export", lambda *a: {"status": "ok"})
    intent = {"members": delivery.mf.expected_members(doc),
              "manifest_sha256": hashlib.sha256(raw).hexdigest()}
    assert delivery._classify_published(intent, target, "folder") == "valid"

    bad_sha = {**intent, "manifest_sha256": "0" * 64}
    assert delivery._classify_published(bad_sha, target, "folder") == "conflict"
    bad_members = {**intent, "members": {"x": {"size_bytes": 1,
                                               "sha256": "x"}}}
    assert delivery._classify_published(bad_members, target,
                                        "folder") == "conflict"

    bad_raw = b"{"
    (target / "manifest.json").write_bytes(bad_raw)
    assert delivery._classify_published(
        {**intent, "manifest_sha256": hashlib.sha256(bad_raw).hexdigest()},
        target, "folder") == "conflict"

    zip_path = tmp_path / "out.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("manifest.json", raw)
    assert delivery._classify_published(intent, zip_path, "zip") == "valid"

    monkeypatch.setattr(Path, "is_dir",
                        lambda self: (_ for _ in ()).throw(OSError("x")))
    assert delivery._classify_published(intent, target, "folder") == "conflict"


def test_recover_target_paths(monkeypatch, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover_target(_p(None), target, "bad")
    assert caught.value.code == "BAD_KIND"
    monkeypatch.setattr(delivery.ledger, "schema_ready", lambda *a: False)
    assert delivery.recover_target(_p(None), target, "folder") == {
        "action": "no_ledger"}

    monkeypatch.setattr(delivery.ledger, "schema_ready", lambda *a: True)
    assert delivery.recover_target(_p(None), target, "folder") == {
        "action": "no_pending"}
    monkeypatch.setattr(delivery.ledger, "pending_intent", lambda *a: None)
    assert delivery.recover_target(_p({"id": "tid"}), target, "folder") == {
        "action": "no_pending"}

    pending = {"run_id": "r1", "published_physical_ref": "ref",
               "kind": "folder", "mode": "full"}
    monkeypatch.setattr(delivery.ledger, "pending_intent",
                        lambda *a: pending)
    monkeypatch.setattr(delivery, "_classify_published",
                        lambda *a: (_ for _ in ()).throw(
                            delivery.ExportError("X")))
    assert delivery.recover_target(_p({"id": "tid"}), target, "folder") == {
        "action": "conflict", "run_id": "r1", "code": "X"}

    monkeypatch.setattr(delivery, "_classify_published",
                        lambda *a: "valid")
    assert delivery.recover_target(_p({"id": "tid"}), target, "folder") == {
        "action": "adopt_historical", "run_id": "r1"}

    monkeypatch.setattr(delivery, "_classify_published",
                        lambda *a: "absent")
    monkeypatch.setattr(delivery, "_staging_state",
                        lambda *a: (None, "invalid"))
    assert delivery.recover_target(_p({"id": "tid"}), target, "folder") == {
        "action": "incomplete_preserve", "run_id": "r1"}


def test_verify_paths(monkeypatch, tmp_path):
    with pytest.raises(delivery.ExportError) as caught:
        delivery.verify(None, {}, {})
    assert caught.value.code == "BAD_PATH"
    monkeypatch.setattr(export_managed, "handle",
                        lambda *a: {"managed": True})
    assert delivery.verify(None, {}, {"kind": "managed",
                                      "path": "x"}) == {"managed": True}
    monkeypatch.setattr(delivery, "verify_export",
                        lambda *a: (_ for _ in ()).throw(
                            delivery.ExportError("X")))
    assert delivery.verify(None, {}, {"path": str(tmp_path)}) == {
        "status": "invalid", "issues": [{"code": "X"}]}


def test_recover_validation_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(export_managed, "handle",
                        lambda *a: {"managed": True})
    assert delivery.recover(None, {}, {"kind": "managed"}) == {
        "managed": True}
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover(None, {}, {"kind": "bad"})
    assert caught.value.code == "BAD_KIND"
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover(None, {}, {"kind": "folder", "action": "bad"})
    assert caught.value.code == "BAD_ACTION"
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover(None, {}, {"kind": "folder", "action": "finish"})
    assert caught.value.code == "BAD_TOKEN"
    with pytest.raises(delivery.ExportError) as caught:
        delivery.recover(None, {}, {"kind": "folder", "action": "finish",
                                    "mutation_token": "t", "target": 1})
    assert caught.value.code == "BAD_TARGET"
