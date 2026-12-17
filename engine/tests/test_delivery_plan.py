"""Plan-, Receipt-, Materialize-, Stage-, No-Replace- und Verify-Pfade."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import delivery
from foley_engine.store import StoreError, _payload_hash

UUID = "00000000-0000-4000-8000-000000000001"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _Cursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _DB:
    def __init__(self, row=None, error=None):
        self.row = row
        self.error = error

    def execute(self, sql, params=None):
        if self.error is not None:
            raise self.error
        return _Cursor(self.row)


def _p(db=None):
    return SimpleNamespace(id=UUID, db=db, root=None)


def test_build_plan_paths():
    expected = {"items": [
        {"candidate_id": "u", "action": "unchanged"},
        {"candidate_id": "c", "action": "new"},
        {"candidate_id": "b", "action": "new"},
    ], "blocked": [{"candidate_id": "b"}]}
    assert delivery._build_plan(expected) == [
        {"candidate_id": "c", "action": "new"}]
    with pytest.raises(delivery.ExportError) as caught:
        delivery._build_plan({"items": [{"candidate_id": "u",
                                         "action": "unchanged"}],
                              "blocked": []})
    assert caught.value.code == "NOTHING_TO_EXPORT"


def test_lookup_receipt_paths(monkeypatch, tmp_path):
    assert delivery._lookup_receipt(
        _p(_DB(error=sqlite3.Error("x"))), "t",
        {"candidate_ids": [], "kind": "folder", "mode": "full"},
        tmp_path, "f") is None

    args = {"candidate_ids": [], "kind": "folder", "mode": "full"}
    params = {"candidate_ids": [], "target_token": delivery._target_token(
        tmp_path), "kind": "folder", "mode": "full", "preview_hash": "f"}
    digest = _payload_hash("export.start", UUID, params)
    row = {"method": "export.start", "payload_hash": digest,
           "response_json": '{"run_id":1}'}
    assert delivery._lookup_receipt(
        _p(_DB(row=row)), "t", args, tmp_path, "f") is None

    row_json = {**row, "response_json": "{"}
    with pytest.raises(StoreError) as caught:
        delivery._lookup_receipt(_p(_DB(row=row_json)), "t", args, tmp_path,
                                 "f")
    assert caught.value.code == "RECEIPT_CORRUPT"
    row_list = {**row, "response_json": "[]"}
    with pytest.raises(StoreError) as caught:
        delivery._lookup_receipt(_p(_DB(row=row_list)), "t", args, tmp_path,
                                 "f")
    assert caught.value.code == "RECEIPT_CORRUPT"

    zip_args = {**args, "zip_name": "a.zip"}
    zip_params = {**params, "zip_name": "a.zip"}
    zip_digest = _payload_hash("export.start", UUID, zip_params)
    zip_row = {"method": "export.start", "payload_hash": zip_digest,
               "response_json": '{"run_id":"r1","name":"a.zip"}'}
    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: {"state": "prepared"})
    assert delivery._lookup_receipt(_p(_DB(row=zip_row)), "t", zip_args,
                                    tmp_path, "f") is None

    row_name = {**row, "response_json": '{"run_id":"r1","name":"fallback"}'}
    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: (_ for _ in ()).throw(
                            delivery.ledger.LedgerError("x")))
    assert delivery._lookup_receipt(_p(_DB(row=row_name)), "t", args,
                                    tmp_path, "f") is None

    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a: {"state": "committed", "entries": [1, 2],
                                    "published_physical_ref": 1})
    result = delivery._lookup_receipt(_p(_DB(row=row_name)), "t", args,
                                      tmp_path, "f")
    assert result["name"] == "fallback" and result["count"] == 2


def test_cleanup_staging_error(monkeypatch, tmp_path):
    monkeypatch.setattr(delivery.shutil, "rmtree",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    delivery._cleanup_staging(tmp_path)


def _plan_item(name="a_v001.wav", **overrides):
    row = {"name": name, "artifact_id": "art1", "candidate_id": "cand1",
           "revision_id": "rev1", "format_hash": "f" * 64,
           "sample_rate": 48000, "channels": 1, "frames": 10,
           "audio_sha256": _sha(b"audio"),
           "sidecar_sha256": _sha(b"sidecar"),
           "stable_fingerprint": "s" * 64, "action": "new"}
    row.update(overrides)
    return row


def test_materialize_plan_paths(tmp_path, monkeypatch):
    staged = tmp_path / "staged"
    staged.mkdir()
    src = tmp_path / "src"
    src.mkdir()
    (src / "a_v001.wav").write_bytes(b"audio")
    (src / "a_v001.wav.provenance.json").write_bytes(b"sidecar")
    monkeypatch.setattr(delivery, "_verify_artifact_pair",
                        lambda *a: {"audio": str(src / "a_v001.wav"),
                                    "sidecar": str(
                                        src / "a_v001.wav.provenance.json")})
    with pytest.raises(delivery.ExportError) as caught:
        delivery._materialize_plan(None, {}, [_plan_item(), _plan_item()],
                                   staged)
    assert caught.value.code == "NAME_COLLISION"
    for path in staged.iterdir():
        path.unlink()

    (staged / "a_v001.wav").write_bytes(b"old")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._materialize_plan(None, {}, [_plan_item()], staged)
    assert caught.value.code == "STAGING_CONFLICT"
    (staged / "a_v001.wav").unlink()

    monkeypatch.setattr(delivery, "_verify_artifact_pair",
                        lambda *a: (_ for _ in ()).throw(ValueError("bad")))
    with pytest.raises(delivery.ExportError, match="bad"):
        delivery._materialize_plan(None, {}, [_plan_item()], staged)
    monkeypatch.setattr(delivery, "_verify_artifact_pair",
                        lambda *a: {"audio": str(src / "a_v001.wav"),
                                    "sidecar": str(
                                        src / "a_v001.wav.provenance.json")})
    with pytest.raises(delivery.ExportError) as caught:
        delivery._materialize_plan(None, {},
                                   [_plan_item(audio_sha256="0" * 64)],
                                   staged)
    assert caught.value.code == "AUDIO_DRIFT"
    for path in staged.iterdir():
        path.unlink()
    with pytest.raises(delivery.ExportError) as caught:
        delivery._materialize_plan(None, {},
                                   [_plan_item(sidecar_sha256="0" * 64)],
                                   staged)
    assert caught.value.code == "SIDECAR_DRIFT"


def test_stage_member_list_and_publish_paths(tmp_path, monkeypatch):
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "a.wav").write_bytes(b"a")
    (staged / "subdir").mkdir()
    assert delivery._stage_member_list(staged) == ["a.wav"]
    (staged / "b.wav").write_bytes(b"b")
    monkeypatch.setattr(delivery.mf, "member_name", lambda _rel: "same")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._stage_member_list(staged)
    assert caught.value.code == "NAME_COLLISION"

    with pytest.raises(delivery.ExportError) as caught:
        delivery._same_volume(tmp_path / "missing" / "a",
                              tmp_path / "missing" / "b")
    assert caught.value.code == "SAME_VOLUME_REQUIRED"

    src = tmp_path / "source.wav"
    src.write_bytes(b"x")
    final = tmp_path / "final.wav"
    monkeypatch.setattr(delivery, "_same_volume", lambda *a: False)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._publish_no_replace(src, final, kind="zip")
    assert caught.value.code == "SAME_VOLUME_REQUIRED"
    monkeypatch.setattr(delivery, "_same_volume", lambda *a: True)
    final.write_bytes(b"y")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._publish_no_replace(src, final, kind="zip")
    assert caught.value.code == "TARGET_EXISTS"
    final.unlink()
    fake_os = SimpleNamespace(name="posix",
                              rename=lambda s, d: Path(s).rename(d),
                              link=lambda s, d, follow_symlinks=False:
                              d.write_bytes(Path(s).read_bytes()))
    monkeypatch.setattr(delivery, "os", fake_os)
    folder = tmp_path / "folder"
    folder.mkdir()
    folder_final = tmp_path / "folder-final"
    delivery._publish_no_replace(folder, folder_final, kind="folder")
    assert not folder.exists()
    zip_final = tmp_path / "final2.wav"
    delivery._publish_no_replace(src, zip_final, kind="zip")
    assert zip_final.read_bytes() == b"x" and not src.exists()


def test_verify_export_error_paths(tmp_path, monkeypatch):
    with pytest.raises(delivery.ExportError) as caught:
        delivery.verify_export(str(tmp_path / "missing"))
    assert caught.value.code == "PATH_MISSING"
    text = tmp_path / "x.txt"
    text.write_bytes(b"x")
    report = delivery.verify_export(text)
    assert report["status"] == "invalid"
    assert report["issues"][0]["code"] == "NOT_FOLDER_OR_ZIP"

    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "manifest.json").write_bytes(b"{}")
    monkeypatch.setattr(Path, "read_bytes",
                        lambda _self: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_folder(folder, {"issues": []})
    assert caught.value.code == "MANIFEST_UNREADABLE"
    monkeypatch.setattr(Path, "read_bytes",
                        lambda _self: b"x" * (delivery.mf.MANIFEST_LIMIT + 1))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_folder(folder, {"issues": []})
    assert caught.value.code == "MANIFEST_LIMIT"
    monkeypatch.undo()
    (folder / "manifest.json").write_bytes(b"{")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_folder(folder, {"issues": []})
    assert caught.value.code == "MANIFEST_INVALID"
