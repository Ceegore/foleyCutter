"""Ingest-Validatoren: Namen, Pfade, Reparse und Raw-Paths."""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import ingest


def test_windows_reserved_and_basename():
    assert ingest._is_windows_reserved("") is True
    assert ingest._is_windows_reserved(".") is True
    assert ingest._is_windows_reserved("..") is True
    assert ingest._is_windows_reserved("CON") is True
    assert ingest._is_windows_reserved("con.txt") is True
    assert ingest._is_windows_reserved("normal.wav") is False

    for bad in (None, "", "x" * (ingest.NAME_MAX + 1), ".", "..",
                "a/b", "a\\b", "a:b", "a<b", "a>b", "a\"b", "a|b",
                "a?b", "a*b", "a.", "a ", "a\x01b", "CON", "nul.txt"):
        with pytest.raises(ValueError, match="BAD_BASENAME"):
            ingest._check_basename(bad)
    assert ingest._check_basename("safe.wav") is None


def test_reparse_stat():
    assert ingest._is_reparse_stat(SimpleNamespace(
        st_mode=stat.S_IFLNK, st_file_attributes=0)) is True
    assert ingest._is_reparse_stat(SimpleNamespace(
        st_mode=stat.S_IFREG, st_file_attributes=0x400)) is True
    assert ingest._is_reparse_stat(SimpleNamespace(
        st_mode=stat.S_IFREG, st_file_attributes=0)) is False


def test_lexical_absolute(tmp_path):
    with pytest.raises(ValueError, match="BAD_PATH"):
        ingest._lexical_absolute(1)
    for raw in ("", "C:\\a\x00b", "C:\\" + "a" * 4095, "relative",
                "//server/share", "C:\\a:b", "C:\\a\\..\\b"):
        with pytest.raises(ValueError) as caught:
            ingest._lexical_absolute(raw)
        assert caught.value.code if hasattr(caught.value, "code") else (
            str(caught.value) in ("BAD_PATH", "UNC_NOT_SUPPORTED",
                                  "ADS_NOT_SUPPORTED", "PATH_TRAVERSAL"))
    assert ingest._lexical_absolute(tmp_path) == str(tmp_path)


def test_reparse_components(tmp_path, monkeypatch):
    with pytest.raises(ValueError) as caught:
        ingest._check_no_reparse_components("relative")
    assert str(caught.value) == "BAD_PATH"
    with pytest.raises(ValueError) as caught:
        ingest._check_no_reparse_components(str(tmp_path / "missing"))
    assert str(caught.value) == "SOURCE_MISSING"

    monkeypatch.setattr(Path, "stat", lambda _self: SimpleNamespace(
        st_mode=stat.S_IFDIR, st_file_attributes=0x400))
    with pytest.raises(ValueError) as caught:
        ingest._check_no_reparse_components(str(tmp_path))
    assert str(caught.value) == "REPARSE_NOT_SUPPORTED"
    monkeypatch.undo()

    monkeypatch.setattr(Path, "lstat", lambda _self: SimpleNamespace(
        st_mode=stat.S_IFREG, st_file_attributes=0x400))
    with pytest.raises(ValueError) as caught:
        ingest._check_no_reparse_components(str(tmp_path / "x"))
    assert str(caught.value) == "REPARSE_NOT_SUPPORTED"
    monkeypatch.undo()

    real_relative = Path.relative_to

    def fail_relative(self, other):
        raise ValueError("relative")

    monkeypatch.setattr(Path, "relative_to", fail_relative)
    with pytest.raises(ValueError) as caught:
        ingest._check_no_reparse_components(str(tmp_path))
    assert str(caught.value) == "BAD_PATH"
    monkeypatch.setattr(Path, "relative_to", real_relative)
    assert ingest._check_no_reparse_components(str(tmp_path)).st_mode


def test_safe_directory_and_source_paths(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="SOURCE_MISSING"):
        ingest._safe_directory_path(str(tmp_path / "file"))
    file = tmp_path / "file.txt"
    file.write_bytes(b"x")
    with pytest.raises(ValueError) as caught:
        ingest._safe_directory_path(str(file))
    assert str(caught.value) == "SOURCE_MISSING"
    assert ingest._safe_directory_path(str(tmp_path)) == Path(str(tmp_path))

    for bad in (None, "", "C:\\a\x00b", "C:\\" + "a" * 4095,
                "//server/share", "relative", "C:\\a:b"):
        with pytest.raises(ValueError):
            ingest._safe_source_path(bad)
    with pytest.raises(ValueError) as caught:
        ingest._safe_source_path(str(tmp_path))
    assert str(caught.value) == "SOURCE_IS_DIR"
    assert ingest._safe_source_path(str(file)) == Path(str(file)).absolute()
    with pytest.raises(ValueError) as caught:
        ingest._safe_source_path(str(tmp_path / "missing"))
    assert str(caught.value) == "SOURCE_MISSING"

    fake = SimpleNamespace(st_mode=stat.S_IFIFO, st_file_attributes=0)
    monkeypatch.setattr(ingest, "_check_no_reparse_components",
                        lambda *a: fake)
    with pytest.raises(ValueError) as caught:
        ingest._safe_source_path(str(file))
    assert str(caught.value) == "UNSAFE_SOURCE"


def test_validate_raw_paths(tmp_path):
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._validate_raw_paths([], require_abs=False)
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._validate_raw_paths("x", require_abs=False)
    too_many = [str(tmp_path)] * (ingest.MAX_FILES_PER_COMMIT * 4 + 1)
    with pytest.raises(ValueError, match="TOO_MANY_PATHS"):
        ingest._validate_raw_paths(too_many, require_abs=False)
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._validate_raw_paths([1], require_abs=False)
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._validate_raw_paths([""], require_abs=False)
    with pytest.raises(ValueError, match="BAD_PATHS"):
        ingest._validate_raw_paths(["relative"], require_abs=True)
    assert ingest._validate_raw_paths([str(tmp_path)], require_abs=True) is None
    assert len(ingest._list_empty_page_identity()) == 64
