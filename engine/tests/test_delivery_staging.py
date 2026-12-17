"""Staging-Quelle/-Manifest und Staging-State (Ref/Legacy)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from foley_engine import delivery

RAW = b"raw"
SHA = hashlib.sha256(RAW).hexdigest()


def _pending(**overrides):
    row = {"run_id": "r1", "kind": "folder", "published_physical_ref": "ref",
           "manifest_sha256": SHA}
    row.update(overrides)
    return row


def _staged_env(monkeypatch, *, raw=RAW, doc=None, verify=None):
    monkeypatch.setattr(delivery, "_staged_source",
                        lambda root, kind, ref: root)
    if doc is None:
        doc = {"run_id": "r1"}
    if isinstance(doc, BaseException):
        monkeypatch.setattr(delivery, "_staged_manifest",
                            lambda *a: (_ for _ in ()).throw(doc))
    else:
        monkeypatch.setattr(delivery, "_staged_manifest",
                            lambda *a: (raw, doc))
    if verify is None:
        monkeypatch.setattr(delivery, "verify_export",
                            lambda *a: {"status": "ok"})
    elif isinstance(verify, BaseException):
        monkeypatch.setattr(delivery, "verify_export",
                            lambda *a: (_ for _ in ()).throw(verify))
    else:
        monkeypatch.setattr(delivery, "verify_export", lambda *a: verify)


def test_staged_source_and_manifest_errors(tmp_path, monkeypatch):
    assert delivery._staged_source(tmp_path, "folder", "ref") == tmp_path / "build"
    assert delivery._staged_source(tmp_path, "zip", "ref") == (
        tmp_path / "ref.staged.zip")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._staged_source(tmp_path, "bad", "ref")
    assert caught.value.code == "BAD_KIND"

    with pytest.raises(delivery.ExportError) as caught:
        delivery._staged_manifest(tmp_path / "missing", "folder")
    assert caught.value.code == "STAGE_UNREADABLE"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._staged_manifest(tmp_path / "missing.zip", "zip")
    assert caught.value.code == "STAGE_UNREADABLE"

    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    (bad_dir / "manifest.json").write_bytes(b"{")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._staged_manifest(bad_dir, "folder")
    assert caught.value.code == "STAGE_UNREADABLE"

    bad_zip = tmp_path / "bad.zip"
    bad_zip.write_bytes(b"not zip")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._staged_manifest(bad_zip, "zip")
    assert caught.value.code == "STAGE_UNREADABLE"


def test_staging_state_validation_and_ref_paths(tmp_path, monkeypatch):
    assert delivery._staging_state(tmp_path, {}) == (None, "invalid")
    assert delivery._staging_state(
        tmp_path, _pending(kind="bad")) == (None, "invalid")
    assert delivery._staging_state(
        tmp_path, _pending(staging_ref="../x")) == (None, "invalid")

    target = tmp_path / "target"
    target.mkdir()
    ref = target / "ref"
    ref.mkdir()
    pending = _pending(staging_ref="ref")
    _staged_env(monkeypatch, verify={"status": "ok"})
    assert delivery._staging_state(target, pending) == (ref, "valid")

    _staged_env(monkeypatch, doc=delivery.ExportError("X"))
    assert delivery._staging_state(target, pending) == (ref, "invalid")
    _staged_env(monkeypatch, doc={"run_id": "other"})
    assert delivery._staging_state(target, pending) == (ref, "invalid")
    _staged_env(monkeypatch, raw=b"other")
    assert delivery._staging_state(target, pending) == (ref, "invalid")
    _staged_env(monkeypatch, verify=RuntimeError("x"))
    assert delivery._staging_state(target, pending) == (ref, "invalid")

    _staged_env(monkeypatch)
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == ref)
    assert delivery._staging_state(target, pending) == (ref, "invalid")


def test_staging_state_legacy_paths(tmp_path, monkeypatch):
    target = tmp_path / "target"
    target.mkdir()
    pending = _pending()
    monkeypatch.setattr(delivery, "_staged_source",
                        lambda root, kind, ref: root)

    monkeypatch.setattr(Path, "iterdir",
                        lambda self: (_ for _ in ()).throw(OSError("x")))
    assert delivery._staging_state(target, pending) == (None, "missing")
    monkeypatch.undo()

    # Non-directory / non-prefixed entries are skipped, invalid manifest too.
    (target / ".foley-staging-file").write_bytes(b"x")
    root = target / ".foley-staging-a"
    root.mkdir()
    monkeypatch.setattr(delivery, "_staged_source",
                        lambda r, kind, ref: r)
    monkeypatch.setattr(delivery, "_staged_manifest",
                        lambda *a: (_ for _ in ()).throw(
                            delivery.ExportError("X")))
    assert delivery._staging_state(target, pending) == (None, "missing")

    monkeypatch.setattr(delivery, "_staged_manifest",
                        lambda *a: (RAW, {"run_id": "other"}))
    assert delivery._staging_state(target, pending) == (None, "missing")

    monkeypatch.setattr(delivery, "_staged_manifest",
                        lambda *a: (RAW, {"run_id": "r1"}))
    monkeypatch.setattr(delivery, "verify_export",
                        lambda *a: {"status": "invalid"})
    assert delivery._staging_state(target, pending) == (root, "invalid")

    monkeypatch.setattr(delivery, "verify_export",
                        lambda *a: (_ for _ in ()).throw(RuntimeError("x")))
    assert delivery._staging_state(target, pending) == (root, "invalid")

    bad_sha = _pending(manifest_sha256="0" * 64)
    assert delivery._staging_state(target, bad_sha) == (root, "invalid")

    monkeypatch.setattr(delivery, "verify_export",
                        lambda *a: {"status": "ok"})
    assert delivery._staging_state(target, pending) == (root, "valid")
