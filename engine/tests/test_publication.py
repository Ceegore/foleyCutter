"""Direct tests for publication/verify_members security primitives.

These helpers are not covered by the export pipeline tests because the
product export path uses its own manifest verifier.  The tests pin the exact
no-extraction input checks and no-replace deliverables.
"""
from __future__ import annotations

import hashlib
import os
import stat
import struct
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

from foley_engine.lib import publication, verify_members


def meta(data: bytes) -> dict:
    return {"size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class TestMemberName(unittest.TestCase):
    def test_valid_names_are_casefolded(self) -> None:
        self.assertEqual(verify_members.member_name("A.WAV"), "a.wav")
        self.assertEqual(verify_members.member_name("folder-1/sub_dir/File-01.wav"),
                         "folder-1/sub_dir/file-01.wav")
        self.assertEqual(verify_members.member_name("0"), "0")

    def test_invalid_names_are_rejected(self) -> None:
        bad = [
            None, 1, "", "/a", "a/", "a//b", "a\\b", "a b", "a:b",
            ".hidden", "a/./b", "a/../b", "a./b", "a/b.", "ä.wav", "a" * 241,
            "CON", "con.txt", "PRN", "AUX", "NUL", "COM1", "com9.wav",
            "LPT1", "lpt9.txt", "a\x00b",
        ]
        for name in bad:
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as ctx:
                    verify_members.member_name(name)  # type: ignore[arg-type]
                self.assertEqual(str(ctx.exception), "BAD_MEMBER")


class TestVerifyZip(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _zip(self, entries: list[tuple[str, bytes]], *,
             compression: int = zipfile.ZIP_DEFLATED,
             modes: dict[str, int] | None = None) -> Path:
        path = self.tmp / f"case-{len(list(self.tmp.iterdir()))}.zip"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(path, "w", compression=compression) as archive:
                for name, data in entries:
                    if modes and name in modes:
                        info = zipfile.ZipInfo(name)
                        info.compress_type = compression
                        info.external_attr = modes[name] << 16
                        archive.writestr(info, data)
                    else:
                        archive.writestr(name, data)
        return path

    def test_valid_archives_stored_deflated_and_nested(self) -> None:
        for compression in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            entries = [("side.json", b"{}"), ("folder/audio.wav", b"RIFFdata")]
            path = self._zip(entries, compression=compression)
            expected = {name: meta(data) for name, data in entries}
            with self.subTest(compression=compression):
                self.assertEqual(
                    verify_members.verify_zip(path, expected),
                    {"members": 2, "size_bytes": 10})

    def test_limits_and_expected_metadata_validation(self) -> None:
        entries = [("a", b"123"), ("b", b"45")]
        path = self._zip(entries)
        expected = {name: meta(data) for name, data in entries}
        self.assertEqual(verify_members.verify_zip(
            path, expected, max_members=2, max_total=5), {"members": 2, "size_bytes": 5})
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(path, expected, max_members=1)
        self.assertEqual(str(ctx.exception), "MEMBER_LIMIT")
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(path, expected, max_total=4)
        self.assertEqual(str(ctx.exception), "TOTAL_LIMIT")
        bad_metas = [
            {"size_bytes": True, "sha256": "0" * 64},
            {"size_bytes": -1, "sha256": "0" * 64},
            {"size_bytes": "3", "sha256": "0" * 64},
            {"size_bytes": 3, "sha256": "A" * 64},
            {"size_bytes": 3, "sha256": "0" * 63},
        ]
        for bad in bad_metas:
            with self.subTest(meta=bad), self.assertRaises(ValueError) as ctx:
                verify_members.verify_zip(self.tmp / "does-not-exist.zip", {"a": bad})
            self.assertEqual(str(ctx.exception), "BAD_EXPECTATION")

    def test_expected_name_collisions(self) -> None:
        expected = {"A.wav": meta(b"a"), "a.wav": meta(b"b")}
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(self.tmp / "no.zip", expected)
        self.assertEqual(str(ctx.exception), "NAME_COLLISION")
        expected = {"dir": meta(b"a"), "dir/file": meta(b"b")}
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(self.tmp / "no.zip", expected)
        self.assertEqual(str(ctx.exception), "FILE_DIRECTORY_COLLISION")

    def test_member_count_unexpected_and_duplicate(self) -> None:
        path = self._zip([("a", b"1"), ("b", b"2")])
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(path, {"a": meta(b"1")})
        self.assertEqual(str(ctx.exception), "MEMBER_COUNT")
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(
                path, {"a": meta(b"1"), "c": meta(b"3")})
        self.assertEqual(str(ctx.exception), "UNEXPECTED_OR_DUPLICATE_MEMBER")
        duplicate = self._zip([("a", b"1"), ("a", b"1")])
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(
                duplicate, {"a": meta(b"1"), "b": meta(b"2")})
        self.assertEqual(str(ctx.exception), "UNEXPECTED_OR_DUPLICATE_MEMBER")

    def test_bad_zip_member_name_is_rejected(self) -> None:
        path = self._zip([("bad name", b"1"), ("ok", b"2")])
        expected = {"ok": meta(b"2"), "other": meta(b"3")}
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(path, expected)
        self.assertEqual(str(ctx.exception), "BAD_MEMBER")

    def test_unsupported_modes_and_compression(self) -> None:
        for mode in (stat.S_IFDIR | 0o755, stat.S_IFLNK | 0o777):
            path = self._zip([("entry", b"")], modes={"entry": mode})
            with self.subTest(mode=oct(mode)), self.assertRaises(ValueError) as ctx:
                verify_members.verify_zip(path, {"entry": meta(b"")})
            self.assertEqual(str(ctx.exception), "UNSUPPORTED_MEMBER")
        path = self._zip([("entry", b"abc")], compression=zipfile.ZIP_BZIP2)
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(path, {"entry": meta(b"abc")})
        self.assertEqual(str(ctx.exception), "UNSUPPORTED_MEMBER")

    def test_encrypted_flag_is_rejected(self) -> None:
        path = self._zip([("entry", b"abc")])
        raw = bytearray(path.read_bytes())
        # Set the encrypted bit in the local and central headers.  The file
        # stays an otherwise-valid ZIP and is rejected before extraction.
        local = raw.find(b"PK\x03\x04")
        central = raw.find(b"PK\x01\x02")
        self.assertGreaterEqual(local, 0)
        self.assertGreaterEqual(central, 0)
        struct.pack_into("<H", raw, local + 6, 1)
        struct.pack_into("<H", raw, central + 8, 1)
        path.write_bytes(raw)
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(path, {"entry": meta(b"abc")})
        self.assertEqual(str(ctx.exception), "UNSUPPORTED_MEMBER")

    def test_size_and_hash_mismatch(self) -> None:
        path = self._zip([("entry", b"abc")])
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(
                path, {"entry": {"size_bytes": 4, "sha256": meta(b"abc")["sha256"]}})
        self.assertEqual(str(ctx.exception), "SIZE_MISMATCH")
        with self.assertRaises(ValueError) as ctx:
            verify_members.verify_zip(
                path, {"entry": {"size_bytes": 3, "sha256": "0" * 64}})
        self.assertEqual(str(ctx.exception), "HASH_MISMATCH")


class TestPublication(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, relative: str, data: bytes) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_regular_rejects_directories_and_missing(self) -> None:
        path = self._write("file.bin", b"data")
        self.assertTrue(stat.S_ISREG(publication.regular(path).st_mode))
        with self.assertRaises(ValueError) as ctx:
            publication.regular(self.root)
        self.assertEqual(str(ctx.exception), "UNSAFE_FILE")
        with self.assertRaises(FileNotFoundError):
            publication.regular(self.root / "missing")

    def test_check_members(self) -> None:
        self.assertIsNone(publication.check_members(["a", "sub/b"]))
        for names, code in (
            (["A", "a"], "NAME_COLLISION"),
            (["dir", "dir/file"], "FILE_DIRECTORY_COLLISION"),
        ):
            with self.subTest(names=names), self.assertRaises(ValueError) as ctx:
                publication.check_members(names)
            self.assertEqual(str(ctx.exception), code)

    def test_sync_file_and_publish_new_no_replace(self) -> None:
        staged = self._write("staged.bin", b"payload")
        publication.sync_file(staged)
        final = self.root / "final.bin"
        publication.publish_new(staged, final)
        self.assertEqual(final.read_bytes(), b"payload")
        self.assertFalse(staged.exists())
        # The existing destination is never overwritten.
        staged2 = self._write("staged2.bin", b"other")
        with self.assertRaises(FileExistsError):
            publication.publish_new(staged2, final)
        self.assertTrue(staged2.exists())
        self.assertEqual(final.read_bytes(), b"payload")

    def test_publish_new_same_parent_and_type_checks(self) -> None:
        staged = self._write("one/staged.bin", b"payload")
        other = self.root / "two"
        other.mkdir()
        with self.assertRaises(ValueError) as ctx:
            publication.publish_new(staged, other / "final.bin")
        self.assertEqual(str(ctx.exception), "SAME_PARENT_REQUIRED")
        directory = self.root / "one" / "staged-dir"
        directory.mkdir()
        with self.assertRaises(ValueError) as ctx:
            publication.publish_new(directory, self.root / "one" / "final-dir")
        self.assertEqual(str(ctx.exception), "UNSAFE_FILE")

    def test_publish_new_directory(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows directory publish semantics")
        staged = self.root / "staged-dir"
        staged.mkdir()
        (staged / "file").write_text("data", encoding="utf-8")
        final = self.root / "final-dir"
        publication.publish_new(staged, final, directory=True)
        self.assertFalse(staged.exists())
        self.assertEqual((final / "file").read_text(encoding="utf-8"), "data")

    def test_verify_folder_valid_and_errors(self) -> None:
        self._write("a.wav", b"a")
        self._write("sub/b.json", b"bb")
        expected = {"a.wav": meta(b"a"), "sub/b.json": meta(b"bb")}
        self.assertEqual(publication.verify_folder(self.root, expected), 2)
        with self.assertRaises(ValueError) as ctx:
            publication.verify_folder(self.root, {
                "a.wav": meta(b"a"), "sub/b.json": meta(b"wrong")})
        self.assertEqual(str(ctx.exception), "MEMBER_MISMATCH")
        with self.assertRaises(ValueError) as ctx:
            publication.verify_folder(self.root, {"a.wav": meta(b"a")})
        self.assertEqual(str(ctx.exception), "UNEXPECTED_MEMBER")
        extra = self._write("extra.txt", b"x")
        with self.assertRaises(ValueError) as ctx:
            publication.verify_folder(self.root, expected)
        self.assertEqual(str(ctx.exception), "UNEXPECTED_MEMBER")
        extra.unlink()
        with self.assertRaises(ValueError) as ctx:
            publication.verify_folder(self.root, {**expected, "missing": meta(b"m")})
        self.assertEqual(str(ctx.exception), "MISSING_MEMBER")
        with self.assertRaises(ValueError) as ctx:
            publication.verify_folder(self.root / "a.wav", expected)
        self.assertEqual(str(ctx.exception), "UNSAFE_DIRECTORY")

    def test_verify_folder_rejects_extra_directory(self) -> None:
        self._write("a.wav", b"a")
        (self.root / "extra-dir").mkdir()
        with self.assertRaises(ValueError) as ctx:
            publication.verify_folder(self.root, {"a.wav": meta(b"a")})
        self.assertEqual(str(ctx.exception), "UNEXPECTED_MEMBER")

    def test_classify_delivery_truth_table(self) -> None:
        valid = {"intent_valid": True, "authorization_current": True,
                 "ledger_committed": False}
        cases = [
            ({**valid, "final_state": "absent", "staged_state": "valid",
              "authorization_current": True}, "publish_after_guard"),
            ({**valid, "final_state": "absent", "staged_state": "valid",
              "authorization_current": False}, "incomplete_preserve"),
            ({**valid, "final_state": "valid", "staged_state": "absent",
              "authorization_current": True}, "adopt_current"),
            ({**valid, "final_state": "valid", "staged_state": "absent",
              "authorization_current": False}, "adopt_historical_stale"),
            ({**valid, "final_state": "absent", "staged_state": "absent"},
             "incomplete_preserve"),
            ({**valid, "final_state": "valid", "staged_state": "valid",
              "ledger_committed": True}, "already_committed"),
            ({**valid, "final_state": "absent", "staged_state": "absent",
              "ledger_committed": True}, "stale_missing"),
            ({**valid, "intent_valid": False, "final_state": "conflict",
              "staged_state": "conflict"}, "conflict"),
            ({**valid, "final_state": "conflict", "staged_state": "valid"},
             "conflict"),
            ({**valid, "final_state": "absent", "staged_state": "conflict"},
             "conflict"),
        ]
        for kwargs, expected in cases:
            with self.subTest(kwargs=kwargs, expected=expected):
                self.assertEqual(publication.classify_delivery(**kwargs), expected)
        for final_state, staged_state in (("bad", "valid"), ("absent", "bad")):
            with self.subTest(final_state=final_state, staged_state=staged_state):
                with self.assertRaises(ValueError) as ctx:
                    publication.classify_delivery(
                        final_state=final_state, staged_state=staged_state,
                        **valid)
                self.assertEqual(str(ctx.exception), "BAD_VERIFY_STATE")

    def test_verified_zip_publish(self) -> None:
        data = b"abc"
        staged = self.root / "staged.zip"
        with zipfile.ZipFile(staged, "w") as archive:
            archive.writestr("entry", data)
        expected = {"entry": meta(data)}
        final = self.root / "final.zip"
        published_bytes = staged.read_bytes()
        self.assertEqual(publication.verified_zip_publish(staged, final, expected),
                         {"members": 1, "size_bytes": 3})
        self.assertEqual(final.read_bytes(), published_bytes)
        self.assertTrue(final.exists())
        self.assertFalse(staged.exists())
        staged2 = self.root / "staged2.zip"
        with zipfile.ZipFile(staged2, "w") as archive:
            archive.writestr("entry", data)
        with self.assertRaises(FileExistsError):
            publication.verified_zip_publish(staged2, final, expected)
        self.assertTrue(staged2.exists())
        staged3 = self.root / "staged3.zip"
        with zipfile.ZipFile(staged3, "w") as archive:
            archive.writestr("entry", b"bad")
        with self.assertRaises(ValueError) as ctx:
            publication.verified_zip_publish(staged3, self.root / "final3.zip",
                                             expected)
        self.assertEqual(str(ctx.exception), "HASH_MISMATCH")
        self.assertTrue(staged3.exists())
        self.assertFalse((self.root / "final3.zip").exists())


if __name__ == "__main__":
    unittest.main()
