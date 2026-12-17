"""Randpfadtests fuer Export-Managed-Helfer, Pfad-/Root-Validierung und Pair-State."""

from __future__ import annotations

import hashlib
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import export_managed as em


class _Cursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _DB:
    def __init__(self, row):
        self._row = row

    def execute(self, sql, params=None):
        return _Cursor(self._row)


def _fake_os(name, st):
    def lstat(_path):
        if isinstance(st, BaseException):
            raise st
        return st

    return SimpleNamespace(name=name, lstat=lstat)


def test_real_local_abs_errors(monkeypatch, tmp_path):
    for raw, code in ((None, "BAD_TARGET"), ("", "BAD_TARGET"),
                      ("relative/path", "BAD_TARGET")):
        with pytest.raises(em.ExportError) as caught:
            em._real_local_abs(raw, "BAD_TARGET")
        assert caught.value.code == code
    with pytest.raises(em.ExportError) as caught:
        em._real_local_abs("//server/share", "BAD_TARGET")
    assert caught.value.code == "UNC_NOT_SUPPORTED"
    with pytest.raises(em.ExportError) as caught:
        em._real_local_abs("C:\\x:y", "BAD_TARGET")
    assert caught.value.code == "ADS_NOT_SUPPORTED"
    monkeypatch.setattr(em, "_is_reparse_chain", lambda _p: True)
    with pytest.raises(em.ExportError) as caught:
        em._real_local_abs(tmp_path, "BAD_TARGET")
    assert caught.value.code == "REPARSE_NOT_SUPPORTED"


def test_reparse_and_file_helpers(monkeypatch, tmp_path):
    monkeypatch.setattr(em, "os", _fake_os("posix", OSError("missing")))
    assert em._is_reparse_chain(Path("Z:/no/such")) is False
    monkeypatch.setattr(em, "os", _fake_os("posix", SimpleNamespace(
        st_mode=stat.S_IFLNK, st_file_attributes=0)))
    assert em._is_reparse_chain(tmp_path) is True
    monkeypatch.setattr(em, "os", _fake_os("nt", SimpleNamespace(
        st_mode=stat.S_IFREG, st_file_attributes=0x400)))
    assert em._is_reparse_chain(tmp_path) is True
    real_lstat = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda _self: SimpleNamespace(
        st_mode=stat.S_IFLNK, st_file_attributes=0))
    monkeypatch.setattr(em, "os", _fake_os("posix", FileNotFoundError()))
    assert em._is_reparse(tmp_path) is True
    monkeypatch.setattr(Path, "lstat", lambda _self: SimpleNamespace(
        st_mode=stat.S_IFREG, st_file_attributes=0x400))
    monkeypatch.setattr(em, "os", _fake_os("nt", FileNotFoundError()))
    assert em._is_reparse(tmp_path) is True
    monkeypatch.setattr(Path, "lstat", real_lstat)
    assert em._is_reparse(tmp_path / "missing") is False
    monkeypatch.setattr(Path, "lstat", lambda _self: SimpleNamespace(
        st_mode=stat.S_IFREG, st_file_attributes=0x400))
    with pytest.raises(em.ExportError) as caught:
        em._ensure_regular(tmp_path / "x")
    assert caught.value.code == "REPARSE_NOT_SUPPORTED"
    monkeypatch.setattr(Path, "lstat", real_lstat)
    monkeypatch.undo()

    with pytest.raises(em.ExportError) as caught:
        em._ensure_regular(tmp_path)
    assert caught.value.code == "NOT_REGULAR"
    with pytest.raises(em.ExportError) as caught:
        em._ensure_existing_dir(tmp_path / "missing", "DIR_MISSING")
    assert caught.value.code == "DIR_MISSING"
    file = tmp_path / "file"
    file.write_bytes(b"x")
    with pytest.raises(em.ExportError) as caught:
        em._ensure_existing_dir(file, "DIR_MISSING")
    assert caught.value.code == "DIR_MISSING"
    monkeypatch.setattr(em, "_is_reparse", lambda _p: True)
    with pytest.raises(em.ExportError) as caught:
        em._ensure_existing_dir(tmp_path, "DIR_MISSING")
    assert caught.value.code == "REPARSE_NOT_SUPPORTED"


