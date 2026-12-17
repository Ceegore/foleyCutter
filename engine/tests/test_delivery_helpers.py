"""Randpfadtests fuer Delivery-Helfer (Pfade, Bibliothek, Format, Preview)."""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import delivery
from foley_engine import library
from foley_engine.store import StoreError

UUID1 = "00000000-0000-4000-8000-000000000001"
UUID2 = "00000000-0000-4000-8000-000000000002"


class _Cursor:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows or []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class _DB:
    def __init__(self, *, row=None, rows=None):
        self.row = row
        self.rows = rows

    def execute(self, sql, params=None):
        return _Cursor(row=self.row, rows=self.rows)


class _P:
    def __init__(self, *, db=None, root=None):
        self.db = db
        self.root = root


def test_reparse_and_filesystem_helpers(monkeypatch, tmp_path):
    real_lstat = Path.lstat
    monkeypatch.setattr(delivery, "os", SimpleNamespace(
        lstat=lambda _p: (_ for _ in ()).throw(FileNotFoundError())))
    assert delivery._is_reparse("x") is False
    monkeypatch.setattr(delivery, "os", SimpleNamespace(
        lstat=lambda _p: SimpleNamespace(st_mode=stat.S_IFLNK,
                                         st_file_attributes=0)))
    assert delivery._is_reparse("x") is True
    monkeypatch.setattr(delivery, "os", SimpleNamespace(
        lstat=lambda _p: SimpleNamespace(st_mode=stat.S_IFREG,
                                         st_file_attributes=0x400)))
    monkeypatch.setattr(delivery, "_IS_WINDOWS", True)
    assert delivery._is_reparse("x") is True
    monkeypatch.setattr(delivery, "os", SimpleNamespace(
        lstat=lambda _p: SimpleNamespace(st_mode=stat.S_IFREG,
                                         st_file_attributes=0)))
    assert delivery._is_reparse("x") is False
    monkeypatch.setattr(delivery, "_IS_WINDOWS", False)
    assert delivery._is_reparse("x") is False

    missing = tmp_path / "missing"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._ensure_regular(missing)
    assert caught.value.code == "FILE_MISSING"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._ensure_regular(tmp_path)
    assert caught.value.code == "NOT_REGULAR"
    monkeypatch.setattr(Path, "lstat", lambda _self: SimpleNamespace(
        st_mode=stat.S_IFREG, st_file_attributes=0x400))
    monkeypatch.setattr(delivery, "_IS_WINDOWS", True)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._ensure_regular(tmp_path / "x")
    assert caught.value.code == "REPARSE_NOT_SUPPORTED"
    monkeypatch.setattr(Path, "lstat", real_lstat)

    with pytest.raises(delivery.ExportError) as caught:
        delivery._ensure_directory(missing)
    assert caught.value.code == "DIR_MISSING"
    file = tmp_path / "file"
    file.write_bytes(b"x")
    monkeypatch.undo()
    with pytest.raises(delivery.ExportError) as caught:
        delivery._ensure_directory(file)
    assert caught.value.code == "NOT_DIRECTORY"
    monkeypatch.setattr(Path, "lstat", lambda _self: SimpleNamespace(
        st_mode=stat.S_IFDIR, st_file_attributes=0x400))
    monkeypatch.setattr(delivery, "_IS_WINDOWS", True)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._ensure_directory(tmp_path)
    assert caught.value.code == "REPARSE_NOT_SUPPORTED"


def test_validate_target_paths(monkeypatch, tmp_path):
    for target, code in ((("not-a-path"), "BAD_TARGET"),
                         (Path("relative"), "BAD_TARGET"),
                         (Path("//server/share"), "UNC_NOT_SUPPORTED"),
                         (Path("C:\\x:y"), "ADS_NOT_SUPPORTED")):
        with pytest.raises(delivery.ExportError) as caught:
            delivery._validate_target_directory(target)
        assert caught.value.code == code
    assert delivery._validate_target_directory(tmp_path) == Path(
        tmp_path.resolve())


