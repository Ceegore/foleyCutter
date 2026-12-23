"""Fokussierte Tests fuer extras.py und loops.py (P5c/P8/P9a/P10a)."""

from __future__ import annotations

import json
import struct
import unittest
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import jsonschema

from foley_engine import cuts, extras, loops
from foley_engine.store import Project


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_project(tmp: Path) -> Project:
    root = tmp / "proj"
    root.mkdir()
    return Project.create(root, name="extras-test")


def _write_wav_mono24(path: Path, rate: int, data: np.ndarray) -> None:
    samples = np.clip(data, -1.0, 1.0)
    ints = np.round(samples * (2 ** 23 - 1)).astype(np.int32)
    raw = bytearray()
    for v in ints:
        iv = int(v)
        if iv < 0:
            iv += 1 << 24
        raw.extend((iv & 0xFF, (iv >> 8) & 0xFF, (iv >> 16) & 0xFF))
    channels = 1
    bits = 24
    block = channels * bits // 8
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate * block, block, bits)
    data_bytes = bytes(raw)
    riff = b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(data_bytes)) + b"WAVE"
    body = b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data_bytes)) + data_bytes
    path.write_bytes(riff + body)


def _load_tools() -> dict:
    repo = Path(__file__).resolve().parents[2]
    path = repo / ".local" / "tools.json"
    if not path.is_file():
        raise unittest.SkipTest(f"Tools-Datei fehlt: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise unittest.SkipTest(f"Tools-Datei unlesbar: {exc!r}")
    src = data.get("tools", data) if isinstance(data, dict) else {}
    out: dict[str, str] = {}
    for name in ("ffmpeg", "ffprobe"):
        entry = src.get(name) if isinstance(src, dict) else None
        if isinstance(entry, dict):
            entry = entry.get("path")
        if not isinstance(entry, str) or not entry or not Path(entry).is_file():
            raise unittest.SkipTest(f"Tool fehlt in {path}: {name}")
        out[name] = entry
    return out


def _seed_track(p: Project, rate: int, x: np.ndarray, basename: str = "loop.wav") -> dict:
    """Erzeugt Source/Track/Assignment + veroeffentlichtes Track-Artefakt."""
    conn = p.db
    source_id = str(uuid.uuid4())
    track_id = str(uuid.uuid4())
    assignment_id = str(uuid.uuid4())
    artifact_id = str(uuid.uuid4())
    x = x.reshape(-1, 1) if x.ndim == 1 else x
    frames = x.shape[0]
    sha = "0" * 64
    tools = _load_tools()
    now = p.db.execute("SELECT datetime('now') AS t").fetchone()["t"]
    source_id = str(uuid.uuid4())
    track_id = str(uuid.uuid4())
    assignment_id = str(uuid.uuid4())
    artifact_id = str(uuid.uuid4())
    work = Path(p.root) / "scratch" / "seed" / uuid.uuid4().hex
    work.mkdir(parents=True)
    wav = work / "seed.wav"
    _write_wav_mono24(wav, rate, x[:, 0])
    mkv = work / "seed.mkv"
    ex = [tools["ffmpeg"], "-nostdin", "-v", "error", "-xerror", "-y",
          "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
          "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
          "-c:v", "ffv1", "-c:a", "pcm_s24le", "-shortest", str(mkv)]
    proc = __import__("subprocess").run(ex, capture_output=True, timeout=120, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:2048])
    from foley_engine.lib import media
    out_dir = work / "decode"
    decoded = media.decode(
        mkv, out_dir, tools["ffmpeg"], tools["ffprobe"],
        source_id=source_id, artifact_id=artifact_id,
    )
    frames = int(decoded["frames"])
    with p.transaction() as c:
        c.execute(
            "INSERT INTO source(id,project_id,sha256,original_basename,mode,local_ref,"
            "size_bytes,import_order,status,probe_json,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (source_id, p.id, sha, basename, "copy", None, frames * 3, 0, "probed",
             None, now),
        )
        c.execute(
            "INSERT INTO assignment(id,project_id,source_id,source_alias_id,request_id,"
            "stream_index,logical_key,override_json,order_index,state_version,"
            "exception_code,created_at) VALUES(?,?,?,NULL,NULL,0,?,NULL,0,0,NULL,?)",
            (assignment_id, p.id, source_id, "asg-" + source_id, now),
        )
        c.execute(
            "INSERT INTO track(id,source_id,parent_track_id,artifact_id,sample_rate,"
            "channel_count,channel_layout,frame_count,stream_index,axis_mapping_json,"
            "created_at) VALUES(?,?,NULL,?,?,?,?,?,?,NULL,?)",
            (track_id, source_id, artifact_id, int(decoded["rate"]),
             int(decoded["channels"]), None, frames, 0, now),
        )
        rel_audio = f"artifacts/{artifact_id}/" + Path(decoded["audio"]).name
        audio_path = Path(p.root) / rel_audio
        audio_path.parent.mkdir(parents=True)
        __import__("shutil").copyfile(decoded["audio"], audio_path)
        rel_sidecar = f"artifacts/{artifact_id}/" + Path(decoded["sidecar"]).name
        sidecar_path = Path(p.root) / rel_sidecar
        __import__("shutil").copyfile(decoded["sidecar"], sidecar_path)
        import hashlib
        audio_sha = hashlib.sha256(audio_path.read_bytes()).hexdigest()
        side_sha = hashlib.sha256(sidecar_path.read_bytes()).hexdigest()
        c.execute(
            "INSERT INTO artifact(id,owner_type,owner_id,artifact_role,"
            "format_fingerprint,relative_audio_path,relative_sidecar_path,"
            "audio_hash,sidecar_hash,size_bytes,tech_json,state,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,'published',?)",
            (artifact_id, "track", track_id, "pcm_master", "0" * 64,
             rel_audio, rel_sidecar,
             audio_sha, side_sha, audio_path.stat().st_size,
             json.dumps({"track_id": track_id}), now),
        )
    return {"source_id": source_id, "track_id": track_id,
            "assignment_id": assignment_id, "artifact_id": artifact_id,
            "rate": int(decoded["rate"]), "frames": frames}