def test_mkdir_private_and_same_volume(monkeypatch, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(em.ExportError) as caught:
        em._mkdir_private(tmp_path / "outside", work)
    assert caught.value.code == "WORK_ROOT_INVALID"
    monkeypatch.setattr(em, "_is_reparse", lambda p: p.name == "child")
    with pytest.raises(em.ExportError) as caught:
        em._mkdir_private(work / "child", work)
    assert caught.value.code == "WORK_ROOT_INVALID"
    monkeypatch.setattr(em, "_is_reparse", lambda _p: False)
    blocker = work / "blocker"
    blocker.write_bytes(b"x")
    with pytest.raises(em.ExportError) as caught:
        em._mkdir_private(work / "blocker" / "child", work)
    assert caught.value.code == "WORK_ROOT_INVALID"
    assert em._same_volume(tmp_path / "missing", tmp_path) is False
    assert em._same_volume(tmp_path, tmp_path) is True


def test_validate_args_success_and_target_token(monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    p = SimpleNamespace(root=project)
    monkeypatch.setattr(em, "_same_volume", lambda _a, _b: True)
    result = em._validate_args(p, {"target": str(target),
                                   "work_root": str(work),
                                   "candidate_ids": ["c1"]},
                               need_work_root=True)
    assert result["preview_args"]["work_root"] == str(work)
    result2 = em._validate_args(p, {"target": str(target),
                                    "candidate_ids": []},
                                need_work_root=False)
    assert result2["work_root"] is None
    assert em._target_token(target) != em._target_token(target, work)


def test_cleanup_missing_stage(tmp_path):
    em._cleanup({"staged": tmp_path / "missing"})


def test_validate_args_errors(monkeypatch, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    p = SimpleNamespace(root=project)
    inside = project / "inside"
    inside.mkdir()
    with pytest.raises(em.ExportError) as caught:
        em._validate_args(p, {"target": str(inside)}, need_work_root=False)
    assert caught.value.code == "PATH_INSIDE_PROJECT"
    with pytest.raises(em.ExportError) as caught:
        em._validate_args(p, {"target": str(target)}, need_work_root=True)
    assert caught.value.code == "BAD_WORK_ROOT"
    with pytest.raises(em.ExportError) as caught:
        em._validate_args(p, {"target": str(target),
                              "work_root": str(target)},
                          need_work_root=False)
    assert caught.value.code == "TARGET_EQUALS_WORK"
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(em, "_same_volume", lambda _a, _b: False)
    with pytest.raises(em.ExportError) as caught:
        em._validate_args(p, {"target": str(target),
                              "work_root": str(work)}, need_work_root=False)
    assert caught.value.code == "VOLUME_MISMATCH"
    monkeypatch.setattr(em, "_same_volume", lambda _a, _b: True)
    project_work = project / "work"
    project_work.mkdir()
    with pytest.raises(em.ExportError) as caught:
        em._validate_args(p, {"target": str(target),
                              "work_root": str(project_work)},
                          need_work_root=False)
    assert caught.value.code == "PATH_INSIDE_PROJECT"
    nested = target / "nested"
    nested.mkdir()
    with pytest.raises(em.ExportError) as caught:
        em._validate_args(p, {"target": str(target),
                              "work_root": str(nested)},
                          need_work_root=False)
    assert caught.value.code == "NESTED_ROOTS"
    with pytest.raises(em.ExportError) as caught:
        em._validate_args(p, {"target": str(target), "mode": "bad"},
                          need_work_root=False)
    assert caught.value.code == "BAD_MODE"
    assert em._within(target, target) is True
    assert em._within(target, nested) is True


def test_existing_unfinished_intent_error(monkeypatch, tmp_path):
    p = SimpleNamespace(db=_DB({"id": "r1"}))
    monkeypatch.setattr(em.ledger, "load_intent",
                        lambda *a, **k: (_ for _ in ()).throw(
                            em.ledger.LedgerError("X")))
    assert em._existing_unfinished_intent(p, "target") is None


def test_actual_pair_state(monkeypatch, tmp_path):
    baseline = {"c": {"logical_path": "a.wav",
                      "audio_sha256": "0" * 64,
                      "sidecar_sha256": "1" * 64}}
    target = tmp_path / "target"
    target.mkdir()
    assert em._actual_pair_state(target, baseline) == {"c": "missing"}
    (target / "a.wav").write_bytes(b"audio")
    assert em._actual_pair_state(target, baseline) == {"c": "conflict"}
    sidecar = target / "a.wav.provenance.json"
    sidecar.write_bytes(b"sidecar")
    assert em._actual_pair_state(target, baseline) == {"c": "conflict"}
    audio_bytes = b"audio"
    sidecar_bytes = b"sidecar"
    baseline["c"]["audio_sha256"] = hashlib.sha256(audio_bytes).hexdigest()
    baseline["c"]["sidecar_sha256"] = hashlib.sha256(sidecar_bytes).hexdigest()
    assert em._actual_pair_state(target, baseline) == {"c": "valid"}
    baseline["c"]["sidecar_sha256"] = "2" * 64
    assert em._actual_pair_state(target, baseline) == {"c": "conflict"}
    baseline["c"]["sidecar_sha256"] = hashlib.sha256(sidecar_bytes).hexdigest()
    (target / "a.wav").write_bytes(b"changed")
    assert em._actual_pair_state(target, baseline) == {"c": "conflict"}
    (target / "a.wav").unlink()
    (target / "a.wav").mkdir()
    assert em._actual_pair_state(target, baseline) == {"c": "conflict"}
