"""Echte Integrationstests für ``foley_engine.lib.media.decode``.

Erzeugt synthetische Kurz-Videos in MKV/MP4/MOV/WebM/AVI mittels FFmpeg,
dekodiert sie durch ``decode`` und prüft (a) Bytes, (b) Sidecar-Invarianten,
(c) unveränderte ``render_media``-Kompatibilität, (d) harte Fehlerfälle.

Tool-Pfade werden ausschließlich aus ``repo/.local/tools.json`` gelesen;
kein ``PATH``-Fallback. ``ffprobe_placeholder`` existiert nicht mehr, es
wird durchgängig ``ffprobe`` verwendet.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
ENGINE = REPO / "engine"
SRC = ENGINE / "foley_engine"
for p in (str(ENGINE), str(SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from foley_engine.lib import media  # noqa: E402
from foley_engine.lib import render_media  # noqa: E402
from foley_engine.lib import provenance_p1  # noqa: E402
from foley_engine.lib.contracts import sha256_file  # noqa: E402

RATE = 48000


def _load_tools() -> dict:
    """Lädt die gepinnten Tool-Pfade aus ``repo/.local/tools.json``.

    Das Format ist ``{"tools": {"ffmpeg": {"path": "...", "sha256": "..."},
    "ffprobe": {...}, ...}}``. Wir akzeptieren zusätzlich die flachere
    Legacy-Form ``{"ffmpeg": "..."}``; beide müssen alle Pfade auflösen.
    """
    path = REPO / ".local" / "tools.json"
    if not path.is_file():
        raise unittest.SkipTest(f"Tools-Datei fehlt: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise unittest.SkipTest(f"Tools-Datei unlesbar: {exc!r}")

    def _resolve(name: str) -> str | None:
        src = data.get("tools", data) if isinstance(data, dict) else {}
        entry = src.get(name) if isinstance(src, dict) else None
        if isinstance(entry, dict):
            entry = entry.get("path")
        if not isinstance(entry, str) or not entry:
            return None
        return entry

    ff = _resolve("ffmpeg")
    fp = _resolve("ffprobe")
    for label, value in (("ffmpeg", ff), ("ffprobe", fp)):
        if value is None or not Path(value).is_file():
            raise unittest.SkipTest(f"Tool fehlt in {path}: {label}")
    return {"ffmpeg": ff, "ffprobe": fp}


def make_audio(duration_s: float = 0.6, rate: int = RATE) -> np.ndarray:
    n = int(rate * duration_s)
    t = np.arange(n) / rate
    sig = np.zeros((n, 1), dtype=np.float32)
    for start in (0.1, 0.3, 0.5):
        s = int(start * rate)
        m = min(n - s, rate // 10)
        if m <= 0:
            continue
        env = np.sin(np.pi * np.arange(m) / m) ** 2
        sig[s: s + m, 0] += (0.4 * np.sin(2 * np.pi * 440 * t[s: s + m]) * env).astype(np.float32)
    return sig


def _run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, timeout=120, check=False, **kw)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed {cmd[:3]}: {proc.stderr.decode('utf-8', 'replace')[:2048]}"
        )
    return proc


def encode_fixture(ff: str, dest: Path, *, container: str, audio: np.ndarray, rate: int = RATE) -> None:
    """Erzeugt kurze Videos mit einer Audiospur."""
    wav = dest.with_suffix(".src.wav")
    import wave

    with wav.open("xb") as f, wave.open(f, "wb") as w:
        w.setnchannels(audio.shape[1])
        w.setsampwidth(2)
        w.setframerate(rate)
        q = np.clip(audio * 32767.0, -32768, 32767).astype("<i2")
        w.writeframes(q.tobytes())
    try:
        if container == "mkv":
            _run([ff, "-nostdin", "-v", "error", "-xerror", "-y",
                  "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
                  "-i", str(wav),
                  "-map", "0:v:0", "-map", "1:a:0",
                  "-c:v", "ffv1", "-c:a", "pcm_s16le", "-shortest",
                  str(dest)])
        elif container == "webm":
            _run([ff, "-nostdin", "-v", "error", "-xerror", "-y",
                  "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
                  "-i", str(wav),
                  "-map", "0:v:0", "-map", "1:a:0",
                  "-c:v", "libvpx", "-c:a", "libopus", "-shortest", "-b:v", "64k",
                  str(dest)])
        elif container == "mp4":
            _run([ff, "-nostdin", "-v", "error", "-xerror", "-y",
                  "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
                  "-i", str(wav),
                  "-map", "0:v:0", "-map", "1:a:0",
                  "-c:v", "libx264", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-shortest",
                  str(dest)])
        elif container == "mov":
            _run([ff, "-nostdin", "-v", "error", "-xerror", "-y",
                  "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
                  "-i", str(wav),
                  "-map", "0:v:0", "-map", "1:a:0",
                  "-c:v", "libx264", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-shortest",
                  str(dest)])
        elif container == "avi":
            _run([ff, "-nostdin", "-v", "error", "-xerror", "-y",
                  "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
                  "-i", str(wav),
                  "-map", "0:v:0", "-map", "1:a:0",
                  "-c:v", "rawvideo", "-c:a", "pcm_s16le", "-shortest",
                  str(dest)])
        else:
            raise ValueError(container)
    finally:
        wav.unlink(missing_ok=True)


class TestMediaDecode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools = _load_tools()
        cls.tmp = REPO / ".local" / "test-media"
        cls.tmp.mkdir(parents=True, exist_ok=True)
        cls._fixtures: dict[str, Path] = {}
        for ext in ("mkv", "mp4", "mov", "webm", "avi"):
            dest = cls.tmp / f"fixture.{ext}"
            if not dest.is_file():
                encode_fixture(
                    cls.tools["ffmpeg"], dest, container=ext, audio=make_audio()
                )
            cls._fixtures[ext] = dest

    def _fresh_out(self, base: str) -> Path:
        d = self.tmp / f"out-{base}-{uuid.uuid4().hex[:8]}"
        if d.exists():
            shutil.rmtree(d)
        return d

    def test_decode_mkv(self):
        self._decode_roundtrip("mkv")

    def test_decode_mp4(self):
        self._decode_roundtrip("mp4")

    def test_decode_mov(self):
        self._decode_roundtrip("mov")

    def test_decode_webm(self):
        self._decode_roundtrip("webm")

    def test_decode_avi(self):
        self._decode_roundtrip("avi")

    def _decode_roundtrip(self, ext: str):
        source = self._fixtures[ext]
        out = self._fresh_out(ext)
        source_id = str(uuid.uuid4())
        artifact_id = str(uuid.uuid4())
        result = media.decode(
            source, out, self.tools["ffmpeg"], self.tools["ffprobe"],
            source_id=source_id, artifact_id=artifact_id,
        )
        self.assertEqual(result["container"], "wav")
        self.assertEqual(result["codec"], "pcm_f32le")
        self.assertGreater(result["frames"], 0)
        self.assertIn(result["rate"], (22050, 32000, 44100, 48000))
        self.assertEqual(result["channels"], 1)
        sidecar = json.loads(result["sidecar"].read_text(encoding="utf-8"))
        self.assertEqual(sidecar["output"]["sha256"], sha256_file(result["audio"]))
        self.assertEqual(sidecar["output"]["sha256"], result["sha256"])
        self.assertEqual(sidecar["source"]["sha256"], sha256_file(source))
        self.assertEqual(sidecar["artifact_type"], "decoded_track")
        self.assertEqual(sidecar["artifact_id"], artifact_id)
        self.assertEqual(sidecar["track"]["frames"], result["frames"])
        self.assertEqual(sidecar["track"]["sample_rate"], result["rate"])
        self.assertEqual(sidecar["track"]["channels"], result["channels"])
        self.assertEqual(sidecar["interval"], {
            "start_frame": 0, "end_frame_exclusive": result["frames"]})

    def test_sidecar_passes_provenance_validator(self):
        source = self._fixtures["mkv"]
        out = self._fresh_out("validate")
        result = media.decode(
            source, out, self.tools["ffmpeg"], self.tools["ffprobe"],
            source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
        )
        from foley_engine.lib.provenance_p1 import load_schema, verify
        schema = load_schema(media.SCHEMA)
        observed, _ = media.inspect_pcm(
            self.tools["ffmpeg"], self.tools["ffprobe"], result["audio"]
        )
        meta = json.loads(result["sidecar"].read_text(encoding="utf-8"))
        report = verify(meta, schema, result["audio"], observed,
                        parents={}, source_path=source)
        self.assertEqual(report["audio"], "pass")
        self.assertEqual(report["schema"], "pass")
        self.assertEqual(report["source"], "pass")
        self.assertEqual(report["semantic"], "not_checked")

    def test_decode_render_media_compat(self):
        """Unverändertes ``render_media`` muss mit dem Sidecar arbeiten können."""
        source = self._fixtures["mkv"]
        out = self._fresh_out("render")
        result = media.decode(
            source, out, self.tools["ffmpeg"], self.tools["ffprobe"],
            source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
        )
        info, x, source_status = render_media.parent(
            result["audio"], result["sidecar"],
            self.tools["ffmpeg"], self.tools["ffprobe"],
            source=source,
        )
        self.assertEqual(source_status, "pass")
        self.assertEqual(info["audio_sha256"], result["sha256"])
        self.assertEqual(info["sample_rate"], result["rate"])
        self.assertEqual(info["channels"], result["channels"])
        self.assertEqual(info["frames"], result["frames"])
        self.assertEqual(info["source_sha256"], sha256_file(source))
        self.assertEqual(x.shape, (result["frames"], result["channels"]))
        recipe = {
            "container": "wav",
            "bits": 24,
            "rate": "native",
            "channels": "native",
            "dc_remove": False,
            "fade_in": 0,
            "fade_out": 0,
            "safe_pre": 0,
            "safe_tail": 0,
            "mode": "one_shot",
            "crossfade": 0,
            "peak_target_mdb": None,
        }
        render_out = self._fresh_out("render-out")
        materialised = render_media.materialize(
            result["audio"], result["sidecar"], render_out,
            "media_clip_v001.wav", 0, min(result["frames"], result["rate"]),
            recipe, self.tools["ffmpeg"], self.tools["ffprobe"],
            source=source,
        )
        self.assertEqual(materialised["output"]["codec"], "pcm_s24le")
        self.assertGreater(materialised["output"]["frames"], 0)
        self.assertEqual(materialised["parent"]["artifact_id"], result_artifact_id(result))

    # --- Fehlerfälle ---
    def test_missing_source(self):
        out = self._fresh_out("missing")
        with self.assertRaises(ValueError) as ctx:
            media.decode(
                self.tmp / "does-not-exist.mp4", out,
                self.tools["ffmpeg"], self.tools["ffprobe"],
                source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
            )
        self.assertIn(str(ctx.exception), {"SOURCE_MISSING", "UNSUPPORTED_SOURCE_FORMAT"})

    def test_preexisting_output(self):
        out = self._fresh_out("exists")
        out.mkdir()
        with self.assertRaises(FileExistsError):
            media.decode(
                self._fixtures["mkv"], out,
                self.tools["ffmpeg"], self.tools["ffprobe"],
                source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
            )

    def test_unsupported_extension(self):
        bad = self.tmp / f"bad-{uuid.uuid4().hex}.xyz"
        bad.write_bytes(b"not a video")
        with self.assertRaises(ValueError) as ctx:
            media.decode(
                bad, self._fresh_out("ext"),
                self.tools["ffmpeg"], self.tools["ffprobe"],
                source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
            )
        self.assertEqual(str(ctx.exception), "UNSUPPORTED_SOURCE_FORMAT")

    def test_invalid_uuids(self):
        with self.assertRaises(ValueError) as ctx:
            media.decode(
                self._fixtures["mkv"], self._fresh_out("uuid-1"),
                self.tools["ffmpeg"], self.tools["ffprobe"],
                source_id="not-a-uuid", artifact_id=str(uuid.uuid4()),
            )
        self.assertEqual(str(ctx.exception), "BAD_SOURCE_ID")
        with self.assertRaises(ValueError) as ctx2:
            media.decode(
                self._fixtures["mkv"], self._fresh_out("uuid-2"),
                self.tools["ffmpeg"], self.tools["ffprobe"],
                source_id=str(uuid.uuid4()), artifact_id="not-a-uuid",
            )
        self.assertEqual(str(ctx2.exception), "BAD_ARTIFACT_ID")

    def test_missing_audio_stream(self):
        ff = self.tools["ffmpeg"]
        video_only = self.tmp / f"videoonly-{uuid.uuid4().hex}.mp4"
        _run([ff, "-nostdin", "-v", "error", "-y",
              "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
              "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video_only)])
        with self.assertRaises(ValueError) as ctx:
            media.decode(
                video_only, self._fresh_out("videoonly"),
                ff, self.tools["ffprobe"],
                source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
            )
        self.assertEqual(str(ctx.exception), "NO_AUDIO")

    def test_ambiguous_stream_requires_index(self):
        ff = self.tools["ffmpeg"]
        multi = self.tmp / f"multi-{uuid.uuid4().hex}.mkv"
        a = self.tmp / f"a-{uuid.uuid4().hex}.wav"
        b = self.tmp / f"b-{uuid.uuid4().hex}.wav"
        for p, freq in ((a, 440.0), (b, 880.0)):
            n = int(RATE * 0.5)
            t = np.arange(n) / RATE
            sig = (0.3 * np.sin(2 * np.pi * freq * t)).astype("<f4")
            raw = sig.tobytes()
            _run([ff, "-nostdin", "-v", "error", "-y",
                  "-f", "f32le", "-ar", str(RATE), "-ac", "1",
                  "-i", "pipe:0",
                  "-c:a", "pcm_f32le", "-f", "wav", str(p)],
                 input=raw)
        _run([ff, "-nostdin", "-v", "error", "-y",
              "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1",
              "-i", str(a), "-i", str(b),
              "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0",
              "-c:v", "ffv1", "-c:a", "pcm_s16le",
              "-shortest", str(multi)])
        with self.assertRaises(ValueError) as ctx:
            media.decode(
                multi, self._fresh_out("multi"),
                ff, self.tools["ffprobe"],
                source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
            )
        self.assertEqual(str(ctx.exception), "AMBIGUOUS_AUDIO_STREAM")
        # Audio-Stream-Indizes sind absolute Container-Indizes.
        result = media.decode(
            multi, self._fresh_out("multi-index"),
            ff, self.tools["ffprobe"],
            source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
            stream_index=1,
        )
        self.assertEqual(result["stream_index"], 1)

    def test_corrupt_source_rejected(self):
        bad = self.tmp / f"corrupt-{uuid.uuid4().hex}.mp4"
        bad.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 4096)
        with self.assertRaises(ValueError):
            media.decode(
                bad, self._fresh_out("corrupt"),
                self.tools["ffmpeg"], self.tools["ffprobe"],
                source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
            )

    def test_source_changed_between_probe_and_decode(self):
        """Veränderte Quelldatei darf nie als alter Hash ausgegeben werden."""
        source = self.tmp / f"mut-{uuid.uuid4().hex}.mkv"
        shutil.copyfile(self._fixtures["mkv"], source)
        out = self._fresh_out("mut")

        original_verify = media._verify_source
        state = {"called": 0}

        def tampering_verify(p):
            info = original_verify(p)
            state["called"] += 1
            if state["called"] == 1:
                with source.open("ab") as fh:
                    fh.write(b"\x00" * 64)
            return info

        media._verify_source = tampering_verify
        try:
            try:
                result = media.decode(
                    source, out, self.tools["ffmpeg"], self.tools["ffprobe"],
                    source_id=str(uuid.uuid4()), artifact_id=str(uuid.uuid4()),
                )
            except ValueError:
                return
            # Erfolgreicher Decode muss den tatsächlichen aktuellen Hash
            # berichten — niemals den ursprünglichen.
            self.assertEqual(sha256_file(source), result["source_sha256"])
        finally:
            media._verify_source = original_verify


def result_artifact_id(result: dict) -> str:
    meta = json.loads(Path(result["sidecar"]).read_text(encoding="utf-8"))
    return meta["artifact_id"]


if __name__ == "__main__":
    unittest.main()
