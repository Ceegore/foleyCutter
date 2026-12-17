"""Enumeration, Listing-ID, Paging, Projektpfade und Copy-/Stage-Fehler."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import ingest


class _Entry:
    def __init__(self, name, st=None, error=False):
        self.name = name
        self.path = str(Path(name))
        self._st = st
        self._error = error

    def stat(self, follow_symlinks=False):
        if self._error:
            raise OSError("stat")
        return self._st


class _Scan:
    def __init__(self, entries):
        self.entries = entries

    def __enter__(self):
        return self.entries

    def __exit__(self, *a):
        return False


def _stat(mode=stat.S_IFREG, attrs=0, size=1):
    return SimpleNamespace(st_mode=mode, st_file_attributes=attrs,
                           st_size=size, st_dev=1, st_ino=2,
                           st_mtime_ns=3)


def test_enumeration_walk_and_paths(monkeypatch, tmp_path):
    errors = []
    ingest._enumerate_walk(tmp_path, "", ingest.MAX_DEPTH + 1, [], errors,
                           recurse=True)
    assert errors[-1]["code"] == "RECURSE_DEPTH"
    monkeypatch.setattr(ingest.os, "scandir",
                        lambda *a: (_ for _ in ()).throw(OSError("x")))
    errors = []
    ingest._enumerate_walk(tmp_path, "", 0, [], errors, recurse=True)
    assert errors[-1]["code"] == "SOURCE_MISSING"

    entries = [
        _Entry(".", _stat(stat.S_IFREG, size=1)),
        _Entry("skip", _stat(stat.S_IFREG, attrs=0x400)),
        _Entry("badstat", None, error=True),
        _Entry("fifo", _stat(stat.S_IFIFO)),
        _Entry("a.bin", _stat(stat.S_IFREG)),
        _Entry("a.wav", _stat(stat.S_IFREG)),
    ]
    dir_entry = _Entry("sub", _stat(stat.S_IFDIR))
    monkeypatch.setattr(ingest.os, "scandir",
                        lambda *a: _Scan([dir_entry]))
    collected = []
    errors = []
    ingest._enumerate_walk(tmp_path, "", 0, collected, errors, recurse=False)
    assert collected == []

    monkeypatch.setattr(ingest.os, "scandir", lambda *a: _Scan(entries))
    collected = []
    errors = []
    ingest._enumerate_walk(tmp_path, "", 0, collected, errors, recurse=True)
    assert any(e["code"] == "SOURCE_MISSING" for e in errors)
    assert any(e["code"] == "UNSUPPORTED_SOURCE_FORMAT" for e in errors)
    assert collected and collected[0][1] == "a.wav"

    # Directory scandir/stat errors and non-regular candidates.
    monkeypatch.setattr(ingest.os, "scandir",
                        lambda *a: (_ for _ in ()).throw(OSError("x")))
    errors = []
    assert ingest._enumerate_paths([str(tmp_path)], recurse=True,
                                   errors=errors) == []
    assert errors[0]["code"] == "SOURCE_MISSING"

    bad_entries = [
        _Entry("badstat", None, error=True),
        _Entry("skip", _stat(stat.S_IFREG, attrs=0x400)),
        _Entry("fifo", _stat(stat.S_IFIFO)),
        _Entry("sub", _stat(stat.S_IFDIR)),
        _Entry("a.bin", _stat(stat.S_IFREG)),
        _Entry("a.wav", _stat(stat.S_IFREG)),
    ]
    monkeypatch.setattr(ingest.os, "scandir", lambda *a: _Scan(bad_entries))
    errors = []
    found = ingest._enumerate_paths([str(tmp_path)], recurse=False,
                                    errors=errors)
    assert found == [] or all(not p.is_dir() for p in found)
    assert any(e["code"] == "SOURCE_MISSING" for e in errors)
    assert any(e["code"] == "UNSUPPORTED_SOURCE_FORMAT" for e in errors)
    assert found and found[0].name == "a.wav"

    monkeypatch.setattr(ingest, "_check_no_reparse_components",
                        lambda *a: _stat(stat.S_IFIFO))
    errors = []
    assert ingest._enumerate_paths([str(tmp_path / "x")], recurse=True,
                                   errors=errors) == []
    assert errors[0]["code"] == "UNSAFE_SOURCE"
    monkeypatch.undo()

    file = tmp_path / "dup.wav"
    file.write_bytes(b"x")
    assert len(ingest._enumerate_paths([str(file), str(file)], recurse=False,
                                       errors=[])) == 1


def test_listing_identity_paging_and_basename(monkeypatch, tmp_path):
    assert len(ingest._listing_identity([tmp_path / "missing"])) == 64

    assert ingest._parse_paging({}) == (False, None, None, None)
    for q, code in (
        ({"file_offset": True, "file_limit": 1}, "BAD_PAGING"),
        ({"file_offset": 0, "file_limit": "x"}, "BAD_PAGING"),
        ({"file_offset": -1, "file_limit": 1}, "BAD_PAGING"),
        ({"file_offset": 0, "file_limit": 0}, "BAD_PAGING"),
        ({"file_offset": 0, "file_limit": 1, "listing_id": "x"},
         "BAD_LISTING_ID"),
        ({"file_offset": 1, "file_limit": 1}, "LISTING_ID_REQUIRED"),
    ):
        with pytest.raises(ValueError, match=code):
            ingest._parse_paging(q)
    assert ingest._parse_paging({"file_offset": 0, "file_limit": 1}) == (
        True, 0, 1, None)
    digest = "a" * 64
    assert ingest._parse_paging({"file_offset": 1, "file_limit": 1,
                                 "listing_id": digest}) == (True, 1, 1, digest)

    class BytesPath:
        def __fspath__(self):
            return b"x"

    assert ingest._basename_for_error(1) == ""
    assert ingest._basename_for_error(BytesPath()) == ""
    assert ingest._basename_for_error(str(tmp_path / "a.wav")) == "a.wav"


def test_project_path_helpers(tmp_path):
    root = tmp_path / "project"
    assert ingest._ensure_under(root, root) is None
    with pytest.raises(ValueError, match="PATH_OUTSIDE_PROJECT"):
        ingest._ensure_under(root, tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="PROJECT_LAYOUT"):
        ingest._project_sources_dir(SimpleNamespace(root=root))
    with pytest.raises(ValueError, match="PROJECT_LAYOUT"):
        ingest._project_artifacts_dir(SimpleNamespace(root=root))
    (root / "sources").mkdir(parents=True)
    (root / "artifacts").mkdir()
    assert ingest._project_sources_dir(SimpleNamespace(root=root)) == (
        root / "sources")
    assert ingest._project_artifacts_dir(SimpleNamespace(root=root)) == (
        root / "artifacts")
    p = SimpleNamespace(root=root)
    with pytest.raises(ValueError, match="PATH_OUTSIDE_PROJECT"):
        ingest._relpath(p, tmp_path / "outside")
    with pytest.raises(ValueError, match="BAD_RELPATH"):
        ingest._abs_from_rel(p, "../x")
    with pytest.raises(ValueError, match="BAD_RELPATH"):
        ingest._abs_from_rel(p, "/x")
    assert ingest._abs_from_rel(p, "sources/a.wav") == root / "sources/a.wav"


def test_copy_stream_and_stage_errors(monkeypatch, tmp_path):
    source = tmp_path / "a.wav"
    source.write_bytes(b"abc")
    target = tmp_path / "target.wav"
    target.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        ingest._copy_stream(source, target, expected_size=3, max_bytes=3)
    target.unlink()
    with pytest.raises(ValueError, match="UNSAFE_SOURCE"):
        ingest._copy_stream(tmp_path, target, expected_size=3, max_bytes=3)
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        ingest._copy_stream(source, target, expected_size=2, max_bytes=3)
    with pytest.raises(ValueError, match="SOURCE_SIZE_LIMIT"):
        ingest._copy_stream(source, target, expected_size=3, max_bytes=2)

    values = iter([(1, 2), (3, 4), (5, 6)])
    monkeypatch.setattr(ingest, "_identity_key", lambda st: next(values))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        ingest._copy_stream(source, target, expected_size=3, max_bytes=3)
    monkeypatch.undo()
    if target.exists():
        target.unlink()

    monkeypatch.setattr(ingest, "_sha256_file", lambda *a: "bad")
    with pytest.raises(ValueError, match="COPY_VERIFY_FAILED"):
        ingest._copy_stream(source, target, expected_size=3, max_bytes=3)
    monkeypatch.undo()

    final = tmp_path / "final.wav"
    final.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        ingest._stage_and_publish(source, final, expected_size=3, max_bytes=3)
    final.unlink()

    def race_copy(source, stage, *, expected_size, max_bytes):
        final.write_bytes(b"x")
        return "sha"

    monkeypatch.setattr(ingest, "_copy_stream", race_copy)
    with pytest.raises(FileExistsError):
        ingest._stage_and_publish(source, final, expected_size=3, max_bytes=3)
    final.unlink()
    monkeypatch.undo()

    def leave_stage(source, stage, *, expected_size, max_bytes):
        stage.write_bytes(b"x")
        raise ValueError("X")

    monkeypatch.setattr(ingest, "_copy_stream", leave_stage)
    monkeypatch.setattr(Path, "unlink",
                        lambda self: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(ValueError, match="X"):
        ingest._stage_and_publish(source, final, expected_size=3, max_bytes=3)


def test_copy_stream_identity_and_total_paths(monkeypatch, tmp_path):
    source = tmp_path / "a.wav"
    source.write_bytes(b"abc")
    values = iter([(1, 2), (1, 2), (3, 4)])
    monkeypatch.setattr(ingest, "_identity_key", lambda st: next(values))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        ingest._copy_stream(source, tmp_path / "target1.wav",
                            expected_size=3, max_bytes=10)
    monkeypatch.undo()

    fake = _stat(stat.S_IFREG, size=3)
    multi = tmp_path / "multi.wav"
    multi.write_bytes(b"abcde")
    short = tmp_path / "short.wav"
    short.write_bytes(b"ab")
    sources = (source, multi, short)
    monkeypatch.setattr(Path, "lstat",
                        lambda self: fake if self in sources else
                        Path.stat(self))
    monkeypatch.setattr(ingest, "_identity_key", lambda st: (1, 2))
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        ingest._copy_stream(multi, tmp_path / "target2.wav",
                            expected_size=3, max_bytes=10)
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        ingest._copy_stream(short, tmp_path / "target3.wav",
                            expected_size=3, max_bytes=10)