def _stationary_signal(rate: int, seconds: float, freq: float = 220.0) -> np.ndarray:
    n = int(rate * seconds)
    t = np.arange(n) / rate
    return (0.3 * np.sin(2 * np.pi * freq * t)).astype(np.float64)


# ---------------------------------------------------------------------------
# Settings/Keymap
# ---------------------------------------------------------------------------

class SettingsTests(unittest.TestCase):
    def test_set_get_roundtrip(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                token = "tok-" + uuid.uuid4().hex
                out = extras.handle(p, {}, "settings.set", {
                    "scope": "app",
                    "entries": [{"key": "playback.restart_on_second_click", "value": True},
                                {"key": "seq.interval_ms", "value": 250}],
                    "mutation_token": token,
                })
                self.assertEqual(out["updated"],
                                 ["playback.restart_on_second_click", "seq.interval_ms"])
                got = extras.handle(p, {}, "settings.get", {"scope": "app"})
                self.assertEqual(got["values"]["playback.restart_on_second_click"], True)
                self.assertEqual(got["values"]["seq.interval_ms"], 250)
                # Idempotenter Replay mit gleichem Token.
                again = extras.handle(p, {}, "settings.set", {
                    "scope": "app",
                    "entries": [{"key": "playback.restart_on_second_click", "value": True},
                                {"key": "seq.interval_ms", "value": 250}],
                    "mutation_token": token,
                })
                self.assertEqual(again["updated"], out["updated"])
                # Gleicher Token/anderer Payload = Konflikt.
                with self.assertRaises(ValueError) as ctx:
                    p.mutate("settings.set", token,
                             {"scope": "app", "entries": [{"key": "x", "value": 1}]},
                             lambda: {"updated": ["x"]})
                self.assertEqual(getattr(ctx.exception, "code", None),
                                 "RECEIPT_CONFLICT")
            finally:
                p.close()

    def test_bad_entries_rejected(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                with self.assertRaises(ValueError):
                    extras.handle(p, {}, "settings.set", {
                        "scope": "app",
                        "entries": [{"key": "a", "value": 1}, {"key": "a", "value": 2}],
                        "mutation_token": "t1",
                    })
                with self.assertRaises(ValueError):
                    extras.handle(p, {}, "settings.get", {"scope": "BAD SCOPE"})
            finally:
                p.close()


class KeymapTests(unittest.TestCase):
    def test_defaults_and_conflicts(self) -> None:
        bindings = [
            {"context": "global", "code": "Space", "modifiers": [], "action": "play_pause"},
            {"context": "review", "code": "KeyA", "modifiers": [], "action": "accept"},
            {"context": "review", "code": "KeyD", "modifiers": [], "action": "reject"},
        ]
        out = extras.validate_keymap(bindings)
        self.assertEqual(out[0]["key"], "Space")
        # Konflikt in gleichem Kontext.
        dup = bindings + [
            {"context": "review", "code": "KeyA", "modifiers": [], "action": "reject"},
        ]
        with self.assertRaises(ValueError) as exc:
            extras.validate_keymap(dup)
        self.assertEqual(str(exc.exception), "SHORTCUT_CONFLICT")
        # OS-reserviert.
        with self.assertRaises(ValueError) as exc:
            extras.validate_keymap([
                {"context": "global", "code": "KeyP", "modifiers": ["Ctrl"],
                 "action": "play_pause"},
            ])
        self.assertEqual(str(exc.exception), "RESERVED_SHORTCUT")

    def test_handler_returns_code(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                ok = extras.handle(p, {}, "keymap.validate", {"bindings": [
                    {"context": "global", "code": "Space", "modifiers": [],
                     "action": "play_pause"},
                ]})
                self.assertTrue(ok["valid"])
                bad = extras.handle(p, {}, "keymap.validate", {"bindings": [
                    {"context": "global", "code": "Space", "modifiers": [],
                     "action": "not_an_action"},
                ]})
                self.assertFalse(bad["valid"])
                self.assertEqual(bad["code"], "BAD_BINDING")
            finally:
                p.close()


# ---------------------------------------------------------------------------
# Separator / Kalibrierung
# ---------------------------------------------------------------------------

class SeparatorTests(unittest.TestCase):
    def test_status_not_available_without_registry(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                out = extras.handle(p, {}, "separator.status", {})
                self.assertFalse(out["available"])
                self.assertEqual(out["state"], "not_available")
                self.assertEqual(out["reason"], "NO_APPROVED_MODEL_REGISTRY_ENTRY")
                self.assertEqual(out["registry_entries"], [])
            finally:
                p.close()

    def test_run_denied(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                with self.assertRaises(ValueError) as ctx:
                    extras.handle(p, {}, "separator.run", {
                        "model_id": "demucs",
                        "input_track_id": str(uuid.uuid4()),
                        "mutation_token": "s1",
                    })
                self.assertEqual(ctx.exception.code, "SEPARATOR_MODEL_NOT_AVAILABLE")
                self.assertIn("Quellentrennung", str(ctx.exception))
                with self.assertRaises(ValueError):
                    extras.handle(p, {}, "separator.cancel",
                                  {"job_id": "j1", "mutation_token": "s2"})
            finally:
                p.close()


class CalibrationStatusTests(unittest.TestCase):
    def test_no_calibration_is_review_first(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                out = extras.handle(p, {}, "calibration.status", {})
                self.assertEqual(out["state"], "not_available")
                self.assertTrue(out["review_first"])
                self.assertFalse(out["auto_export"])
                self.assertIsNone(out["certificate"])
            finally:
                p.close()

    def test_db_flag_alone_not_enough(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                with p.transaction() as c:
                    c.execute(
                        "INSERT INTO calibration(id,profile_hash,engine_hash,"
                        "corpus_hash,report_json,valid,created_at) "
                        "VALUES(?,?,?,?,?,?,datetime('now'))",
                        (str(uuid.uuid4()), "a" * 64, "b" * 64, "c" * 64,
                         "{}", 1),
                    )
                out = extras.handle(p, {}, "calibration.status",
                                    {"profile_hash": "a" * 64})
                self.assertEqual(out["state"], "review_first")
                self.assertFalse(out["auto_export"])
                self.assertEqual(out["reason"], "G2_CERTIFICATE_NOT_BOUND")
                self.assertTrue(out["certificate"]["valid"])
            finally:
                p.close()


# ---------------------------------------------------------------------------
# Loop-Mathematik
# ---------------------------------------------------------------------------

class LoopMathTests(unittest.TestCase):
    def test_contract_example_1000_100(self) -> None:
        rng = np.random.default_rng(7)
        x = rng.standard_normal((1000, 1))
        y, meta = loops._crossfade(x, 100)
        self.assertEqual(meta["output_frames"], 900)
        self.assertEqual(y.shape[0], 900)
        head = x[100:900]
        w = np.linspace(0.0, 1.0, 100).reshape(-1, 1)
        blend = (1 - w) * x[900:1000] + w * x[:100]
        np.testing.assert_allclose(y[:800], head)
        # Leistungskompensiert: bei unkorreliertem Material faellt der Pegel
        # an der Naht sonst um bis zu 3 dB.
        gain = np.sqrt((1 - w) ** 2 + w ** 2 + 2 * w * (1 - w) * meta["correlation"])
        np.testing.assert_allclose(y[800:], blend / gain)

    def test_L_one_rejected(self) -> None:
        x = np.zeros((1000, 1))
        with self.assertRaises(ValueError) as ctx:
            loops._crossfade(x, 1)
        self.assertEqual(str(ctx.exception), "BAD_CROSSFADE")

    def test_L_zero_passthrough(self) -> None:
        x = np.arange(50, dtype=np.float64).reshape(-1, 1)
        y, meta = loops._crossfade(x, 0)
        self.assertEqual(meta["output_frames"], 50)
        np.testing.assert_array_equal(y, x)

    def test_seam_metrics_on_smooth_sine(self) -> None:
        x = np.sin(np.linspace(0, 2 * np.pi, 64, endpoint=False)).reshape(-1, 1)
        m = loops._seam_metrics(x)
        self.assertGreaterEqual(m["wrap_jump_peak"], 0.0)
        self.assertLess(m["internal_step_peak"], 0.5)


# ---------------------------------------------------------------------------
# Loop.render ueber cuts.cut
# ---------------------------------------------------------------------------

class LoopRenderTests(unittest.TestCase):
    def test_propose_and_render_preserves_original(self) -> None:
        tools = _load_tools()
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                rate = 48000
                x = _stationary_signal(rate, 1.0)
                ids = _seed_track(p, rate, x)
                propose = loops.handle(p, {}, "loop.propose", {
                    "artifact_id": ids["artifact_id"],
                    "crossfade_frames": 256,
                })
                self.assertEqual(propose["warning_count"] if "warning_count" in propose else
                                 len(propose["warnings"]), len(propose["warnings"]))
                self.assertEqual(propose["crossfade"]["crossfade_frames"], 256)
                self.assertGreaterEqual(propose["crossfade"]["input_frames"],
                                        2 * 256)
                # Original-Track passt unveraendert.
                row = p.db.execute(
                    "SELECT frame_count FROM track WHERE id=?", (ids["track_id"],),
                ).fetchone()
                self.assertEqual(int(row["frame_count"]), x.shape[0])
                # Render (Crossfade 0: unveraenderter Slice; Loop-Mode ohne Fades).
                dto = loops.handle(p, tools, "loop.render", {
                    "assignment_id": ids["assignment_id"],
                    "track_id": ids["track_id"],
                    "start_frame": 0,
                    "end_frame_exclusive": x.shape[0] // 2,
                    "crossfade_frames": 0,
                    "base_name": "loop",
                    "mutation_token": "loop-render-1",
                })
                # loop.render liefert exakt das gemeinsame Kandidaten-DTO.
                self.assertNotIn("loop", dto)
                self.assertNotIn("crossfade_frames", dto)
                self.assertNotIn("origin", dto)
                self.assertEqual(dto["decision"], "unreviewed")
                self.assertIn("artifact_id", dto)
                schema = json.loads(
                    (Path(__file__).resolve().parents[1] / "contracts" /
                     "_shared" / "candidate.dto.json").read_text(encoding="utf-8"))
                errors = list(jsonschema.Draft202012Validator(schema).iter_errors(dto))
                self.assertEqual(errors, [])
                # Original-Artefakt weiterhin veroeffentlicht.
                art = p.db.execute(
                    "SELECT state FROM artifact WHERE id=?", (ids["artifact_id"],),
                ).fetchone()
                self.assertEqual(art["state"], "published")
            finally:
                p.close()

    def test_propose_large_crossfade_gets_valid_window(self) -> None:
        """UI-Default 25 ms (1200 Frames bei 48 kHz) muss einen Vorschlag liefern."""
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                rate = 48000
                x = _stationary_signal(rate, 1.0)
                ids = _seed_track(p, rate, x)
                propose = loops.handle(p, {}, "loop.propose", {
                    "artifact_id": ids["artifact_id"],
                    "crossfade_frames": 1200,
                })
                self.assertEqual(propose["crossfade"]["crossfade_frames"], 1200)
                self.assertGreater(propose["crossfade"]["input_frames"], 2 * 1200)
                self.assertEqual(propose["crossfade"]["output_frames"],
                                 propose["crossfade"]["input_frames"] - 1200)
                self.assertIn("LOOP_SEAM_REVIEW", propose["warnings"])
            finally:
                p.close()

    def test_render_rejects_crossfade_too_large(self) -> None:
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                rate = 48000
                x = _stationary_signal(rate, 0.1)
                ids = _seed_track(p, rate, x)
                with self.assertRaises(ValueError) as ctx:
                    loops.handle(p, {}, "loop.render", {
                        "assignment_id": ids["assignment_id"],
                        "track_id": ids["track_id"],
                        "start_frame": 0,
                        "end_frame_exclusive": x.shape[0],
                        # N ~ 4800; 3000 >= N/2 -> BAD_CROSSFADE
                        "crossfade_frames": 3000,
                        "base_name": "loop",
                        "mutation_token": "loop-render-2",
                    })
                self.assertEqual(str(ctx.exception), "BAD_CROSSFADE")
            finally:
                p.close()

    def test_render_accepts_odd_length_at_half_minus_one(self) -> None:
        tools = _load_tools()
        with TemporaryDirectory() as td:
            p = _make_project(Path(td))
            try:
                rate = 48000
                x = _stationary_signal(rate, 1.0)
                ids = _seed_track(p, rate, x)
                # N=4801, L=2400: 2*L < N ist erfuellt, L < floor(N/2) nicht.
                dto = loops.handle(p, tools, "loop.render", {
                    "assignment_id": ids["assignment_id"],
                    "track_id": ids["track_id"],
                    "start_frame": 0,
                    "end_frame_exclusive": 4801,
                    "crossfade_frames": 2400,
                    "base_name": "odd",
                    "mutation_token": "loop-render-odd",
                })
                self.assertEqual(dto["decision"], "unreviewed")
                self.assertEqual(dto["end_frame_exclusive"] - dto["start_frame"], 4801)
            finally:
                p.close()


if __name__ == "__main__":
    unittest.main()