def test_library_detail_and_warning_paths(monkeypatch, tmp_path):
    with pytest.raises(delivery.ExportError) as caught:
        delivery._library_detail(None, "bad")
    assert caught.value.code == "BAD_CANDIDATE_ID"

    def raise_store(*a, **k):
        raise StoreError("X", "store")

    monkeypatch.setattr(library, "detail", raise_store)
    with pytest.raises(StoreError):
        delivery._library_detail(None, UUID1)

    def raise_value(*a, **k):
        raise ValueError("value")

    monkeypatch.setattr(library, "detail", raise_value)
    with pytest.raises(delivery.ExportError, match="value"):
        delivery._library_detail(None, UUID1)
    monkeypatch.setattr(library, "detail", lambda *a, **k: "bad")
    with pytest.raises(delivery.ExportError) as caught:
        delivery._library_detail(None, UUID1)
    assert caught.value.code == "LIBRARY_BAD_DTO"
    monkeypatch.setattr(library, "detail", lambda *a, **k: {"dto": 1})
    assert delivery._library_detail(None, UUID1) == {"dto": 1}

    assert delivery._warning_ids_of({}) == []
    assert delivery._warning_ids_of({"warnings": None}) == []
    with pytest.raises(delivery.ExportError) as caught:
        delivery._warning_ids_of({"warnings": "x"})
    assert caught.value.code == "BAD_WARNINGS"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._warning_ids_of({"warnings": ["x", 1]})
    assert caught.value.code == "BAD_WARNINGS"
    assert delivery._warning_ids_of({"warnings": ["b", "a"]}) == ["a", "b"]


def test_review_and_qc_helpers():
    row = {"acknowledged_warning_ids_json": "{", "decision_no": 1,
           "decision": "accepted", "created_at": "now"}
    with pytest.raises(delivery.ExportError) as caught:
        delivery._latest_review(_P(db=_DB(row=row)), UUID1, UUID2)
    assert caught.value.code == "BAD_REVIEW_JSON"
    row2 = {**row, "acknowledged_warning_ids_json": "{}"}
    with pytest.raises(delivery.ExportError) as caught:
        delivery._latest_review(_P(db=_DB(row=row2)), UUID1, UUID2)
    assert caught.value.code == "BAD_REVIEW_JSON"
    row3 = {**row, "acknowledged_warning_ids_json": "[]"}
    assert delivery._latest_review(_P(db=_DB(row=row3)), UUID1, UUID2)[
        "ack"] == []
    qc_rows = [
        {"code": "A", "severity": "review", "checked_at": "2"},
        {"code": "A", "severity": "hard", "checked_at": "1"},
        {"code": "B", "severity": "info", "checked_at": "3"},
    ]
    out = delivery._current_qc_warnings(_P(db=_DB(rows=qc_rows)), UUID1)
    assert {row["code"]: row["severity"] for row in out} == {
        "A": "review", "B": "info"}


def test_policy_and_zip_validation():
    base = {"container": "wav", "codec": "pcm_s24le", "bits": 24,
            "sample_rate": 48000, "channels": 1}
    with pytest.raises(delivery.ExportError) as caught:
        delivery._policy_from_sidecar({})
    assert caught.value.code == "SIDECAR_OUTPUT"
    for change, code in (({"container": "mp3"}, "SIDECAR_FORMAT"),
                         ({"codec": 1}, "SIDECAR_FORMAT"),
                         ({"bits": True}, "SIDECAR_FORMAT"),
                         ({"bits": 16}, "SIDECAR_FORMAT"),
                         ({"container": "flac"}, "SIDECAR_FORMAT"),
                         ({"sample_rate": 0}, "SIDECAR_FORMAT"),
                         ({"sample_rate": True}, "SIDECAR_FORMAT"),
                         ({"channels": 33}, "SIDECAR_CHANNELS"),
                         ({"channels": True}, "SIDECAR_CHANNELS")):
        with pytest.raises(delivery.ExportError) as caught:
            delivery._policy_from_sidecar({"output": {**base, **change}})
        assert caught.value.code == code
    policy, output = delivery._policy_from_sidecar({"output": base})
    assert policy["channels"] == "mono" and policy["bits"] == 24
    assert output == base
    flac = {**base, "container": "flac", "codec": "flac", "bits": 16,
            "channels": 2}
    policy2, _ = delivery._policy_from_sidecar({"output": flac})
    assert policy2["channels"] == "native" and policy2["codec"] == "flac"

    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_zip_name(1)
    assert caught.value.code == "BAD_ZIP_NAME"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_zip_name(".")
    assert caught.value.code == "BAD_ZIP_NAME"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_zip_name("a/b.zip")
    assert caught.value.code == "BAD_ZIP_NAME"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_zip_name(".zip")
    assert caught.value.code == "BAD_ZIP_NAME"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_zip_name(".a.zip")
    assert caught.value.code == "BAD_ZIP_NAME"
    assert delivery._validate_zip_name(None) is None
    assert delivery._validate_zip_name("Export.zip") == "Export.zip"


