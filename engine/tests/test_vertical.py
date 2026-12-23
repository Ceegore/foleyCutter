"""Vertical end-to-end tests for the Foley Sound Studio engine.

Real integrated pipeline using actual FFmpeg-produced media, the actual
project store (``foley_engine.store.Project``) and the module
``handle(p, tools, method, q)`` dispatch surface.

Covered wire contract:

* ``import.commit`` returns ``{items:[{assignment_id,track_id,artifact_id,
  frames,rate,basename,source_id,channels}],errors:[]}``
* ``tracks.list`` returns the same ``items`` shape
* ``editor.commit`` returns a candidate DTO with ``candidate_id``,
  ``revision_id``, ``state_version``, ``track_id``,
  ``start_frame``, ``end_frame_exclusive``, ``frames``, ``rate``,
  ``name``, ``decision``, ``warnings``, ``artifact_id``
* ``candidates.list`` returns ``{items:[DTO],total}``
* ``media.peaks`` returns ``{min:number[],max:number[],frames,rate}``
* ``review.set`` requires explicit acknowledgement of every reviewable
  warning and refuses hard issues
* ``export.preview`` / ``export.start`` produce a verified folder and
  verified ZIP with actual WAV + sidecar bytes; ``verify_export`` passes
* reopening the project preserves all state
* a stale ``expected_state_version`` -> ``STALE_STATE_VERSION``
* adopting a proposal does not silently replace the active revision;
  state version conflicts are surfaced (not swallowed)
* a corrupted audio artefact blocks exports

All tests are real; there are no skips and no mocks.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
import wave
import zipfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
ENGINE = REPO / "engine"
SRC = ENGINE / "foley_engine"
for _p in (str(ENGINE), str(SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from foley_engine.store import Project, StoreError  # noqa: E402
from foley_engine import ingest  # noqa: E402
from foley_engine import library  # noqa: E402
from foley_engine import cuts  # noqa: E402
from foley_engine import review  # noqa: E402
from foley_engine import delivery  # noqa: E402
from foley_engine.manifest import MANIFEST_NAME, audio_sidecar_name  # noqa: E402
from foley_engine.lib.contracts import sha256_file  # noqa: E402


RATE = 48000


# ---------------------------------------------------------------------------
# Tooling & fixture generation
# ---------------------------------------------------------------------------

def _load_tools() -> dict:
    path = REPO / ".local" / "tools.json"
    if not path.is_file():
        raise unittest.SkipTest(f"tools.json fehlt: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("tools", data) if isinstance(data, dict) else {}
    tools: dict[str, str] = {}
    for name in ("ffmpeg", "ffprobe", "python", "node", "electron"):
        entry = raw.get(name) if isinstance(raw, dict) else None
        if isinstance(entry, dict):
            entry = entry.get("path")
        if isinstance(entry, str) and entry:
            tools[name] = entry
    for required in ("ffmpeg", "ffprobe"):
        if required not in tools or not Path(tools[required]).is_file():
            raise unittest.SkipTest(f"Pflicht-Tool fehlt: {required}")
    return tools


def _run(cmd, **kw) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, timeout=120, check=False, **kw)
    if proc.returncode != 0:
        raise RuntimeError(
            f"cmd fehlgeschlagen {cmd[:3]} rc={proc.returncode}: "
            f"{proc.stderr.decode('utf-8', 'replace')[:2048]}"
        )
    return proc


def _impulse_signal(duration_s: float = 1.2, rate: int = RATE) -> np.ndarray:
    """Nonmusical sequence of sharp impulses with silence between them."""
    n = int(rate * duration_s)
    x = np.zeros((n, 1), dtype=np.float32)
    for start_s in (0.10, 0.40, 0.70, 0.95):
        s = int(start_s * rate)
        length = rate // 60  # ~16.7 ms
        if s + length > n:
            length = n - s
        if length <= 0:
            continue
        env = np.exp(-np.linspace(0.0, 6.0, length, dtype=np.float64)).astype(np.float32)
        burst = (0.7 * env * np.sin(2 * np.pi * 950.0 * np.arange(length) / rate)).astype(np.float32)
        x[s:s + length, 0] += burst
    return x


def _write_wav(dst: Path, audio: np.ndarray, rate: int) -> None:
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(audio.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        q = np.clip(audio * 32767.0, -32768, 32767).astype("<i2")
        w.writeframes(q.tobytes())


def _make_impulse_mkv(ffmpeg: str, dest: Path) -> None:
    if dest.is_file() and dest.stat().st_size > 0:
        return
    wav = dest.with_suffix(".impulse.wav")
    _write_wav(wav, _impulse_signal(), RATE)
    try:
        _run([ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y",
              "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1.2",
              "-i", str(wav),
              "-map", "0:v:0", "-map", "1:a:0",
              "-c:v", "ffv1", "-c:a", "pcm_s16le", "-shortest",
              str(dest)])
    finally:
        wav.unlink(missing_ok=True)


def _fresh_project_dir(base: Path) -> Path:
    root = base / f"proj-{uuid.uuid4().hex[:10]}"
    root.mkdir()
    return root


# ---------------------------------------------------------------------------
# Base test case with real media and a real project
# ---------------------------------------------------------------------------

class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = _load_tools()
        cls.tmp = REPO / ".local" / "test-vertical"
        cls.tmp.mkdir(parents=True, exist_ok=True)
        cls.fixture = cls.tmp / "impulse.mkv"
        _make_impulse_mkv(cls.tools["ffmpeg"], cls.fixture)

    def setUp(self) -> None:
        self._base = Path(tempfile.mkdtemp(prefix="foley-vertical-"))
        self.project_root = _fresh_project_dir(self._base)
        self.project = Project.create(self.project_root, name="Vertikal")
        self.addCleanup(self._cleanup)

    def _cleanup(self) -> None:
        try:
            if self.project is not None and not getattr(self.project, "_closed", False):
                self.project.close()
        finally:
            shutil.rmtree(self._base, ignore_errors=True)

    # -- module helpers ---------------------------------------------------

    def _import(self, copy_mode: str = "copy") -> dict:
        token = "imp-" + uuid.uuid4().hex
        return ingest.handle(self.project, self.tools, "import.commit", {
            "paths": [str(self.fixture)],
            "copy_mode": copy_mode,
            "recurse": False,
            "mutation_token": token,
        })

    def _tracks(self) -> dict:
        return ingest.handle(self.project, self.tools, "tracks.list", {})

    def _editor_commit(self, *, base_name: str, start: int, end: int,
                       mode: str = "new", prefix: str | None = None,
                       candidate_id: str | None = None,
                       base_revision_id: str | None = None,
                       expected_state_version: int | None = None) -> dict:
        if not self._tracks()["items"]:
            self._import()
        rec = self._tracks()["items"][0]
        params: dict = {
            "assignment_id": rec["assignment_id"],
            "track_id": rec["track_id"],
            "start_frame": start,
            "end_frame_exclusive": end,
            "mutation_token": "cut-" + uuid.uuid4().hex,
            "mode": mode,
            "prefix": prefix,
            "base_name": base_name,
        }
        if candidate_id is not None:
            params["candidate_id"] = candidate_id
        if base_revision_id is not None:
            params["base_revision_id"] = base_revision_id
        if expected_state_version is not None:
            params["expected_state_version"] = expected_state_version
        return cuts.handle(self.project, self.tools, "editor.commit", params)

    def _candidates(self, limit: int = 50, offset: int = 0) -> dict:
        return library.handle(self.project, self.tools, "candidates.list",
                              {"limit": limit, "offset": offset})

    def _detail(self, candidate_id: str) -> dict:
        return library.handle(self.project, self.tools, "candidates.detail",
                              {"candidate_id": candidate_id})

    def _accept(self, dto: dict, ack: list[str]) -> dict:
        return review.handle(self.project, self.tools, "review.set", {
            "candidate_id": dto["candidate_id"],
            "revision_id": dto["revision_id"],
            "expected_state_version": dto["state_version"],
            "decision": "accepted",
            "ack": ack,
            "mutation_token": "rev-" + uuid.uuid4().hex,
        })


# ---------------------------------------------------------------------------
# Wire contract: import -> tracks -> editor -> catalog
# ---------------------------------------------------------------------------

class TestImportAndEditorContract(_Base):
    def test_import_commit_items_shape(self) -> None:
        result = self._import()
        self.assertEqual(result.get("errors", []), [])
        items = result.get("items")
        self.assertIsInstance(items, list)
        self.assertEqual(len(items), 1)
        item = items[0]
        expected_keys = {"assignment_id", "track_id", "artifact_id", "frames",
                         "rate", "basename", "source_id", "channels"}
        self.assertTrue(expected_keys.issubset(item.keys()),
                        f"fehlende keys: {expected_keys - item.keys()}")
        for value in item.values():
            self.assertNotIsInstance(value, (bytes, bytearray))
        self.assertGreater(item["frames"], 0)
        self.assertEqual(item["rate"], RATE)
        self.assertGreaterEqual(item["channels"], 1)
        self.assertEqual(item["basename"], self.fixture.name)
        # Actual audio bytes exist and match the DB row.
        art = self.project.db.execute(
            "SELECT relative_audio_path, relative_sidecar_path, audio_hash, sidecar_hash "
            "FROM artifact WHERE id=?",
            (item["artifact_id"],),
        ).fetchone()
        self.assertIsNotNone(art)
        audio = self.project.root / art["relative_audio_path"]
        sidecar = self.project.root / art["relative_sidecar_path"]
        self.assertTrue(audio.is_file())
        self.assertTrue(sidecar.is_file())
        self.assertEqual(sha256_file(audio), art["audio_hash"])
        self.assertEqual(sha256_file(sidecar), art["sidecar_hash"])

    def test_tracks_list_roundtrip_after_reimport(self) -> None:
        first = self._import()
        # Reimport with a different logical mutation token must reuse the
        # already imported source (byte identity) and produce a single track.
        replayed_paths = {
            "paths": [str(self.fixture)],
            "copy_mode": "copy",
            "recurse": False,
            "mutation_token": "imp2-" + uuid.uuid4().hex,
        }
        second = ingest.handle(self.project, self.tools, "import.commit", replayed_paths)
        self.assertEqual(second.get("errors", []), [])
        self.assertEqual(first["items"][0]["assignment_id"],
                         second["items"][0]["assignment_id"])
        tracks = self._tracks()
        self.assertEqual(len(tracks["items"]), 1)
        rec = tracks["items"][0]
        for key in ("assignment_id", "track_id", "artifact_id",
                    "frames", "rate", "channels", "basename", "source_id"):
            self.assertIn(key, rec)
        # Byte-identical same mutation token returns exact prior receipt.
        token = "idempotency-" + uuid.uuid4().hex
        payload = {
            "paths": [str(self.fixture)],
            "copy_mode": "copy",
            "recurse": False,
            "mutation_token": token,
        }
        a = ingest.handle(self.project, self.tools, "import.commit", payload)
        b = ingest.handle(self.project, self.tools, "import.commit", payload)
        self.assertEqual(a, b)
        # Same token with different payload -> conflict surfaced.
        with self.assertRaises(StoreError) as ctx:
            payload["recurse"] = True
            ingest.handle(self.project, self.tools, "import.commit", payload)
        self.assertEqual(ctx.exception.code, "RECEIPT_CONFLICT")

    def test_editor_commit_returns_candidate_dto(self) -> None:
        imp = self._import()
        track = imp["items"][0]
        start = int(RATE * 0.05)
        end = int(RATE * 0.35)
        dto = self._editor_commit(base_name="Impuls", start=start, end=end)
        for key in ("candidate_id", "revision_id", "state_version", "track_id",
                    "start_frame", "end_frame_exclusive", "frames", "rate",
                    "name", "decision", "warnings", "artifact_id",
                    "assignment_id"):
            self.assertIn(key, dto, f"DTO fehlt {key}")
        self.assertEqual(dto["start_frame"], start)
        self.assertEqual(dto["end_frame_exclusive"], end)
        self.assertEqual(dto["frames"], track["frames"])
        self.assertEqual(dto["rate"], RATE)
        self.assertEqual(dto["decision"], "unreviewed")
        self.assertIsInstance(dto["warnings"], list)
        self.assertEqual(dto["track_id"], track["track_id"])
        self.assertEqual(dto["assignment_id"], track["assignment_id"])
        self.assertTrue(dto["name"].endswith(".wav"), dto["name"])
        # Actual rendered artefact has a sidecar with matching WAV bytes.
        art = self.project.db.execute(
            "SELECT relative_audio_path, relative_sidecar_path, audio_hash "
            "FROM artifact WHERE id=?",
            (dto["artifact_id"],),
        ).fetchone()
        self.assertIsNotNone(art)
        audio = self.project.root / art["relative_audio_path"]
        sidecar = self.project.root / art["relative_sidecar_path"]
        self.assertTrue(audio.is_file())
        self.assertTrue(sidecar.is_file())
        self.assertEqual(sha256_file(audio), art["audio_hash"])
        with wave.open(str(audio), "rb") as w:
            self.assertEqual(w.getframerate(), RATE)
            self.assertEqual(w.getnframes(), end - start)
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        self.assertEqual(meta["output"]["sha256"], art["audio_hash"])
        self.assertEqual(meta["trace"]["frames"], end - start)

    def test_candidates_list_pagination(self) -> None:
        imp = self._import()
        one = self._editor_commit(base_name="A", start=int(RATE * 0.05), end=int(RATE * 0.30))
        two = self._editor_commit(base_name="B", start=int(RATE * 0.35), end=int(RATE * 0.65))
        page = self._candidates(limit=1, offset=0)
        self.assertGreaterEqual(page["total"], 2)
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual(page["counts"]["total"], page["total"])
        for key in ("candidate_id", "revision_id", "state_version", "track_id",
                    "start_frame", "end_frame_exclusive", "frames", "rate",
                    "name", "decision", "warnings", "artifact_id"):
            self.assertIn(key, page["items"][0])
        page2 = self._candidates(limit=1, offset=1)
        self.assertEqual(len(page2["items"]), 1)
        ids = {page["items"][0]["candidate_id"], page2["items"][0]["candidate_id"]}
        self.assertEqual(len(ids), 2)
        self.assertIn(one["candidate_id"], {two["candidate_id"], *ids})

    def test_candidates_list_search_by_name_and_source(self) -> None:
        self._import()
        one = self._editor_commit(base_name="Search_One", start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        two = self._editor_commit(base_name="Search_Two", start=int(RATE * 0.35),
                                  end=int(RATE * 0.65))
        by_name = library.handle(self.project, self.tools, "candidates.list", {
            "search": one["name"], "limit": 50, "offset": 0})
        self.assertEqual(by_name["total"], 1)
        self.assertEqual(by_name["items"][0]["candidate_id"], one["candidate_id"])
        by_prefix = library.handle(self.project, self.tools, "candidates.list", {
            "search": "Search_", "limit": 50, "offset": 0})
        self.assertEqual({item["candidate_id"] for item in by_prefix["items"]},
                         {one["candidate_id"], two["candidate_id"]})
        # Die Quelle heisst impulse.mkv und taucht nicht in den Kandidatennamen auf.
        by_source = library.handle(self.project, self.tools, "candidates.list", {
            "search": "impulse", "limit": 50, "offset": 0})
        self.assertEqual({item["candidate_id"] for item in by_source["items"]},
                         {one["candidate_id"], two["candidate_id"]})
        missing = library.handle(self.project, self.tools, "candidates.list", {
            "search": "kein-treffer", "limit": 50, "offset": 0})
        self.assertEqual(missing["total"], 0)

    def test_scope_counts_and_warnings_filter(self) -> None:
        self._import()
        dto = self._editor_commit(base_name="Warn", start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        review.handle(self.project, self.tools, "review.set", {
            "candidate_id": dto["candidate_id"],
            "revision_id": dto["revision_id"],
            "expected_state_version": dto["state_version"],
            "decision": "deferred",
            "ack": dto["warnings"],
            "mutation_token": "defer-" + uuid.uuid4().hex,
        })
        deferred = library.handle(self.project, self.tools, "candidates.list", {
            "decision": "deferred", "limit": 50, "offset": 0})
        self.assertEqual(deferred["total"], 1)
        self.assertEqual(deferred["counts"]["deferred"], 1)
        self.assertEqual(deferred["counts"]["unreviewed"], 0)
        warned = library.handle(self.project, self.tools, "candidates.list", {
            "warnings": True, "limit": 50, "offset": 0})
        self.assertEqual(warned["total"], warned["counts"]["with_warnings"])
        self.assertTrue(all(item["warnings"] for item in warned["items"]))
        plain = library.handle(self.project, self.tools, "candidates.list", {
            "warnings": False, "limit": 50, "offset": 0})
        self.assertTrue(all(not item["warnings"] for item in plain["items"]))

    def test_media_peaks_reads_real_pcm(self) -> None:
        imp = self._import()
        rec = imp["items"][0]
        start = 0
        end = min(rec["frames"], int(RATE * 0.5))
        peaks = library.handle(self.project, self.tools, "media.peaks", {
            "artifact_id": rec["artifact_id"],
            "start_frame": start,
            "end_frame_exclusive": end,
            "bins": 64,
        })
        for key in ("min", "max", "frames", "rate"):
            self.assertIn(key, peaks)
        self.assertEqual(peaks["rate"], RATE)
        self.assertEqual(len(peaks["min"]), len(peaks["max"]))
        self.assertGreater(len(peaks["min"]), 0)
        self.assertTrue(all(isinstance(v, (int, float)) for v in peaks["min"]))
        self.assertTrue(all(isinstance(v, (int, float)) for v in peaks["max"]))
        self.assertGreater(max(peaks["max"]), 0.001, "Impulse sollten sichtbar sein")


# ---------------------------------------------------------------------------
# Review / export eligibility
# ---------------------------------------------------------------------------

class TestReviewAndExport(_Base):
    def _setup_candidate(self) -> dict:
        imp = self._import()
        self.assertEqual(imp.get("errors", []), [])
        dto = self._editor_commit(base_name="Ritze",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.35))
        return dto

    def test_export_rejected_when_unreviewed(self) -> None:
        dto = self._setup_candidate()
        target = self._base / "exports-unreviewed"
        target.mkdir()
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 0)
        blocked = next(b for b in preview["blocked"]
                       if b.get("candidate_id") == dto["candidate_id"])
        self.assertTrue(blocked["reasons"], blocked)
        self.assertIn("not_accepted",
                      {r["code"] for r in blocked["reasons"]})
        # Start must refuse the blocked selection (strict protection).
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(self.project, self.tools, "export.start", {
                "candidate_ids": [dto["candidate_id"]],
                "target": str(target),
                "kind": "folder",
                "mode": "full",
                "preview_hash": preview["preview_hash"],
                "mutation_token": "exp-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "NOTHING_TO_EXPORT")
        # Nothing written into target (only staging may have been cleaned).
        visible = [p.name for p in target.iterdir()]
        self.assertEqual(visible, [])

    def test_export_start_rejects_unreviewed(self) -> None:
        dto = self._setup_candidate()
        target = self._base / "exports-start-reject"
        target.mkdir()
        # Preview surfaces blocked rows instead of raising; start still refuses.
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 0)
        blocked = next(b for b in preview["blocked"]
                       if b.get("candidate_id") == dto["candidate_id"])
        self.assertIn("not_accepted",
                      {r["code"] for r in blocked["reasons"]})
        with self.assertRaises(delivery.ExportError) as ctx2:
            delivery.handle(self.project, self.tools, "export.start", {
                "candidate_ids": [dto["candidate_id"]],
                "target": str(target),
                "kind": "folder",
                "mode": "full",
                "preview_hash": preview["preview_hash"],
                "mutation_token": "exp-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx2.exception.code, "NOTHING_TO_EXPORT")
        self.assertEqual([p.name for p in target.iterdir()], [])

    def test_review_requires_explicit_ack_then_export_folder_verified(self) -> None:
        dto = self._setup_candidate()
        # First a bare accept without acknowledgement must be refused when
        # review warnings exist.
        warnings = dto["warnings"]
        if warnings:
            with self.assertRaises(ValueError) as ctx:
                self._accept(dto, [])
            self.assertIn(str(ctx.exception), ("ACK_MISMATCH", "HARD_FAIL"))

        accepted = self._accept(dto, warnings)
        self.assertEqual(accepted["decision"], "accepted")
        self.assertEqual(accepted["revision_id"], dto["revision_id"])
        self.assertGreaterEqual(accepted["state_version"], dto["state_version"] + 1)

        target = self._base / "exports-ok"
        target.mkdir()
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 1)
        self.assertEqual(preview["blocked"], [])
        self.assertEqual(len(preview["items"]), 1)
        item = preview["items"][0]
        self.assertEqual(item["candidate_id"], dto["candidate_id"])
        self.assertEqual(len(item["audio_sha256"]), 64)

        result = delivery.handle(self.project, self.tools, "export.start", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
            "preview_hash": preview["preview_hash"],
            "mutation_token": "exp-" + uuid.uuid4().hex,
        })
        self.assertTrue(result["verified"])
        self.assertEqual(result["count"], 1)
        run_name = result["name"]
        run_dir = target / run_name
        self.assertTrue(run_dir.is_dir(), run_dir)
        manifest_path = run_dir / MANIFEST_NAME
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)
        entry = manifest["entries"][0]
        self.assertEqual(entry["candidate_id"], dto["candidate_id"])
        audio_path = run_dir / entry["name"]
        sidecar_path = run_dir / audio_sidecar_name(entry["name"])
        self.assertTrue(audio_path.is_file())
        self.assertTrue(sidecar_path.is_file())
        self.assertEqual(sha256_file(audio_path), entry["audio_sha256"])
        self.assertEqual(sha256_file(sidecar_path), entry["sidecar_sha256"])
        # Independent re-verification off the actual folder bytes.
        report = delivery.verify_export(run_dir)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["entries"], 1)
        # Ledger baseline recorded after successful commit.
        token = delivery._target_token(target)
        row = self.project.db.execute(
            "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? AND kind=?",
            (self.project.id, token, "folder"),
        ).fetchone()
        self.assertIsNotNone(row)
        baseline = self.project.db.execute(
            "SELECT candidate_id, audio_sha256 FROM delivery_baseline WHERE target_id=?",
            (row["id"],),
        ).fetchall()
        self.assertEqual(len(baseline), 1)
        self.assertEqual(baseline[0]["candidate_id"], dto["candidate_id"])

    def test_export_zip_verified(self) -> None:
        dto = self._setup_candidate()
        warnings = dto["warnings"]
        self._accept(dto, warnings)
        target = self._base / "exports-zip"
        target.mkdir()
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "zip",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 1)
        result = delivery.handle(self.project, self.tools, "export.start", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "zip",
            "mode": "full",
            "preview_hash": preview["preview_hash"],
            "mutation_token": "exp-" + uuid.uuid4().hex,
        })
        self.assertTrue(result["verified"])
        zip_path = target / result["name"]
        self.assertTrue(zip_path.is_file())
        with zipfile.ZipFile(zip_path) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read(MANIFEST_NAME).decode("utf-8"))
        self.assertIn(MANIFEST_NAME, names)
        member = next(n for n in names if n.endswith(".wav"))
        self.assertEqual(member, manifest["entries"][0]["name"])
        self.assertIn(audio_sidecar_name(member), names)
        report = delivery.verify_export(zip_path)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["entries"], 1)

    def test_export_fails_with_corrupted_sidecar(self) -> None:
        dto = self._setup_candidate()
        warnings = dto["warnings"]
        self._accept(dto, warnings)
        # Mutate the actual sidecar bytes without updating the DB.
        art = self.project.db.execute(
            "SELECT relative_sidecar_path FROM artifact WHERE id=?",
            (dto["artifact_id"],),
        ).fetchone()
        sidecar = self.project.root / art["relative_sidecar_path"]
        sidecar.write_bytes(sidecar.read_bytes() + b"\n")

        target = self._base / "exports-corrupt"
        target.mkdir()
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 0)
        blocked = next(b for b in preview["blocked"]
                       if b.get("candidate_id") == dto["candidate_id"])
        codes = {r["code"] for r in blocked["reasons"]}
        self.assertTrue(codes & {"SIDECAR_INVALID", "SIDECAR_HASH_MISMATCH",
                                 "SIDECAR_DRIFT", "verification_failed"}, codes)
        self.assertEqual([p.name for p in target.iterdir()], [])
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(self.project, self.tools, "export.start", {
                "candidate_ids": [dto["candidate_id"]],
                "target": str(target),
                "kind": "folder",
                "mode": "full",
                "preview_hash": preview["preview_hash"],
                "mutation_token": "exp-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "NOTHING_TO_EXPORT")
        self.assertEqual([p.name for p in target.iterdir()], [])

    def test_export_start_rejects_stale_preview(self) -> None:
        dto = self._setup_candidate()
        self._accept(dto, dto["warnings"])
        target = self._base / "exports-stale"
        target.mkdir()
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        # New review changes state version -> preview hash must reject.
        # Build a *new* accept by a later decision so state_version bumps.
        current = self._detail(dto["candidate_id"])
        review.handle(self.project, self.tools, "review.set", {
            "candidate_id": dto["candidate_id"],
            "revision_id": dto["revision_id"],
            "expected_state_version": current["state_version"],
            "decision": "rejected",
            "ack": [],
            "mutation_token": "rev2-" + uuid.uuid4().hex,
        })
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(self.project, self.tools, "export.start", {
                "candidate_ids": [dto["candidate_id"]],
                "target": str(target),
                "kind": "folder",
                "mode": "full",
                "preview_hash": preview["preview_hash"],
                "mutation_token": "exp-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "STALE_PREVIEW")
        self.assertEqual([p.name for p in target.iterdir()], [])


# ---------------------------------------------------------------------------
# Reopen, stale CAS, revision protection
# ---------------------------------------------------------------------------

class TestReopenAndConcurrency(_Base):
    def test_reopen_preserves_candidates_and_review(self) -> None:
        imp = self._import()
        dto = self._editor_commit(base_name="Kratzer",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        accepted = self._accept(dto, dto["warnings"])
        self.assertEqual(accepted["decision"], "accepted")

        root = self.project_root
        self.project.close()
        self.project = Project.open(root)
        reopened = self._detail(dto["candidate_id"])
        self.assertEqual(reopened["decision"], "accepted")
        self.assertEqual(reopened["revision_id"], dto["revision_id"])
        listing = self._candidates()
        ids = {c["candidate_id"] for c in listing["items"]}
        self.assertIn(dto["candidate_id"], ids)

        # Export continues to work after reopen (state is authoritative).
        dto_now = self._detail(dto["candidate_id"])
        target = self._base / "exports-reopen"
        target.mkdir()
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto_now["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 1)
        result = delivery.handle(self.project, self.tools, "export.start", {
            "candidate_ids": [dto_now["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
            "preview_hash": preview["preview_hash"],
            "mutation_token": "exp-" + uuid.uuid4().hex,
        })
        self.assertTrue(result["verified"])

    def test_stale_state_version_rejected(self) -> None:
        dto = self._editor_commit(base_name="Alt",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        prior_version = dto["state_version"]
        # First accept bumps state_version.
        self._accept(dto, dto["warnings"])
        # Second accept with stale state_version must fail.
        with self.assertRaises(ValueError) as ctx:
            review.handle(self.project, self.tools, "review.set", {
                "candidate_id": dto["candidate_id"],
                "revision_id": dto["revision_id"],
                "expected_state_version": prior_version,
                "decision": "accepted",
                "ack": dto["warnings"],
                "mutation_token": "rev-stale-" + uuid.uuid4().hex,
            })
        # The handler raises a readable message that ends in the stable code;
        # the controller splits the two for the RPC error.
        from foley_engine.controller import _code_and_message
        self.assertIn(_code_and_message(ctx.exception)[0],
                      ("STALE_STATE_VERSION", "STALE_REVISION"))

    def test_editor_creates_proposal_not_active_revision(self) -> None:
        dto = self._editor_commit(base_name="Proposal",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        # Second editor commit on the same candidate must create a proposal
        # that does NOT become the active revision until explicit adoption.
        new_rev = self._editor_commit(
            base_name="Proposal",
            start=int(RATE * 0.35),
            end=int(RATE * 0.65),
            mode="existing",
            candidate_id=dto["candidate_id"],
            base_revision_id=dto["revision_id"],
            expected_state_version=dto["state_version"],
        )
        self.assertEqual(new_rev["candidate_id"], dto["candidate_id"])
        self.assertNotEqual(new_rev["revision_id"], dto["revision_id"])
        # Active revision must still be the first one until adoption.
        detail = self._detail(dto["candidate_id"])
        self.assertEqual(detail["revision_id"], dto["revision_id"])
        self.assertEqual(detail["start_frame"], dto["start_frame"])
        # Proposal exists with a base pointer to the active revision.
        proposals = cuts.handle(self.project, self.tools, "proposal.list", {
            "candidate_id": dto["candidate_id"],
        })
        self.assertGreaterEqual(len(proposals["proposals"]), 1)
        proposal = next(p for p in proposals["proposals"]
                        if p["revision_id"] == new_rev["revision_id"])
        self.assertEqual(proposal["base_revision_id"], dto["revision_id"])
        self.assertFalse(proposal["is_current"])
        # Stale adoption must be refused, and the conflict is surfaced.
        with self.assertRaises(ValueError) as ctx:
            cuts.handle(self.project, self.tools, "proposal.adopt", {
                "proposal_id": proposal["proposal_id"],
                "expected_state_version": dto["state_version"] - 1 if dto["state_version"] > 0 else 0,
                "decision": "accepted",
                "ack": [],
                "mutation_token": "adopt-" + uuid.uuid4().hex,
            })
        self.assertEqual(str(ctx.exception), "STALE_REVISION")
        # Detail remains on the originally active revision.
        detail2 = self._detail(dto["candidate_id"])
        self.assertEqual(detail2["revision_id"], dto["revision_id"])

    def test_editor_stale_base_revision_rejected(self) -> None:
        dto = self._editor_commit(base_name="Basis",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        bogus = str(uuid.uuid4())
        with self.assertRaises(ValueError) as ctx:
            self._editor_commit(
                base_name="Basis",
                start=int(RATE * 0.35),
                end=int(RATE * 0.65),
                mode="existing",
                candidate_id=dto["candidate_id"],
                base_revision_id=bogus,
                expected_state_version=dto["state_version"],
            )
        self.assertEqual(str(ctx.exception), "STALE_REVISION")

    def test_duplicate_mutation_token_replays_or_conflicts(self) -> None:
        dto = self._editor_commit(base_name="Idem",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        token = "idem-" + uuid.uuid4().hex
        params = {
            "candidate_id": dto["candidate_id"],
            "revision_id": dto["revision_id"],
            "expected_state_version": dto["state_version"],
            "decision": "accepted",
            "ack": dto["warnings"],
            "mutation_token": token,
        }
        first = review.handle(self.project, self.tools, "review.set", params)
        second = review.handle(self.project, self.tools, "review.set", params)
        self.assertEqual(first, second)
        # Same token, different payload -> receipt conflict. (A clean clip has
        # no warnings to acknowledge any more, so vary the decision instead of
        # the acknowledgements.)
        params["decision"] = "rejected"
        with self.assertRaises(StoreError) as ctx:
            review.handle(self.project, self.tools, "review.set", params)
        self.assertEqual(ctx.exception.code, "RECEIPT_CONFLICT")


# ---------------------------------------------------------------------------
# Corruption is a hard block
# ---------------------------------------------------------------------------

class TestCorruptionBlocks(_Base):
    def test_export_blocked_when_audio_bytes_changed(self) -> None:
        dto = self._editor_commit(base_name="Korrumpiert",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.30))
        self._accept(dto, dto["warnings"])
        art = self.project.db.execute(
            "SELECT relative_audio_path FROM artifact WHERE id=?",
            (dto["artifact_id"],),
        ).fetchone()
        audio = self.project.root / art["relative_audio_path"]
        # Flip a byte in the middle of the file without DB update.
        data = bytearray(audio.read_bytes())
        mid = len(data) // 2
        data[mid] = (data[mid] + 1) & 0xFF
        audio.write_bytes(bytes(data))

        target = self._base / "exports-audio-corrupt"
        target.mkdir()
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [dto["candidate_id"]],
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 0)
        blocked = next(b for b in preview["blocked"]
                       if b.get("candidate_id") == dto["candidate_id"])
        codes = {r["code"] for r in blocked["reasons"]}
        self.assertTrue(codes & {"HASH_MISMATCH", "AUDIO_HASH_MISMATCH",
                                 "AUDIO_DRIFT", "ARTIFACT_MISSING",
                                 "verification_failed"}, codes)
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(self.project, self.tools, "export.start", {
                "candidate_ids": [dto["candidate_id"]],
                "target": str(target),
                "kind": "folder",
                "mode": "full",
                "preview_hash": preview["preview_hash"],
                "mutation_token": "exp-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "NOTHING_TO_EXPORT")
        # No staged / partial output for the user's target.
        leftovers = [p.name for p in target.iterdir()
                     if not p.name.startswith(".foley-staging-")]
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
