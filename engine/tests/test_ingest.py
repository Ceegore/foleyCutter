"""Tests fuer foley_engine.ingest (P1b/P2a).

Deckt ab:
* Import-Preview ohne DB-Schreibvorgaenge,
* Import-Commit mit frischen Copies, Decode, DB-Persistenz (source, alias,
  track, artifact, assignment),
* Dedup gleicher Bytes + gleicher Stream -> keine doppelte Dekodierung,
* Order-Stabilitaet (Reihenfolge nach ``normcase(name)``),
* Partial-Failure-Isolation (eine unsupported Datei + eine gueltige Datei),
* Mutation-Receipt-Replay,
* ``tracks.list`` (Reopen-Pfad),
* Copy-Change-Erkennung ohne ``st_ctime_ns``-Abhaengigkeit (Windows).
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import uuid
import wave
from pathlib import Path

from foley_engine import ingest as _ingest
from foley_engine import store as _store


_HERE = Path(__file__).resolve()
_TESTS_DIR = _HERE.parent
_ENGINE_DIR = _TESTS_DIR.parent
_REPO_ROOT = _ENGINE_DIR.parent


def _load_tools() -> dict:
    local = _REPO_ROOT / ".local" / "tools.json"
    if not local.is_file():
        raise unittest.SkipTest("repo/.local/tools.json fehlt")
    data = json.loads(local.read_text(encoding="utf-8"))
    raw = data.get("tools") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        raise unittest.SkipTest("repo/.local/tools.json Format")
    out = {}
    for key in ("ffmpeg", "ffprobe", "python", "node"):
        entry = raw.get(key)
        if isinstance(entry, str) and entry:
            out[key] = entry
        elif isinstance(entry, dict) and isinstance(entry.get("path"), str):
            out[key] = entry["path"]
    if "ffmpeg" not in out or "ffprobe" not in out:
        raise unittest.SkipTest("ffmpeg/ffprobe fehlt in tools.json")
    return out


def _write_wav(path: Path, *, rate: int = 48000, channels: int = 2,
               frames: int = 4800, freq: float = 440.0) -> None:
    """Kleines deterministisches WAV (kein externer Generator noetig)."""
    import math
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        buf = bytearray()
        for i in range(frames):
            v = int(16000 * math.sin(2 * math.pi * freq * i / rate))
            for _ch in range(channels):
                buf.append(v & 0xFF)
                buf.append((v >> 8) & 0xFF)
        w.writeframes(bytes(buf))


def _make_mkv(tools: dict, src_wav: Path, target: Path) -> None:
    ff = tools["ffmpeg"]
    proc = subprocess.run(
        [
            ff, "-nostdin", "-hide_banner", "-v", "error", "-y",
            "-i", str(src_wav),
            "-c:a", "pcm_s16le",
            "-f", "matroska", str(target),
        ],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"mkv synth failed: {proc.stderr[:400]!r}")


def _scalar(conn, sql: str) -> int:
    row = conn.execute(sql).fetchone()
    return int(row[0]) if row is not None else 0


class IngestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.tools = _load_tools()
        except unittest.SkipTest as exc:
            raise cls.skipTest(exc)  # type: ignore[arg-type]

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="foley-ingest-"))
        self.proj_root = self.tmp / "proj"
        self.proj_root.mkdir(parents=True)
        self.p = _store.Project.create(self.proj_root, name="ingest-test")
        self.media_a = self.tmp / "a_source.wav"
        self.media_b = self.tmp / "b_source.wav"
        _write_wav(self.media_a, freq=440.0)
        _write_wav(self.media_b, freq=880.0)
        self.mkv_a = self.tmp / "a.mkv"
        _make_mkv(self.tools, self.media_a, self.mkv_a)

    def tearDown(self) -> None:
        try:
            if not getattr(self.p, "_closed", False):
                self.p.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------

    def test_preview_lists_files_without_writes(self) -> None:
        before = self._count_rows()
        res = _ingest.handle(
            self.p, self.tools, "import.preview",
            {"paths": [str(self.mkv_a)]},
        )
        self.assertEqual(sorted(r["basename"] for r in res["items"]), ["a.mkv"])
        self.assertEqual(res["errors"], [])
        item = res["items"][0]
        self.assertEqual(item["basename"], "a.mkv")
        self.assertGreater(item["size_bytes"], 0)
        self.assertEqual(self._count_rows(), before,
                         "Preview darf keine DB-Zeilen anlegen")

    def test_commit_creates_source_and_track(self) -> None:
        res = _ingest.handle(
            self.p, self.tools, "import.commit",
            {
                "paths": [str(self.mkv_a)],
                "copy_mode": "copy",
                "mutation_token": "tok-commit-1",
            },
        )
        self.assertEqual(res["errors"], [])
        self.assertEqual(len(res["items"]), 1)
        item = res["items"][0]
        for k in ("assignment_id", "track_id", "artifact_id", "frames",
                  "rate", "channels", "basename", "source_id"):
            self.assertIn(k, item)
        self.assertEqual(item["basename"], "a.mkv")
        self.assertEqual(item["rate"], 48000)
        self.assertEqual(item["channels"], 2)
        self.assertEqual(item["frames"], 4800)
        self.assertNotIn("_created_source", item)
        self.assertNotIn("_source_order", item)
        self.assertNotIn("_alias_order", item)

        conn = self.p.db
        src = conn.execute("SELECT * FROM source WHERE id=?", (item["source_id"],)).fetchone()
        self.assertIsNotNone(src)
        self.assertEqual(src["mode"], "copy")
        self.assertTrue(src["local_ref"].startswith("sources/"))
        self.assertIsNone(src["probe_json"])  # im Snapshot noch nicht persistiert
        disk = Path(self.proj_root) / src["local_ref"]
        self.assertTrue(disk.is_file())

        track = conn.execute("SELECT * FROM track WHERE id=?", (item["track_id"],)).fetchone()
        self.assertIsNotNone(track)
        self.assertEqual(track["sample_rate"], 48000)
        self.assertEqual(track["channel_count"], 2)
        self.assertEqual(track["frame_count"], 4800)
        self.assertEqual(track["artifact_id"], item["artifact_id"])

        art = conn.execute("SELECT * FROM artifact WHERE id=?", (item["artifact_id"],)).fetchone()
        self.assertIsNotNone(art)
        self.assertEqual(art["owner_type"], "track")
        self.assertEqual(art["owner_id"], item["track_id"])
        self.assertEqual(art["state"], "published")
        self.assertTrue((Path(self.proj_root) / art["relative_audio_path"]).is_file())
        self.assertTrue((Path(self.proj_root) / art["relative_sidecar_path"]).is_file())

        asn = conn.execute(
            "SELECT * FROM assignment WHERE id=?", (item["assignment_id"],)
        ).fetchone()
        self.assertIsNotNone(asn)
        self.assertEqual(asn["source_id"], item["source_id"])
        self.assertIsNotNone(asn["source_alias_id"])
        self.assertIsNone(asn["exception_code"])

    def test_dedup_same_bytes_same_stream(self) -> None:
        res1 = _ingest.handle(
            self.p, self.tools, "import.commit",
            {"paths": [str(self.mkv_a)], "mutation_token": "tok-dedup-a"},
        )
        res2 = _ingest.handle(
            self.p, self.tools, "import.commit",
            {"paths": [str(self.mkv_a)], "mutation_token": "tok-dedup-b"},
        )
        self.assertEqual(len(res1["items"]), 1)
        self.assertEqual(len(res2["items"]), 1)
        # Zweiter Import ist idempotent: gleiche assignment/source/artifact-IDs.
        self.assertEqual(res1["items"][0]["assignment_id"], res2["items"][0]["assignment_id"])
        self.assertEqual(res1["items"][0]["source_id"], res2["items"][0]["source_id"])
        # Nur eine source-Zeile, ein Alias, ein Assignment, ein Track, ein Artefakt.
        conn = self.p.db
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM source"), 1)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM source_alias"), 1)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM assignment"), 1)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM track"), 1)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM artifact"), 1)

    def test_order_is_stable_across_files(self) -> None:
        b_copy = self.tmp / "0_first.mkv"
        shutil.copy2(self.mkv_a, b_copy)
        res = _ingest.handle(
            self.p, self.tools, "import.commit",
            {
                "paths": [str(self.mkv_a), str(b_copy)],
                "mutation_token": "tok-order",
            },
        )
        self.assertEqual(res["errors"], [])
        names = [i["basename"] for i in res["items"]]
        self.assertEqual(names, ["0_first.mkv", "a.mkv"])

    def test_partial_failure_isolated(self) -> None:
        bogus = self.tmp / "z_unsupported.mp3"
        bogus.write_bytes(b"ID3" + b"\x00" * 128)
        res = _ingest.handle(
            self.p, self.tools, "import.commit",
            {
                "paths": [str(self.mkv_a), str(bogus)],
                "mutation_token": "tok-partial",
            },
        )
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["items"][0]["basename"], "a.mkv")
        self.assertEqual(len(res["errors"]), 1)
        self.assertEqual(res["errors"][0]["basename"], "z_unsupported.mp3")
        # Fehler-Code ist stabil und klein.
        self.assertIn(res["errors"][0]["code"],
                      {"UNSUPPORTED_SOURCE_FORMAT", "NO_AUDIO", "PROBE_JSON",
                       "DECODE_FAILED", "STREAM_UNSUPPORTED"})

    def test_mutation_receipt_replays(self) -> None:
        args = {"paths": [str(self.mkv_a)], "mutation_token": "tok-replay"}
        r1 = _ingest.handle(self.p, self.tools, "import.commit", args)
        r2 = _ingest.handle(self.p, self.tools, "import.commit", args)
        self.assertEqual(r1, r2)
        # Andere Bytes unter gleichem Token -> Receipt-Konflikt.
        with self.assertRaises(_store.StoreError) as ctx:
            _ingest.handle(
                self.p, self.tools, "import.commit",
                {"paths": [str(self.media_b)], "mutation_token": "tok-replay"},
            )
        self.assertEqual(ctx.exception.code, "RECEIPT_CONFLICT")

    def test_tracks_list_after_commit(self) -> None:
        _ingest.handle(
            self.p, self.tools, "import.commit",
            {"paths": [str(self.mkv_a)], "mutation_token": "tok-track-list"},
        )
        res = _ingest.handle(self.p, self.tools, "tracks.list", {"limit": 10, "offset": 0})
        self.assertEqual(len(res["items"]), 1)
        item = res["items"][0]
        for k in ("assignment_id", "track_id", "artifact_id", "frames",
                  "rate", "channels", "basename", "source_id"):
            self.assertIn(k, item)
        self.assertEqual(item["frames"], 4800)
        self.assertEqual(item["basename"], "a.mkv")

    def test_import_one_wrapper(self) -> None:
        item = _ingest.import_one(self.p, self.tools, self.mkv_a, "tok-one")
        self.assertEqual(item["basename"], "a.mkv")
        self.assertGreater(item["frames"], 0)

    def test_basename_windows_reserved_rejected(self) -> None:
        target = self.tmp / "CON.wav"
        _write_wav(target)
        res = _ingest.handle(
            self.p, self.tools, "import.commit",
            {"paths": [str(target)], "mutation_token": "tok-bad-name"},
        )
        self.assertEqual(res["items"], [])
        self.assertEqual(len(res["errors"]), 1)
        self.assertEqual(res["errors"][0]["code"], "BAD_BASENAME")

    def test_copy_streams_without_ctime_dependency(self) -> None:
        """Windows: ``st_ctime_ns`` aus fstat und lstat sind nicht vergleichbar.

        Der Copy-Weg muss auf ``(dev, ino, size, mtime_ns)`` basieren. Diese
        Regression prueft, dass eine Kopie mit einem echten, nicht-leeren
        WAV ueber den Streaming-Pfad erfolgreich verifiziert wird und eine
        Manipulation der Originaldatei (Groesse) im Copy-Pfad erkannt wird.
        """
        src = self.tmp / "stream_local.wav"
        _write_wav(src, frames=960)
        before = src.stat()
        target = self.tmp / "stream_target.wav"
        sha = _ingest._copy_stream(
            src, target, expected_size=before.st_size,
            max_bytes=_ingest.SIZE_LIMIT_BYTES,
        )
        self.assertEqual(len(sha), 64)
        self.assertEqual(_ingest._sha256_file(target), sha)
        after = src.stat()
        self.assertEqual(before.st_size, after.st_size)

        # Falsche expected_size -> SOURCE_CHANGED ohne Schreibversuch.
        with self.assertRaises(ValueError) as ctx:
            _ingest._copy_stream(
                src, self.tmp / "stream_target2.wav",
                expected_size=before.st_size + 1,
                max_bytes=_ingest.SIZE_LIMIT_BYTES,
            )
        self.assertEqual(str(ctx.exception), "SOURCE_CHANGED")
        self.assertFalse((self.tmp / "stream_target2.wav").exists())

    def test_reference_mode_imports_from_outside(self) -> None:
        """Referenzmodus: ``local_ref`` darf ausserhalb der Projektwurzel liegen.

        Wir pruefen, dass ``_safe_source_path`` jeden absoluten Pfad
        akzeptiert, der weder UNC, ADS noch Reparse enthaelt, und dass der
        Commit im Referenzmodus keinen ``sources/``-Ordner anlegt.
        """
        res = _ingest.handle(
            self.p, self.tools, "import.commit",
            {
                "paths": [str(self.mkv_a)],
                "copy_mode": "reference",
                "mutation_token": "tok-reference",
            },
        )
        self.assertEqual(res["errors"], [])
        self.assertEqual(len(res["items"]), 1)
        item = res["items"][0]
        src = self.p.db.execute(
            "SELECT mode, local_ref FROM source WHERE id=?", (item["source_id"],)
        ).fetchone()
        self.assertEqual(src["mode"], "reference")
        self.assertFalse(src["local_ref"].startswith("sources/"))
        # Kein sources/<uuid>-Ordner
        sources_dir = Path(self.proj_root) / "sources"
        self.assertEqual(list(sources_dir.iterdir()), [])

    def test_bad_paths_and_params(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            _ingest.handle(self.p, self.tools, "import.preview", {})
        self.assertEqual(str(ctx.exception), "BAD_PATHS")
        with self.assertRaises(ValueError) as ctx:
            _ingest.handle(self.p, self.tools, "import.commit",
                           {"paths": [str(self.mkv_a)]})
        self.assertEqual(str(ctx.exception), "MUTATION_TOKEN_REQUIRED")
        with self.assertRaises(ValueError) as ctx:
            _ingest.handle(self.p, self.tools, "import.preview",
                           {"paths": ["relative.mkv"]})
        self.assertEqual(ctx.exception.args[0], "BAD_PATHS")
        with self.assertRaises(ValueError) as ctx:
            _ingest.handle(self.p, self.tools, "unknown.method", {})
        self.assertEqual(str(ctx.exception), "UNKNOWN_METHOD")

    def test_unc_and_ads_rejected(self) -> None:
        if os.name != "nt":
            raise unittest.SkipTest("nur Windows-UNC/ADS")
        res = _ingest.handle(
            self.p, self.tools, "import.preview",
            {"paths": ["\\\\server\\share\\x.mkv"]},
        )
        self.assertEqual(res["items"], [])
        self.assertEqual(res["errors"][0]["code"], "UNC_NOT_SUPPORTED")
        # ADS ueber einen echten Pfad mit ":" wird abgelehnt.
        res2 = _ingest.handle(
            self.p, self.tools, "import.preview",
            {"paths": [str(self.mkv_a) + ":zone"]},
        )
        self.assertEqual(res2["items"], [])
        self.assertEqual(res2["errors"][0]["code"], "ADS_NOT_SUPPORTED")

    # ------------------------------------------------------------------

    def _count_rows(self) -> int:
        conn = self.p.db
        total = 0
        for tbl in ("source", "source_alias", "track", "artifact",
                    "assignment", "mutation_receipt"):
            total += _scalar(conn, f"SELECT COUNT(*) FROM {tbl}")
        return total


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
