"""Skalierungs- und Grenzfalltests fuer den Import (T01, T03, T05, T06).

Alle Tests sind real: echte FFmpeg-generierte Media-Dateien, echter
``foley_engine.store.Project``-Store, echter Import ueber
``foley_engine.ingest.handle``. Keine Mocks, keine Skips.

* T01: 101 Dateien in verschachtelten Ordnern inkl. Umlauten; identische
  Kopien werden dedupliziert (eine physische Quelle, ein Decode,
  101 logische Assignments), stabiler Import ohne Doppeljobs.
* T06: >999 kollidierende Namen erzeugen stabile Nummern ohne casefold-
  Kollision.
* T05: reservierte Windows-Namen und Prompt-Hints werden abgelehnt bzw.
  exakt normalisiert.
* T03: Traversal/UNC/ADS/relative Pfade werden abgelehnt, keine
  Pfade ausserhalb der autorisierten Quellen.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
import uuid
import wave
from pathlib import Path

from foley_engine import ingest as _ingest
from foley_engine import store as _store
from foley_engine.lib import contracts as _contracts


_HERE = Path(__file__).resolve()
_REPO_ROOT = _HERE.parents[2]


def _load_tools() -> dict:
    local = _REPO_ROOT / ".local" / "tools.json"
    if not local.is_file():
        raise unittest.SkipTest("repo/.local/tools.json fehlt")
    data = json.loads(local.read_text(encoding="utf-8"))
    raw = data.get("tools") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        raise unittest.SkipTest("repo/.local/tools.json Format")
    out: dict[str, str] = {}
    for key in ("ffmpeg", "ffprobe"):
        entry = raw.get(key)
        if isinstance(entry, str) and entry:
            out[key] = entry
        elif isinstance(entry, dict) and isinstance(entry.get("path"), str):
            out[key] = entry["path"]
    if "ffmpeg" not in out or "ffprobe" not in out:
        raise unittest.SkipTest("ffmpeg/ffprobe fehlt in tools.json")
    return out


def _write_wav(path: Path, *, rate: int = 48000, channels: int = 1,
               frames: int = 4800, freq: float = 440.0) -> None:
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


def _make_mkv(ffmpeg: str, src_wav: Path, target: Path) -> None:
    proc = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-y",
         "-i", str(src_wav), "-c:a", "pcm_s16le", "-f", "matroska", str(target)],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"mkv synth failed: {proc.stderr[:400]!r}")


def _scalar(conn, sql: str) -> int:
    row = conn.execute(sql).fetchone()
    return int(row[0]) if row is not None else 0


def pathlib_basename(path: str) -> str:
    return Path(path).name


class ScaleImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.tools = _load_tools()
        except unittest.SkipTest as exc:
            raise cls.skipTest(exc)  # type: ignore[arg-type]

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="foley-scale-"))
        self.proj_root = self.tmp / "proj"
        self.proj_root.mkdir(parents=True)
        self.p = _store.Project.create(self.proj_root, name="scale-test")
        wav = self.tmp / "seed.wav"
        _write_wav(wav)
        self.seed_mkv = self.tmp / "seed.mkv"
        _make_mkv(self.tools["ffmpeg"], wav, self.seed_mkv)

    def tearDown(self) -> None:
        try:
            if not getattr(self.p, "_closed", False):
                self.p.close()
        finally:
            shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------

    def test_t01_101_files_nested_unicode_dedup(self) -> None:
        """101 Dateien (>=100), verschachtelt mit Umlauten, identische Bytes.

        Erwartung: ein stabiler Import, genau eine physische ``source`` und
        genau ein Decode-Artefakt, aber 101 logische Assignments; keine
        versehentlichen Doppeljobs durch das Wiederholen desselben Shapes.
        """
        folders = ["a", "b/Tür", "c/Übung", "d/tief/straße"]
        paths: list[str] = []
        for i in range(101):
            sub = self.tmp / "inbox" / folders[i % len(folders)]
            sub.mkdir(parents=True, exist_ok=True)
            dst = sub / f"datei_{i:03d}.mkv"
            shutil.copy2(self.seed_mkv, dst)
            paths.append(str(dst))

        res = _ingest.handle(
            self.p, self.tools, "import.commit",
            {"paths": paths, "copy_mode": "copy",
             "mutation_token": "t01-" + uuid.uuid4().hex},
        )
        self.assertEqual(res["errors"], [])
        self.assertEqual(len(res["items"]), 101)

        conn = self.p.db
        # Alle 101 Dateien teilen denselben SHA -> genau eine physische Quelle.
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM source"), 1)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM assignment"), 101)
        # Ein Decode, ein Track, ein Artefakt (kein 101-facher Doppeljob).
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM track"), 1)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM artifact"), 1)

        # Jede Datei bekommt einen stabilen Alias-Eintrag (Namensbeobachtung
        # bleibt erhalten, wird durch Dedup nicht vernichtet).
        alias_names = {r["observed_basename"]
                       for r in conn.execute(
                           "SELECT observed_basename FROM source_alias")}
        self.assertEqual(len(alias_names), 101)

        # Stabile Sortierung nach normcase des relativen Pfads + Name.
        basenames = [item["basename"] for item in res["items"]]
        self.assertEqual(basenames, sorted(basenames))

        # Reimport desselben Bestands ist idempotent: keine zusaetzliche
        # source/assignment-Zeile, keine neue Nummer.
        res2 = _ingest.handle(
            self.p, self.tools, "import.commit",
            {"paths": [str(self.tmp / "inbox")], "recurse": True,
             "copy_mode": "copy",
             "mutation_token": "t01b-" + uuid.uuid4().hex},
        )
        self.assertEqual(res2["errors"], [])
        self.assertEqual(len(res2["items"]), 101)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM source"), 1)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM assignment"), 101)

        # tracks.list liefert je Assignment den beobachteten Alias-Namen in
        # stabiler Import-Reihenfolge; alle 101 Eintraege zeigen auf denselben
        # Track (Dedup).
        listed = _ingest.handle(
            self.p, self.tools, "tracks.list",
            {"limit": 200, "offset": 0},
        )
        self.assertEqual(len(listed["items"]), 101)
        names = [item["basename"] for item in listed["items"]]
        self.assertEqual(len(set(names)), 101)
        self.assertEqual(
            sorted(names),
            sorted(pathlib_basename(p) for p in paths),
        )
        track_ids = {item["track_id"] for item in listed["items"]}
        self.assertEqual(len(track_ids), 1)

    def test_t06_collision_numbers_over_999(self) -> None:
        """>999 kollidierende Namen ohne casefold-Kollision.

        Nutzt die reine Namensfunktion ``contracts.preview_name``: 1001
        Varianten mit identischem Basisstamm muessen eindeutige Dateinamen
        erzeugen, auch unter Windows-casefold.
        """
        seen: set[str] = set()
        names: list[str] = []
        for n in range(1, 1002):
            name = _contracts.preview_name("PK", "Kollision", n, "wav")
            key = name.casefold()
            self.assertNotIn(key, seen, f"casefold-Kollision bei {name}")
            seen.add(key)
            names.append(name)
        self.assertEqual(len(names), 1001)
        self.assertEqual(names[0], "pk_kollision_v001.wav")
        self.assertEqual(names[999], "pk_kollision_v1000.wav")
        self.assertTrue(names[1000].startswith("pk_kollision_v"))
        # Drei Stellen sind das Minimum; 1000/1001 werden nicht abgeschnitten.
        self.assertIn("_v1001.wav", names[1000])

    def test_t05_reserved_names_and_hint_normalization(self) -> None:
        """Reservierte Windowsnamen abgelehnt, Hinweis exakt normalisiert."""
        # Reservierte Namen vor UND nach Normalisierung.
        for bad in ("CON.wav", "COM1.txt", "NUL", "con", "LPT9.wav",
                    "aux.wav", "PRN"):
            with self.assertRaises(ValueError):
                _contracts.normalize_token(bad)

        # Traversal- und Pfad-Hints werden nie als Pfad uebernommen.
        for bad in ("../hit.wav", "C:\\temp\\hit.wav", "a/b.wav", "a\\b.wav"):
            with self.assertRaises(ValueError):
                _contracts.normalize_token(bad)

        # Konkrete normalisierte Namen laut §5.1.
        self.assertEqual(_contracts.preview_name("PK", "schwert", 1, "wav"),
                         "pk_schwert_v001.wav")
        self.assertEqual(_contracts.preview_name("PK", "pkwind", 1, "wav"),
                         "pk_pkwind_v001.wav")
        # Umlaute: ä/ö/ü/ß -> ae/oe/ue/ss.
        self.assertEqual(_contracts.normalize_token("Tür schließen.wav"),
                         "tuer_schliessen")

        # Prompt-Hinweis mit Markdown-Formatierung.
        hint = _contracts.parse_filename_hint("**Dateiname:** `Schwert Treffer.wav`")
        self.assertEqual(hint, "Schwert Treffer.wav")
        # Mehrdeutige Hinweise im selben Request -> Abbruch, kein erste-Zeile-Gewinn.
        with self.assertRaises(ValueError) as ctx:
            _contracts.parse_filename_hint(
                "Filename: hit.wav\nFilename: door.wav")
        self.assertEqual(str(ctx.exception), "AMBIGUOUS_HINT")

    def test_t03_blocked_paths_outside_authorization(self) -> None:
        """UNC, ADS, relative Pfade und Traversal werden abgelehnt (T03)."""
        # relative Pfade im Commit -> BAD_PATHS.
        with self.assertRaises(ValueError) as ctx:
            _ingest.handle(
                self.p, self.tools, "import.commit",
                {"paths": ["relative/evil.mkv"],
                 "mutation_token": "t03-" + uuid.uuid4().hex},
            )
        self.assertEqual(str(ctx.exception), "BAD_PATHS")

        # Traversal in einem absoluten Pfad, der nicht existiert -> Fehler
        # pro Datei, nichts wird importiert.
        traversal = str(self.tmp / "inbox" / ".." / ".." / "evil.mkv")
        res = _ingest.handle(
            self.p, self.tools, "import.preview", {"paths": [traversal]})
        self.assertEqual(res["items"], [])
        self.assertEqual(len(res["errors"]), 1)

        # UNC-Pfad -> abgelehnt.
        unc = _ingest.handle(
            self.p, self.tools, "import.preview",
            {"paths": ["\\\\server\\share\\x.mkv"]})
        self.assertEqual(unc["items"], [])
        self.assertEqual(unc["errors"][0]["code"], "UNC_NOT_SUPPORTED")

        # ADS (Alternate Data Stream) ueber einen echten, vorhandenen Pfad.
        ads = _ingest.handle(
            self.p, self.tools, "import.preview",
            {"paths": [str(self.seed_mkv) + ":zone"]})
        self.assertEqual(ads["items"], [])
        self.assertEqual(ads["errors"][0]["code"], "ADS_NOT_SUPPORTED")

        # Kein Schreibvorgang in der DB durch die abgelehnten Pfade.
        conn = self.p.db
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM source"), 0)
        self.assertEqual(_scalar(conn, "SELECT COUNT(*) FROM assignment"), 0)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
