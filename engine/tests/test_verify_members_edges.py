"""Defensive ZIP-Stream-Überlaufprüfung in verify_members."""

from __future__ import annotations

import hashlib
import zipfile

import pytest

from foley_engine.lib import verify_members


def test_zip_stream_exceeding_declared_size(tmp_path, monkeypatch):
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("entry", b"abc")
    expected = {"entry": {"size_bytes": 3,
                          "sha256": hashlib.sha256(b"abc").hexdigest()}}

    class Stream:
        def __init__(self):
            self.first = True

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, _size):
            if self.first:
                self.first = False
                return b"abcd"
            return b""

    real_open = zipfile.ZipFile.open

    def fake_open(self, name, mode="r", *args, **kwargs):
        if getattr(name, "filename", None) == "entry":
            return Stream()
        return real_open(self, name, mode, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", fake_open)
    with pytest.raises(ValueError, match="SIZE_MISMATCH"):
        verify_members.verify_zip(path, expected)