def test_preview_args_validation():
    target = "D:/tmp/out"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args([], target, "folder", "full")
    assert caught.value.code == "BAD_SELECTION"
    too_many = [UUID1] * (delivery._PREVIEW_LIMIT + 1)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args(too_many, target, "folder", "full")
    assert caught.value.code == "SELECTION_LIMIT"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args(["bad"], target, "folder", "full")
    assert caught.value.code == "BAD_CANDIDATE_ID"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args([UUID1, UUID1], target, "folder",
                                        "full")
    assert caught.value.code == "DUPLICATE_CANDIDATE"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args([UUID1], target, "bad", "full")
    assert caught.value.code == "BAD_KIND"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args([UUID1], target, "folder", "bad")
    assert caught.value.code == "BAD_MODE"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args([UUID1], 1, "folder", "full")
    assert caught.value.code == "BAD_TARGET"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._validate_preview_args([UUID1], target, "folder", "full",
                                        "a.zip")
    assert caught.value.code == "BAD_ZIP_NAME"
    result = delivery._validate_preview_args([UUID1], target, "zip", "full",
                                             "Export.zip")
    assert result["target"] == Path(target) and result["zip_name"] == "Export.zip"


def test_blocked_for_and_file_relative(tmp_path):
    rev = {"revision_id": "r", "lifecycle": "active"}
    assert delivery._blocked_for({}, required_artifact=None, review=None,
                                 warnings={}, revision_row=None) == [
        {"code": "no_current_revision"}]
    artifact = {"state": "published", "audio_hash": "a" * 64,
                "sidecar_hash": "b" * 64}
    blocked = delivery._blocked_for(
        {"decision": "pending"}, required_artifact=artifact, review=None,
        warnings={"w": "hard"}, revision_row=rev)
    codes = [b["code"] for b in blocked]
    assert "not_accepted" in codes and "no_review" in codes and "hard_qc" in codes
    blocked2 = delivery._blocked_for(
        {"decision": "accepted"},
        required_artifact={"state": "pending", "audio_hash": "bad",
                           "sidecar_hash": "b" * 64},
        review={"decision": "accepted", "ack": []},
        warnings={"w": "review"},
        revision_row={"revision_id": "r", "lifecycle": "retired"})
    codes2 = [b["code"] for b in blocked2]
    assert "artifact_pending" in codes2 and "artifact_hash" in codes2
    assert "retired" in codes2 and "unacknowledged_warnings" in codes2
    blocked3 = delivery._blocked_for(
        {"decision": "accepted"}, required_artifact=None,
        review={"decision": "rejected", "ack": []},
        warnings={}, revision_row={"revision_id": "r", "lifecycle": None})
    assert "review_rejected" in [b["code"] for b in blocked3]

    p = _P(root=tmp_path)
    with pytest.raises(delivery.ExportError) as caught:
        delivery._file_relative(p, None)
    assert caught.value.code == "BAD_RELATIVE_PATH"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._file_relative(p, "/abs")
    assert caught.value.code == "ABSOLUTE_RELATIVE_PATH"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._file_relative(p, "a/../b")
    assert caught.value.code == "PATH_TRAVERSAL"
    assert delivery._file_relative(p, "a/b.wav") == tmp_path / "a" / "b.wav"
