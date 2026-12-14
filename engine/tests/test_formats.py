"""Format matrix tests: WAV/FLAC x 16/24 bit, native rate and resampled to 48 kHz.

Real pipeline only: real FFmpeg-produced source, real cuts (render_recipe ->
render_media -> WAV/FLAC encoder), real receipt replay, real review/export.
No mocks, no skips, no placeholder results.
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

import numpy as np
import pytest

from test_vertical import (  # reuse real helpers, not collected classes
    RATE,
    _load_tools,
    _make_impulse_mkv,
    _run,
)

import sys

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
ENGINE = REPO / "engine"
SRC = ENGINE / "foley_engine"
for _p in (str(ENGINE), str(SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from foley_engine.store import Project  # noqa: E402
from foley_engine import ingest, cuts, delivery, review  # noqa: E402
from foley_engine.lib import dsp  # noqa: E402
from foley_engine.lib.contracts import sha256_file  # noqa: E402

SOURCE_RATE = 44100


# ---------------------------------------------------------------------------
# Fixture helpers
# ---------------------------------------------------------------------------

def _impulse_stereo(duration_s: float = 1.2, rate: int = SOURCE_RATE) -> np.ndarray:
    """44.1 kHz stereo impulse sequence with silence between bursts."""
    n = int(rate * duration_s)
    x = np.zeros((n, 2), dtype=np.float32)
    for start_s in (0.10, 0.40, 0.70, 0.95):
        s = int(start_s * rate)
        length = rate // 60
        if s + length > n:
            length = n - s
        env = np.exp(-np.linspace(0.0, 6.0, length, dtype=np.float64)).astype(np.float32)
        burst = (0.7 * env * np.sin(2 * np.pi * 950.0 * np.arange(length) / rate)).astype(np.float32)
        x[s:s + length, 0] += burst
        x[s:s + length, 1] += (0.6 * burst).astype(np.float32)
    return x


def _make_stereo_mkv(ffmpeg: str, dest: Path) -> Path:
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    wav = dest.with_suffix(".src.wav")
    audio = _impulse_stereo()
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SOURCE_RATE)
        w.writeframes(np.clip(audio * 32767.0, -32768, 32767).astype("<i2").tobytes())
    try:
        _run([ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y",
              "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1.2",
              "-i", str(wav),
              "-map", "0:v:0", "-map", "1:a:0",
              "-c:v", "ffv1", "-c:a", "pcm_s16le", "-shortest",
              str(dest)])
    finally:
        wav.unlink(missing_ok=True)
    return dest


def _decode_pcm(cmd: list[str]) -> bytes:
    proc = subprocess.run(cmd, capture_output=True, timeout=120, check=False)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[:2048])
    return proc.stdout


def _packed_pcm(path: Path, ffmpeg: str, bits: int, channels: int, frames: int) -> bytes:
    """Decode the published file back to right-aligned packed PCM bytes."""
    raw = _decode_pcm([ffmpeg, "-nostdin", "-v", "error", "-xerror",
                       "-protocol_whitelist", "file",
                       "-i", str(path), "-map", "0:a:0",
                       "-f", "s%dle" % bits, "pipe:1"])
    if len(raw) != frames * channels * (bits // 8):
        raise AssertionError("PCM decode length mismatch")
    return raw


# ---------------------------------------------------------------------------
# Session fixture
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def fmt_env():
    tools = _load_tools()
    tmp = REPO / ".local" / "test-formats"
    tmp.mkdir(parents=True, exist_ok=True)
    fixture = _make_stereo_mkv(tools["ffmpeg"], tmp / "stereo-441.mkv")
    return {"tools": tools, "fixture": fixture}


@pytest.fixture()
def fmt_project(fmt_env):
    base = Path(tempfile.mkdtemp(prefix="foley-formats-"))
    root = base / ("proj-" + uuid.uuid4().hex[:10])
    root.mkdir()
    project = Project.create(root, name="Formate")
    try:
        yield project, base
    finally:
        try:
            if not getattr(project, "_closed", False):
                project.close()
        finally:
            shutil.rmtree(base, ignore_errors=True)


# ---------------------------------------------------------------------------
# Matrix
# ---------------------------------------------------------------------------

CASES = [
    pytest.param("wav", 16, "native", id="wav16-native"),
    pytest.param("flac", 16, "native", id="flac16-native"),
    pytest.param("wav", 24, "48000", id="wav24-resample"),
    pytest.param("flac", 24, "48000", id="flac24-resample"),
]


@pytest.mark.parametrize("container,bits,rate", CASES)
def test_format_matrix_real_roundtrip_and_export(fmt_env, fmt_project,
                                                  container, bits, rate):
    tools = fmt_env["tools"]
    fixture = fmt_env["fixture"]
    project, base = fmt_project

    imp = ingest.handle(project, tools, "import.commit", {
        "paths": [str(fixture)],
        "copy_mode": "copy",
        "recurse": False,
        "mutation_token": "imp-" + uuid.uuid4().hex,
    })
    assert imp.get("errors", []) == []
    track = imp["items"][0]
    assert track["rate"] == SOURCE_RATE
    assert track["channels"] == 2

    start = int(SOURCE_RATE * 0.05)
    end = int(SOURCE_RATE * 0.35)

    dto = cuts.handle(project, tools, "editor.commit", {
        "assignment_id": track["assignment_id"],
        "track_id": track["track_id"],
        "start_frame": start,
        "end_frame_exclusive": end,
        "mutation_token": "cut-" + uuid.uuid4().hex,
        "mode": "new",
        "base_name": "Impuls",
        "recipe": {"container": container, "bits": bits, "rate": rate},
    })
    assert dto["decision"] == "unreviewed"
    assert dto["name"].endswith("." + container), dto["name"]
    assert dto["rate"] == SOURCE_RATE  # native track rate in the DTO

    # --- actual rendered artefact -----------------------------------------
    art = project.db.execute(
        "SELECT relative_audio_path, relative_sidecar_path, audio_hash, sidecar_hash "
        "FROM artifact WHERE id=?", (dto["artifact_id"],)).fetchone()
    assert art is not None
    audio = project.root / art["relative_audio_path"]
    sidecar = project.root / art["relative_sidecar_path"]
    assert audio.is_file() and sidecar.is_file()
    assert sha256_file(audio) == art["audio_hash"]
    assert sha256_file(sidecar) == art["sidecar_hash"]

    receipt = json.loads(sidecar.read_text(encoding="utf-8"))
    assert receipt["schema_version"] == "format-reference-v1"

    expected_rate = SOURCE_RATE if rate == "native" else 48000
    trace = receipt["trace"]
    output = receipt["output"]
    assert trace["sample_rate"] == expected_rate
    assert trace["channels"] == 2
    assert output["container"] == container
    assert output["bits"] == bits
    assert output["sample_rate"] == expected_rate
    assert output["channels"] == 2
    assert trace["frames"] == output["frames"]
    assert output["frames"] > 0
    if rate == "native":
        assert output["frames"] == end - start
    else:
        # Rational polyphase resampling: ceil-length independent of container.
        assert output["frames"] == int(np.ceil((end - start) * 48000 / SOURCE_RATE))

    # --- independent decoded-PCM identity ---------------------------------
    raw = _packed_pcm(audio, tools["ffmpeg"], bits, 2, output["frames"])
    import hashlib
    pcm_sha = hashlib.sha256(raw).hexdigest()
    assert pcm_sha == trace["pcm_sha256"], "PCM-Hash Receipt vs. tatsaechliche Bytes"
    assert output["sha256"] == art["audio_hash"]
    assert pcm_sha != output["sha256"], "Container- und PCM-Hash nie verwechseln"
    if container == "wav":
        with wave.open(str(audio), "rb") as w:
            assert w.getframerate() == expected_rate
            assert w.getnchannels() == 2
            assert w.getsampwidth() == bits // 8
            assert w.getnframes() == output["frames"]
    else:
        with audio.open("rb") as fh:
            assert fh.read(4) == b"fLaC"

    # --- shadow acceptance then actual folder export -----------------------
    accepted = review.handle(project, tools, "review.set", {
        "candidate_id": dto["candidate_id"],
        "revision_id": dto["revision_id"],
        "expected_state_version": dto["state_version"],
        "decision": "accepted",
        "ack": dto["warnings"],
        "mutation_token": "rev-" + uuid.uuid4().hex,
    })
    assert accepted["decision"] == "accepted"

    target = base / ("export-" + container + str(bits))
    target.mkdir()
    preview = delivery.handle(project, tools, "export.preview", {
        "candidate_ids": [dto["candidate_id"]],
        "target": str(target),
        "kind": "folder",
        "mode": "full",
    })
    assert preview["count"] == 1, preview.get("blocked")
    assert preview["blocked"] == []
    result = delivery.handle(project, tools, "export.start", {
        "candidate_ids": [dto["candidate_id"]],
        "target": str(target),
        "kind": "folder",
        "mode": "full",
        "preview_hash": preview["preview_hash"],
        "mutation_token": "exp-" + uuid.uuid4().hex,
    })
    assert result["verified"] is True
    run_dir = target / result["name"]
    exported = run_dir / dto["name"]
    assert exported.is_file()
    assert sha256_file(exported) == art["audio_hash"]
    report = delivery.verify_export(run_dir)
    assert report["status"] == "ok"
    assert report["entries"] == 1
    # Export copy decodes to identical PCM bytes.
    exported_raw = _packed_pcm(exported, tools["ffmpeg"], bits, 2, output["frames"])
    assert hashlib.sha256(exported_raw).hexdigest() == pcm_sha
