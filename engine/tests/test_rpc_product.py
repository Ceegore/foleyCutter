"""Produktnaher RPC-Transport-Test: echter Controller als Subprozess ueber stdio.

Startet ``python -m foley_engine controller --stdio`` in ``cwd=engine`` und
spricht ausschliesslich JSON Lines ueber stdin/stdout. Es werden keine
internen Module importiert; getestet wird die reale Aussenflaeche:

* ``hello`` und ``project.create`` mit anschliessendem ``get_state``
* Fehler bei zusaetzlichen Feldern (``additionalProperties:false``)
* ``import.preview``/``import.commit`` auf synthetischem Impuls-MKV
* ``tracks.list``, ``editor.commit``, ``candidates.list``
* ``media.info``/``media.peaks`` auf dem gerenderten Artefakt
* ``review.set`` mit Ack, ``export.preview``/``export.start`` (Ordner)
* ``project.close`` + ``project.open`` desselben Projekts

Kein Mock, kein zweiter Codepfad, kein Netz. Fehler werden mit dem
vollstaendigen RPC-Antworterahmen gemeldet, damit Fehlschlaege diagnostizierbar
bleiben. Der Subprozess wird in jedem Fall beendet und gewartet.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import uuid
import wave
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve()
ENGINE = HERE.parents[1]
REPO = ENGINE.parent

RATE = 48000
LINE_LIMIT = 1 << 20


def _load_tools() -> dict[str, str]:
    path = REPO / ".local" / "tools.json"
    if not path.is_file():
        pytest.skip(f"tools.json fehlt: {path}")
    doc = json.loads(path.read_text(encoding="utf-8"))
    raw = doc.get("tools", doc) if isinstance(doc, dict) else {}
    tools: dict[str, str] = {}
    for name in ("ffmpeg", "ffprobe"):
        entry = raw.get(name) if isinstance(raw, dict) else None
        if isinstance(entry, dict):
            entry = entry.get("path")
        if isinstance(entry, str) and entry and Path(entry).is_file():
            tools[name] = entry
    if "ffmpeg" not in tools or "ffprobe" not in tools:
        pytest.skip("ffmpeg/ffprobe fehlen")
    return tools


def _impulse_wav(dst: Path) -> None:
    n = int(RATE * 1.2)
    x = np.zeros((n, 1), dtype=np.float32)
    for start_s in (0.10, 0.40, 0.70, 0.95):
        s = int(start_s * RATE)
        length = min(RATE // 60, n - s)
        if length <= 0:
            continue
        env = np.exp(-np.linspace(0.0, 6.0, length)).astype(np.float32)
        burst = (0.7 * env * np.sin(2 * np.pi * 950.0 * np.arange(length) / RATE)).astype(np.float32)
        x[s:s + length, 0] += burst
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.clip(x * 32767.0, -32768, 32767).astype("<i2").tobytes())


def _make_mkv(ffmpeg: str, dest: Path) -> None:
    wav = dest.with_suffix(".impulse.wav")
    _impulse_wav(wav)
    try:
        proc = subprocess.run(
            [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y",
             "-f", "lavfi", "-i", "color=c=black:s=64x64:r=10:d=1.2",
             "-i", str(wav),
             "-map", "0:v:0", "-map", "1:a:0",
             "-c:v", "ffv1", "-c:a", "pcm_s16le", "-shortest", str(dest)],
            capture_output=True, timeout=120, check=False,
        )
    finally:
        wav.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg mkv rc={proc.returncode}: "
            f"{proc.stderr.decode('utf-8', 'replace')[:2048]}"
        )


class ControllerProcess:
    """Duenner JSONL-Client; sendet Requests und liest genau eine Antwort."""

    def __init__(self) -> None:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ENGINE) + os.pathsep + env.get("PYTHONPATH", "")
        self._proc = subprocess.Popen(
            [sys.executable, "-m", "foley_engine", "--verbose", "controller", "--stdio"],
            cwd=str(ENGINE), env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            shell=False, bufsize=0,
        )

    def request(self, method: str, params: dict) -> dict:
        rid = "t-" + uuid.uuid4().hex
        payload = json.dumps({"v": 1, "type": "request", "id": rid,
                              "method": method, "params": params},
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(payload) > LINE_LIMIT:
            raise AssertionError("Testanfrage zu gross")
        self._proc.stdin.write(payload + b"\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            err = self._proc.stderr.read(8192) if self._proc.stderr else b""
            raise AssertionError(
                f"Controller lieferte keine Antwort auf {method}; stderr={err.decode('utf-8', 'replace')[:4096]}"
            )
        try:
            msg = json.loads(line)
        except ValueError as exc:
            raise AssertionError(f"Antwort kein JSON: {line[:512]!r}") from exc
        if msg.get("id") != rid or msg.get("type") != "response" or msg.get("v") != 1:
            raise AssertionError(f"Envelope unerwartet: {msg}")
        return msg

    def ok(self, method: str, params: dict) -> dict:
        msg = self.request(method, params)
        if "error" in msg:
            raise AssertionError(
                f"{method} fehlgeschlagen code={msg['error'].get('code')} "
                f"msg={msg['error'].get('message')} details={msg['error'].get('details')}"
            )
        return msg["result"]

    def close(self) -> None:
        proc = self._proc
        if proc.poll() is None:
            try:
                self.ok("shutdown", {})
            except Exception:  # noqa: BLE001 - erzwungenes Beenden folgt
                pass
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream and not stream.closed:
                    stream.close()
            except OSError:
                pass


def _fixture_root() -> Path:
    return REPO / ".local" / "test-rpc-product"


def _prepare_mkv() -> Path:
    tools = _load_tools()
    base = _fixture_root()
    base.mkdir(parents=True, exist_ok=True)
    mkv = base / "impulse-rpc.mkv"
    if not mkv.is_file() or mkv.stat().st_size == 0:
        _make_mkv(tools["ffmpeg"], mkv)
    return mkv


@pytest.fixture(scope="module")
def media() -> Path:
    try:
        return _prepare_mkv()
    except RuntimeError as exc:
        pytest.fail(str(exc), pytrace=False)


@pytest.fixture()
def workdir(media: Path, request: pytest.FixtureRequest) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="foley-rpc-"))
    project_root = tmp / "project"
    export_root = tmp / "export"
    export_root.mkdir()
    ctl = ControllerProcess()
    request.addfinalizer(ctl.close)
    return {"ctl": ctl, "media": media, "project": project_root,
            "export": export_root, "tmp": tmp}


def test_rpc_vertical(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    media: Path = workdir["media"]

    hello = ctl.ok("hello", {"protocol_version": 1})
    assert hello["protocol_version"] == 1
    assert isinstance(hello["epoch"], str) and hello["epoch"]
    assert hello["build"]

    # Zusaetzliches Feld muss abgewiesen werden (additionalProperties:false).
    bad = ctl.request("project.create", {"root": str(workdir["project"]), "name": "X", "extra": 1})
    assert bad.get("error", {}).get("code") == "BAD_PARAMS", bad

    created = ctl.ok("project.create", {"root": str(workdir["project"]), "name": "RPC"})
    project_id = created["project_id"]
    state = ctl.ok("get_state", {})
    assert state["project"]["project_id"] == project_id

    preview = ctl.ok("import.preview", {"paths": [str(media)], "recurse": False})
    assert len(preview["items"]) == 1 and not preview["errors"]

    imp = ctl.ok("import.commit", {"paths": [str(media)], "copy_mode": "copy",
                                   "recurse": False,
                                   "mutation_token": "imp-" + uuid.uuid4().hex})
    assert not imp["errors"], imp
    track = imp["items"][0]
    assert track["rate"] == RATE and track["frames"] > 0

    tracks = ctl.ok("tracks.list", {"limit": 10, "offset": 0})
    assert tracks["items"][0]["assignment_id"] == track["assignment_id"]

    start = int(RATE * 0.05)
    end = int(RATE * 0.35)
    dto = ctl.ok("editor.commit", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "start_frame": start, "end_frame_exclusive": end,
        "base_name": "Impuls", "mode": "new", "prefix": None,
        "mutation_token": "cut-" + uuid.uuid4().hex,
    })
    assert dto["candidate_id"] and dto["revision_id"]
    assert dto["start_frame"] == start and dto["end_frame_exclusive"] == end
    assert isinstance(dto["warnings"], list)

    listing = ctl.ok("candidates.list", {"limit": 10, "offset": 0})
    assert any(c["candidate_id"] == dto["candidate_id"] for c in listing["items"])

    info = ctl.ok("media.info", {"artifact_id": dto["artifact_id"]})
    assert len(info["sha256"]) == 64

    # Der gerenderte Clip beginnt auf der Timeline bei 0; das Ende ist die
    # Laenge (end_frame_exclusive - start_frame) auf dem nativen Rate.
    peaks = ctl.ok("media.peaks", {
        "artifact_id": dto["artifact_id"],
        "start_frame": 0,
        "end_frame_exclusive": end - start,
        "bins": 32,
    })
    assert peaks["rate"] == RATE and len(peaks["max"]) > 0
    assert any(float(v) > 0.0 for v in peaks["max"])

    accepted = ctl.ok("review.set", {
        "candidate_id": dto["candidate_id"], "revision_id": dto["revision_id"],
        "expected_state_version": dto["state_version"],
        "decision": "accepted", "ack": dto["warnings"],
        "mutation_token": "rev-" + uuid.uuid4().hex,
    })
    assert accepted["decision"] == "accepted"

    exp_preview = ctl.ok("export.preview", {
        "candidate_ids": [dto["candidate_id"]],
        "target": str(workdir["export"]), "kind": "folder", "mode": "full",
    })
    assert exp_preview["count"] == 1 and not exp_preview["blocked"]

    exp_start = ctl.ok("export.start", {
        "candidate_ids": [dto["candidate_id"]],
        "target": str(workdir["export"]), "kind": "folder", "mode": "full",
        "preview_hash": exp_preview["preview_hash"],
        "mutation_token": "exp-" + uuid.uuid4().hex,
    })
    assert exp_start["verified"] is True
    run_dir = workdir["export"] / exp_start["name"]
    assert run_dir.is_dir()

    closed = ctl.ok("project.close", {})
    assert closed["closed"] is True and closed["project_id"] == project_id
    assert ctl.ok("get_state", {})["project"] is None

    reopened = ctl.ok("project.open", {"root": str(workdir["project"])})
    assert reopened["project_id"] == project_id
    again = ctl.ok("candidates.list", {"limit": 10, "offset": 0})
    assert any(c["candidate_id"] == dto["candidate_id"] for c in again["items"])
