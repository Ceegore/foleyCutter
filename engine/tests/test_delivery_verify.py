"""Folder-/ZIP-Verifikation und ZIP-Lesefehler der Delivery."""

from __future__ import annotations

import hashlib
import zipfile

import pytest

from foley_engine import delivery

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"
U3 = "00000000-0000-4000-8000-000000000003"

AUDIO = b"audio"
SIDECAR = b"sidecar"

MANIFEST = None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _manifest_bytes():
    entry = {"candidate_id": U1, "revision_id": U2, "artifact_id": U3,
             "format_hash": "f" * 64, "sample_rate": 48000, "channels": 1,
             "frames": 1, "name": "a_v001.wav", "path": "a_v001.wav",
             "audio_sha256": _sha(AUDIO), "sidecar_sha256": _sha(SIDECAR),
             "size_bytes": len(AUDIO), "sidecar_size_bytes": len(SIDECAR),
             "stable_fingerprint": "d" * 64, "action": "new"}
    doc = delivery.mf.build({
        "run_id": U1, "project_id": U2, "target_id": U3,
        "logical_target_id": "target", "delivery_kind": "folder",
        "mode": "full", "created_at": "2026-01-01T00:00:00Z"}, [entry])
    return doc, delivery.mf.dumps(doc)


def _folder(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    doc, raw = _manifest_bytes()
    (folder / "manifest.json").write_bytes(raw)
    (folder / "a_v001.wav").write_bytes(AUDIO)
    (folder / "a_v001.wav.provenance.json").write_bytes(SIDECAR)
    return folder, doc, raw


def _zip(path, files, compression=zipfile.ZIP_STORED):
    with zipfile.ZipFile(path, "w", compression=compression) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def _zip_files():
    doc, raw = _manifest_bytes()
    return {"manifest.json": raw, "a_v001.wav": AUDIO,
            "a_v001.wav.provenance.json": SIDECAR}, doc, raw


def test_verify_folder_issue_paths(tmp_path, monkeypatch):
    folder, _, _ = _folder(tmp_path)
    (folder / "extra.bin").write_bytes(b"x")
    report = delivery.verify_export(folder)
    assert report["status"] == "ok" and report["issues"] == []
    assert report["warnings"] == [{"code": "unexpected_member", "name": "extra.bin"}]

    folder2 = tmp_path / "folder2"
    folder2.mkdir()
    _doc, raw = _manifest_bytes()
    (folder2 / "manifest.json").write_bytes(raw)
    report2 = delivery.verify_export(folder2)
    assert any(i["code"] == "missing_member" for i in report2["issues"])

    folder3 = tmp_path / "folder3"
    folder3.mkdir()
    (folder3 / "manifest.json").write_bytes(raw)
    (folder3 / "a_v001.wav").write_bytes(AUDIO)
    (folder3 / "a_v001.wav.provenance.json").write_bytes(SIDECAR)
    (folder3 / "subdir").mkdir()

    real_ensure = delivery._ensure_regular

    def fail_audio(path):
        if path.name == "a_v001.wav":
            raise delivery.ExportError("X")
        return real_ensure(path)

    monkeypatch.setattr(delivery, "_ensure_regular", fail_audio)
    report3 = delivery.verify_export(folder3)
    assert any(i["code"] == "member_unreadable" for i in report3["issues"])
    monkeypatch.setattr(delivery, "_ensure_regular", real_ensure)

    def fail_sha(path):
        if path.name == "a_v001.wav":
            raise OSError("x")
        return hashlib.sha256(path.read_bytes()).hexdigest()

    monkeypatch.setattr(delivery, "_sha256_file", fail_sha)
    report4 = delivery.verify_export(folder3)
    assert any(i["code"] == "member_unreadable" for i in report4["issues"])


def test_verify_zip_real_error_paths(tmp_path, monkeypatch):
    files, _doc, _raw = _zip_files()
    good = _zip(tmp_path / "good.zip", files)
    assert delivery.verify_export(good)["status"] == "ok"

    corrupt = tmp_path / "corrupt.zip"
    corrupt.write_bytes(b"not a zip")
    report = delivery.verify_export(corrupt)
    assert report["issues"][0]["code"] == "ZIP_CORRUPT"

    no_manifest = _zip(tmp_path / "nomanifest.zip", {"a.wav": b"x"})
    report = delivery.verify_export(no_manifest)
    assert report["issues"][0]["code"] == "ZIP_NO_MANIFEST"

    compressed = _zip(tmp_path / "compressed.zip", files,
                      compression=zipfile.ZIP_BZIP2)
    report = delivery.verify_export(compressed)
    assert report["issues"][0]["code"] == "ZIP_COMPRESSION"

    extra = _zip(tmp_path / "extra.zip", {**files, "extra.bin": b"x"})
    report = delivery.verify_export(extra)
    assert any(i["code"] == "zip_member_set_mismatch"
               for i in report["issues"])

    only_manifest = _zip(tmp_path / "onlymanifest.zip",
                         {"manifest.json": files["manifest.json"]})
    report = delivery.verify_export(only_manifest)
    assert any(i["code"] == "missing_member" for i in report["issues"])

    wrong_size = _zip(tmp_path / "wrongsize.zip",
                      {**files, "a_v001.wav": b"longer"})
    report = delivery.verify_export(wrong_size)
    assert any(i["code"] == "size_mismatch" for i in report["issues"])

    bad_manifest = _zip(tmp_path / "badmanifest.zip", {"manifest.json": b"{"})
    report = delivery.verify_export(bad_manifest)
    assert report["issues"][0]["code"] == "MANIFEST_INVALID"

    real_open = zipfile.ZipFile.open
    monkeypatch.setattr(zipfile.ZipFile, "testzip", lambda self: None)

    def fail_audio(self, name, mode="r", *a, **k):
        target = name.filename if hasattr(name, "filename") else name
        if target == "a_v001.wav":
            raise zipfile.BadZipFile("bad")
        return real_open(self, name, mode, *a, **k)

    monkeypatch.setattr(zipfile.ZipFile, "open", fail_audio)
    report = delivery.verify_export(good)
    assert any(i["code"] == "member_unreadable" for i in report["issues"])


def test_verify_zip_limit_and_entry_errors(tmp_path, monkeypatch):
    path = tmp_path / "fake.zip"
    path.write_bytes(b"zip")

    class Entry:
        def __init__(self, name="a", size=1, is_dir=False, flags=0,
                     compress=0, mode=0):
            self.filename = name
            self.file_size = size
            self.flag_bits = flags
            self.compress_type = compress
            self.external_attr = mode << 16
            self._dir = is_dir

        def is_dir(self):
            return self._dir

    class Archive:
        def __init__(self, entries, bad=None):
            self.entries = entries
            self.bad = bad

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def infolist(self):
            return self.entries

        def testzip(self):
            return self.bad

    report = {"status": "ok", "issues": []}
    monkeypatch.setattr(delivery, "_ZIP_MEMBER_LIMIT", 0)
    monkeypatch.setattr(delivery.zipfile, "ZipFile",
                        lambda *a, **k: Archive([Entry(), Entry()]))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_zip(path, report)
    assert caught.value.code == "ZIP_MEMBER_LIMIT"

    monkeypatch.setattr(delivery, "_ZIP_MEMBER_LIMIT", 100)
    monkeypatch.setattr(delivery.zipfile, "ZipFile",
                        lambda *a, **k: Archive([Entry()], bad="a"))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_zip(path, report)
    assert caught.value.code == "ZIP_CRC_MISMATCH"

    monkeypatch.setattr(delivery, "_ZIP_MEMBER_LIMIT_BYTES", 0)
    monkeypatch.setattr(delivery.zipfile, "ZipFile",
                        lambda *a, **k: Archive([Entry(size=1)]))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_zip(path, report)
    assert caught.value.code == "ZIP_MEMBER_SIZE_LIMIT"

    monkeypatch.setattr(delivery, "_ZIP_MEMBER_LIMIT_BYTES", 100)
    monkeypatch.setattr(delivery, "_ZIP_TOTAL_LIMIT", 0)
    monkeypatch.setattr(delivery.zipfile, "ZipFile",
                        lambda *a, **k: Archive([Entry(size=1)]))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_zip(path, report)
    assert caught.value.code == "ZIP_TOTAL_LIMIT"

    monkeypatch.setattr(delivery, "_ZIP_TOTAL_LIMIT", 1000)
    monkeypatch.setattr(delivery.zipfile, "ZipFile",
                        lambda *a, **k: Archive([Entry(is_dir=True)]))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_zip(path, report)
    assert caught.value.code == "ZIP_UNSUPPORTED_MEMBER"

    monkeypatch.setattr(delivery.zipfile, "ZipFile",
                        lambda *a, **k: Archive([Entry(flags=1)]))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_zip(path, report)
    assert caught.value.code == "ZIP_ENCRYPTED"

    monkeypatch.setattr(delivery.zipfile, "ZipFile",
                        lambda *a, **k: Archive([Entry(compress=12)]))
    with pytest.raises(delivery.ExportError) as caught:
        delivery._verify_zip(path, report)
    assert caught.value.code == "ZIP_COMPRESSION"


def test_read_zip_member_errors():
    class Info:
        file_size = 10

    class Archive:
        def __init__(self, info, data=b"x"):
            self.info = info
            self.data = data

        def getinfo(self, name):
            if self.info is None:
                raise KeyError(name)
            return self.info

        def open(self, info):
            data = self.data

            class Ctx:
                def __enter__(self):
                    import io
                    return io.BytesIO(data)

                def __exit__(self, *a):
                    return False

            return Ctx()

    with pytest.raises(delivery.ExportError) as caught:
        delivery._read_zip_member(Archive(None), "x", 100)
    assert caught.value.code == "ZIP_NO_MANIFEST"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._read_zip_member(Archive(Info()), "x", 5)
    assert caught.value.code == "ZIP_MANIFEST_LIMIT"
    with pytest.raises(delivery.ExportError) as caught:
        delivery._read_zip_member(Archive(Info(), b"x"), "x", 100)
    assert caught.value.code == "ZIP_MANIFEST_SIZE"
