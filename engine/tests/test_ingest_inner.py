"""Import-Paging/Fehler, Source-Dedup und Decode-Fehlerpfade."""

from __future__ import annotations

import hashlib
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import ingest


class _Cursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class _DB:
    def __init__(self, rows):
        self.rows = list(rows)

    def execute(self, sql, params=None):
        if sql.lstrip().upper().startswith("SELECT"):
            return _Cursor(self.rows.pop(0) if self.rows else None)
        return _Cursor(None)


def _uid_seq(monkeypatch):
    known = {1: "src1", 2: "art1", 3: "trk1", 4: "al1", 5: "as1"}
    counter = {"n": 0}

    def uid():
        counter["n"] += 1
        return known.get(counter["n"], f"id{counter['n']}")

    monkeypatch.setattr(ingest, "_uid", uid)


def _setup(tmp_path, rows):
    root = tmp_path / "project"
    (root / "sources").mkdir(parents=True, exist_ok=True)
    (root / "artifacts").mkdir(exist_ok=True)
    p = SimpleNamespace(id="p1", root=root, db=_DB(rows))
    return p, root


def test_import_commit_inner_paging_and_errors(monkeypatch, tmp_path):
    p, root = _setup(tmp_path, [])
    monkeypatch.setattr(ingest, "_enumerate_paths", lambda *a, **k: [])
    base = {"paths": [], "recurse": False, "copy_mode": "reference",
            "stream_index": None}
    assert ingest._import_commit_inner(p, {}, base)["errors"] == []
    offset0 = {**base, "file_offset": 0, "file_limit": 1}
    assert ingest._import_commit_inner(
        p, {}, offset0)["file_total"] == 0
    digest = ingest._list_empty_page_identity()
    offset1 = {**base, "file_offset": 1, "file_limit": 1,
               "listing_id": digest}
    assert ingest._import_commit_inner(
        p, {}, offset1)["listing_id"] == digest
    with pytest.raises(ValueError, match="IMPORT_LIST_CHANGED"):
        ingest._import_commit_inner(
            p, {}, {**offset1, "listing_id": "0" * 64})

    file = root / "sources" / "a.wav"
    file.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_enumerate_paths",
                        lambda *a, **k: [Path("x")] * (
                            ingest.MAX_FILES_PER_COMMIT + 1))
    with pytest.raises(ValueError, match="TOO_MANY_FILES"):
        ingest._import_commit_inner(p, {}, base)

    for exc, expected in ((ingest._store.StoreError("X"), None),
                          (OSError("io"), "SOURCE_IO"),
                          (ValueError("lowercase"), "MEDIA_ERROR")):
        p2, _ = _setup(tmp_path / ("db-" + type(exc).__name__), [(-1,), (-1,)])
        monkeypatch.setattr(ingest, "_enumerate_paths",
                            lambda *a, **k: [file])
        monkeypatch.setattr(ingest, "_import_one_inner",
                            lambda *a, **k: (_ for _ in ()).throw(exc))
        if expected is None:
            with pytest.raises(ingest._store.StoreError):
                ingest._import_commit_inner(
                    p2, {"ffmpeg": "f", "ffprobe": "p"}, base)
        else:
            result = ingest._import_commit_inner(
                p2, {"ffmpeg": "f", "ffprobe": "p"}, base)
            assert result["errors"][0]["code"] == expected


def test_import_one_size_and_ambiguous(monkeypatch, tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    source = tmp_path / "a.wav"
    source.write_bytes(b"")
    tools = {"ffmpeg": "f", "ffprobe": "p"}
    with pytest.raises(ValueError, match="SOURCE_EMPTY"):
        ingest._import_one_inner(
            None, tools, source, copy_mode="reference", stream_index=None,
            source_order=0, alias_order=0, projects_sources=root,
            artifacts_dir=root)
    source.write_bytes(b"x")
    real_stat = Path.stat

    def fake_stat(self, follow_symlinks=True):
        if self == source:
            return SimpleNamespace(st_mode=stat.S_IFREG,
                                   st_file_attributes=0,
                                   st_size=ingest.SIZE_LIMIT_BYTES + 1)
        return real_stat(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", fake_stat)
    with pytest.raises(ValueError, match="SOURCE_SIZE_LIMIT"):
        ingest._import_one_inner(
            None, tools, source, copy_mode="reference", stream_index=None,
            source_order=0, alias_order=0, projects_sources=root,
            artifacts_dir=root)
    monkeypatch.undo()
    source.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_probe_audio_streams",
                        lambda *a: {"chosen": None})
    with pytest.raises(ValueError, match="AMBIGUOUS_AUDIO_STREAM"):
        ingest._import_one_inner(
            None, tools, source, copy_mode="reference", stream_index=None,
            source_order=0, alias_order=0, projects_sources=root,
            artifacts_dir=root)


def test_import_one_source_copy_and_dedup(monkeypatch, tmp_path):
    p, root = _setup(tmp_path, [None])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_probe_audio_streams",
                        lambda *a: {"chosen": {"index": 0}})
    _uid_seq(monkeypatch)
    (root / "sources" / "src1").mkdir()
    with pytest.raises(ValueError, match="SOURCE_ID_COLLISION"):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="copy",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")
    (root / "sources" / "src1").rmdir()
    _uid_seq(monkeypatch)
    p, root = _setup(tmp_path / "fail", [None])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_stage_and_publish",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(OSError):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="copy",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")
    _uid_seq(monkeypatch)
    p, root = _setup(tmp_path / "changed", [None])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_stage_and_publish", lambda *a, **k: "bad")
    with pytest.raises(ValueError, match="SOURCE_CHANGED"):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="copy",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")

    source_row = {"id": "s1", "original_basename": "in.wav",
                  "local_ref": "sources/../x", "size_bytes": 1}
    p, root = _setup(tmp_path / "existing", [source_row,
                                             {"id": "al1"}, None])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    monkeypatch.setattr(ingest, "_verified_existing_track",
                        lambda *a, **k: None)
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="reference",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")

    p, root = _setup(tmp_path / "missingref", [source_row])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    row = {**source_row, "local_ref": "sources/missing.wav"}
    p.db.rows = [row]
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="reference",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")

    p, root = _setup(tmp_path / "noref", [None])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    row = {**source_row, "local_ref": ""}
    p.db.rows = [row, {"id": "al1"}, None]
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="reference",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")

    p, root = _setup(tmp_path / "orphan", [
        source_row, {"id": "al1"}, {"id": "as1"}, None])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    with pytest.raises(ValueError, match="ASSIGNMENT_ORPHAN"):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="reference",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")


def test_import_one_decode_error_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(ingest, "_probe_audio_streams",
                        lambda *a: {"chosen": {"index": 0}})
    p, root = _setup(tmp_path, [None, None, None, None])
    source = root / "sources" / "in.wav"
    source.write_bytes(b"x")
    _uid_seq(monkeypatch)
    monkeypatch.setattr(ingest, "decode_one",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(OSError):
        ingest._import_one_inner(
            p, {"ffmpeg": "f", "ffprobe": "p"}, source, copy_mode="reference",
            stream_index=None, source_order=0, alias_order=0,
            projects_sources=root / "sources",
            artifacts_dir=root / "artifacts")

    for decoded, code in (
        ({"frames": 0, "rate": 48000, "channels": 1, "sha256": "x"},
         "DECODE_EMPTY"),
        ({"frames": 48000 * (ingest.SCHEMA_SECONDS_LIMIT + 1),
          "rate": 48000, "channels": 1, "sha256": "x"}, "DECODE_LIMIT"),
    ):
        p, root = _setup(tmp_path / ("dec-" + code),
                         [None, None, None, None])
        source = root / "sources" / "in.wav"
        source.write_bytes(b"x")
        _uid_seq(monkeypatch)
        monkeypatch.setattr(ingest, "decode_one", lambda *a, **k: decoded)
        with pytest.raises(ValueError, match=code):
            ingest._import_one_inner(
                p, {"ffmpeg": "f", "ffprobe": "p"}, source,
                copy_mode="reference", stream_index=None, source_order=0,
                alias_order=0, projects_sources=root / "sources",
                artifacts_dir=root / "artifacts")


def test_import_one_decode_audio_errors(monkeypatch, tmp_path):
    monkeypatch.setattr(ingest, "_probe_audio_streams",
                        lambda *a: {"chosen": {"index": 0}})
    cases = (
        ("missing", None, "whatever", "DECODE_EMPTY"),
        ("empty", b"", "whatever", "DECODE_EMPTY"),
        ("hash", b"x", "bad", "HASH_MISMATCH"),
    )
    for name, audio, decoded_sha, code in cases:
        p, root = _setup(tmp_path / name, [None, None, None, None])
        source = root / "sources" / "in.wav"
        source.write_bytes(b"x")
        _uid_seq(monkeypatch)
        if audio is not None:
            artifact_dir = root / "artifacts" / "art1"
            artifact_dir.mkdir()
            (artifact_dir / "audio.wav").write_bytes(audio)
        decoded = {"frames": 1, "rate": 48000, "channels": 1,
                   "sha256": decoded_sha}
        monkeypatch.setattr(ingest, "decode_one", lambda *a, **k: decoded)
        with pytest.raises(ValueError, match=code):
            ingest._import_one_inner(
                p, {"ffmpeg": "f", "ffprobe": "p"}, source,
                copy_mode="reference", stream_index=None, source_order=0,
                alias_order=0, projects_sources=root / "sources",
                artifacts_dir=root / "artifacts")
