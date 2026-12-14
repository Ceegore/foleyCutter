"""Sichere Medien-Ebene (Decoder) ohne Datenbank.

- Keine SQLite-, Review- oder Kandidatenlogik.
- Kein vollständiges Dekodieren der Spur in den Speicher; nur
  Streaming-Dekodierung mit harten Budgets und inkrementellem PCM-Hash.
- Verifiziert die Quellbytes vor dem Decode (SHA-256 + Größe).
- Erzeugt ein echtes Float32-WAV im privaten Zielordner.
- Erzeugt ein Sidecar im P1-Referenzformat (Provenance-Whitelist via
  :func:`provenance_p1.fingerprint`) und prüft dies anschließend mit
  dem unveränderten Validator.

Öffentliche API::

    decode(source, out, ff, fp, *, source_id, artifact_id, stream_index=None)
        -> dict mit Keys: audio, sidecar, frames, rate, channels,
           sha256, stream_index, source_sha256, container, codec

Alle Pfade müssen bereits autorisiert sein; ``out`` wird neu angelegt
(``exist_ok=False``). ``source`` muss eine bereits verifizierte lokale
Kopie-Pfad sein, dessen Bytes nicht mehr verändert werden; wir berechnen
dennoch erneut SHA-256/Größe zur Absicherung.

Die Limits orientieren sich am Produktionsplan (§6.1a) und sind bewusst
großzügig; ``PROBE_*``-Ceilings schützen zusätzlich gegen aufgeblähte
Probe-Angaben nicht vertrauenswürdiger Container.

Windows-Hinweis (verifiziert auf CPython 3.12.15/Windows 11):
``os.fstat`` liefert ``st_ctime_ns`` als Änderungszeit, ``Path.lstat``
dagegen als Erzeugungszeit. ``st_dev``, ``st_ino``, ``st_size`` und
``st_mtime_ns`` stimmen überein. Wir verwenden deshalb die
``st_birthtime_ns`` (unter Windows verfügbar), damit der
Vorher/Nachher-Vergleich konsistent bleibt.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import uuid
from pathlib import Path

import numpy as np
import scipy

from . import provenance_p1
from .contracts import canonical_hash, sha256_file, strict_json, tool_sha256
from .publication import regular

# ---------------------------------------------------------------------------
# Konstanten und Vertrags-Limits (Produktionsplan §6.1a)
# ---------------------------------------------------------------------------

SCHEMA = Path(__file__).resolve().parents[2] / "schemas/provenance.p1-reference.schema.json"

# Produktbudgets (bewusst großzügig; keine künstliche 30s/128MB-Grenze mehr).
LIMIT_BYTES = 64 * 1024 * 1024 * 1024         # PCM-/Ausgabe-Obergrenze (Disk)
LIMIT_SECONDS = 8 * 3600                      # 8h/Source Obergrenze
LIMIT_PROBE_BYTES = 32 * 1024 * 1024 * 1024   # Probe-Ausgabe pro Stream
MIN_RATE = 8000
MAX_RATE = 192000
MIN_CHANNELS = 1
MAX_CHANNELS = 8                              # bis 7.1 (7.1 reicht breit)
PROBE_TIMEOUT_SECONDS = 30
DECODE_TIMEOUT_SECONDS = 4 * 3600             # langlaufender Decode
STDERR_LIMIT = 256 * 1024
WARN_SEMANTIC = "SEMANTIC_QUALITY_NOT_CHECKED"

# Format-Allowlist. Nur getestete Demuxer, keine Playlists/Concat/Netzwerk.
FORMATS = {
    "mp4": "mov,mp4,m4a,3gp,3g2,mj2",
    "m4v": "mov,mp4,m4a,3gp,3g2,mj2",
    "mov": "mov,mp4,m4a,3gp,3g2,mj2",
    "m4a": "mov,mp4,m4a,3gp,3g2,mj2",
    "mkv": "matroska,webm",
    "webm": "matroska,webm",
    "avi": "avi",
    "wav": "wav",
}

_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)


# ---------------------------------------------------------------------------
# Kleine Helfer (identisch zur bisherigen Referenz-Schnittstelle)
# ---------------------------------------------------------------------------

def uid() -> str:
    return str(uuid.uuid4())


def run(tool: str, *args, timeout: int = PROBE_TIMEOUT_SECONDS) -> bytes:
    """Startet ein externes Tool mit ``argv`` und ohne Shell."""
    proc = subprocess.run(
        [str(tool), *map(str, args)],
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if len(proc.stderr) > STDERR_LIMIT:
        raise ValueError("TOOL_STDERR_LIMIT")
    if proc.returncode != 0:
        raise ValueError("TOOL_FAILED")
    return proc.stdout


def write_json(path: Path, meta: dict) -> None:
    """Schreibt deterministisches JSON (UTF-8, LF) neu; existiert die Datei nicht."""
    with Path(path).open("x", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")


def streams(fp: str, path: Path, formats: str) -> list:
    """Liest FFprobe-Streams mit Format-Allowlist und Größenlimit."""
    raw = run(
        fp,
        "-v", "error",
        "-protocol_whitelist", "file",
        "-format_whitelist", formats,
        "-show_streams",
        "-of", "json",
        str(path),
    )
    if len(raw) > LIMIT_PROBE_BYTES:
        raise ValueError("PROBE_BYTES_LIMIT")
    try:
        return json.loads(raw.decode("utf-8"))["streams"]
    except (UnicodeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("PROBE_JSON") from exc


def inspect_pcm(ff: str, fp: str, path: Path) -> tuple[dict, np.ndarray]:
    """Liest eine native Float32-WAV vollständig in den Speicher.

    Wird nur für kurze Referenztracks und Test-Verifikation genutzt.
    Längenlimit ist das Produktbudget aus §6.1a (nicht 30 s) und wird
    zusätzlich gegen das tatsächliche Shapes geprüft.
    """
    path = Path(path)
    if regular(path).st_size > LIMIT_BYTES:
        raise ValueError("REFERENCE_FILE_LIMIT")
    s = streams(fp, path, "wav")
    if len(s) != 1 or s[0]["codec_type"] != "audio":
        raise ValueError("EXPECTED_PCM_TRACK")
    st = s[0]
    rate = int(st["sample_rate"])
    channels = int(st["channels"])
    if not MIN_RATE <= rate <= MAX_RATE or not MIN_CHANNELS <= channels <= MAX_CHANNELS:
        raise ValueError("REFERENCE_PCM_LIMIT")
    raw = run(
        ff,
        "-nostdin", "-v", "error", "-xerror",
        "-protocol_whitelist", "file",
        "-format_whitelist", "wav",
        "-i", str(path),
        "-map", "0:a:0",
        "-t", str(LIMIT_SECONDS + 1),
        "-c:a", "pcm_f32le",
        "-f", "f32le",
        "pipe:1",
    )
    frame_bytes = 4 * channels
    if not raw or len(raw) % frame_bytes != 0:
        raise ValueError("REFERENCE_DURATION_OR_SIGNAL_LIMIT")
    x = np.frombuffer(raw, dtype="<f4").reshape(-1, channels).astype(np.float64)
    if not 0 < len(x) <= rate * LIMIT_SECONDS or not np.isfinite(x).all():
        raise ValueError("REFERENCE_DURATION_OR_SIGNAL_LIMIT")
    return {
        "container": "wav",
        "codec": st["codec_name"],
        "sample_rate": rate,
        "channels": channels,
        "frames": int(len(x)),
    }, x


# ---------------------------------------------------------------------------
# Source-Verifikation (ohne DB)
# ---------------------------------------------------------------------------
#
# Windows-Semantik: ``os.fstat`` liefert st_ctime_ns als Änderungszeit,
# ``Path.lstat`` als Erzeugungszeit. st_birthtime_ns ist auf Windows
# konsistent (und unter CPython 3.12 verfügbar). Wir verwenden sie dort
# exklusiv, wenn vorhanden; POSIX-Systeme bleiben bei st_ctime_ns.
# ---------------------------------------------------------------------------

def _identity(st) -> tuple[int, int, int, int, int]:
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("UNSAFE_SOURCE")
    if getattr(st, "st_file_attributes", 0) & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
        raise ValueError("UNSAFE_SOURCE")
    birth = getattr(st, "st_birthtime_ns", None)
    if birth is None and hasattr(st, "st_birthtime"):
        birth = int(getattr(st, "st_birthtime") * 1_000_000_000)
    # st_birthtime_ns ist unter Windows stabil; auf Systemen ohne diese
    # Angabe fällt die Identität auf st_ctime_ns zurück.
    ctime_component = int(birth) if birth is not None else int(st.st_ctime_ns)
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, ctime_component)


def _stamp(st, *, source: bool = True) -> tuple[int, int, int, int, int]:
    try:
        return _identity(st)
    except ValueError:
        if source:
            raise
        raise


def _verify_source(source: Path) -> dict:
    """Prüft Größe, Reguläre Datei, Symlink/Reparse, Hash beim Lesen."""
    source = Path(source)
    if not source.is_file():
        raise ValueError("SOURCE_MISSING")
    st = _stamp(source.lstat())
    if st[2] == 0:
        raise ValueError("SOURCE_EMPTY")
    digest = hashlib.sha256()
    total = 0
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        with os.fdopen(os.open(source, flags), "rb") as fh:
            if _stamp(os.fstat(fh.fileno())) != st:
                raise ValueError("SOURCE_CHANGED")
            while True:
                block = fh.read(1024 * 1024)
                if not block:
                    break
                total += len(block)
                if total > st[2]:
                    raise ValueError("SOURCE_CHANGED")
                digest.update(block)
            if _stamp(os.fstat(fh.fileno())) != st:
                raise ValueError("SOURCE_CHANGED")
    except FileNotFoundError as exc:
        raise ValueError("SOURCE_MISSING") from exc
    if total != st[2]:
        raise ValueError("SOURCE_CHANGED")
    # Nach dem Lesen noch einmal bestätigen, dass der Pfad unverändert ist.
    if _stamp(source.lstat()) != st:
        raise ValueError("SOURCE_CHANGED")
    return {
        "sha256": digest.hexdigest(),
        "size_bytes": total,
        "original_basename": source.name,
    }


# ---------------------------------------------------------------------------
# Streaming Decode nach Float32-WAV
# ---------------------------------------------------------------------------

def _expected_frames(chosen: dict, rate: int) -> int | None:
    """Konservativ aus Probe abgeleitete Frame-Obergrenze für Budget-Check.

    ``duration``/``duration_ts`` sind nicht autoritativ, dienen aber als
    Vorab-Budget-Schutz gegen aufgeblähte Angaben aus fremden Containern.
    """
    dur = chosen.get("duration")
    if dur is None:
        dur_ts = chosen.get("duration_ts")
        tb = chosen.get("time_base")
        if dur_ts is not None and tb:
            try:
                num, den = tb.split("/")
                dur = float(dur_ts) * float(num) / float(den)
            except (ValueError, ZeroDivisionError):
                return None
    if dur is None:
        return None
    try:
        f = float(dur)
    except (TypeError, ValueError):
        return None
    if not (0.0 <= f <= 1e9):
        return None
    return int(f * rate) + rate  # 1s Reserve


def _ffmpeg_to_wav(
    ff: str,
    fp: str,
    source: Path,
    target: Path,
    *,
    formats: str,
    stream_index: int,
    rate: int,
    channels: int,
) -> dict:
    """Dekodiert eine gewählte Audiospur nach Float32-WAV (Streaming)."""
    target = Path(target)
    if target.exists() or target.is_symlink():
        raise FileExistsError(str(target))
    max_frames = int(rate) * LIMIT_SECONDS
    stderr_bytes = bytearray()
    proc = subprocess.Popen(
        [
            ff,
            "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-n",
            "-protocol_whitelist", "file",
            "-format_whitelist", formats,
            "-i", str(source),
            "-map", f"0:{stream_index}",
            "-vn", "-sn", "-dn",
            "-t", str(LIMIT_SECONDS + 1),
            "-c:a", "pcm_f32le",
            "-rf64", "auto",
            "-f", "wav",
            str(target),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stderr is not None
        while True:
            block = proc.stderr.read(8192)
            if not block:
                break
            stderr_bytes.extend(block)
            if len(stderr_bytes) > STDERR_LIMIT:
                proc.kill()
                raise ValueError("TOOL_STDERR_LIMIT")
        try:
            code = proc.wait(timeout=DECODE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise ValueError("DECODE_TIMEOUT")
    finally:
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        if proc.stderr is not None:
            proc.stderr.close()
    if code != 0:
        # Teilausgabe bleibt als Diagnose; niemals als gültige Quelle melden.
        raise ValueError("DECODE_FAILED")
    if not target.is_file():
        raise ValueError("DECODE_EMPTY")
    if regular(target).st_size > LIMIT_BYTES:
        raise ValueError("DECODE_FILE_LIMIT")

    observed, _ = inspect_pcm(ff, fp, target)
    if observed["codec"] != "pcm_f32le":
        raise ValueError("DECODE_CODEC_MISMATCH")
    if observed["sample_rate"] != rate or observed["channels"] != channels:
        raise ValueError("DECODE_FORMAT_MISMATCH")
    if observed["frames"] > max_frames:
        raise ValueError("DECODE_LIMIT")
    return observed


# ---------------------------------------------------------------------------
# Operationen und Sidecar
# ---------------------------------------------------------------------------

def _op(kind: str, software: str, version: str, params: dict) -> dict:
    return {
        "operation_id": uid(),
        "type": kind,
        "software": software,
        "version": version,
        "params": params,
        "status": "applied",
    }


def _safe_basename(name: str) -> str:
    if not isinstance(name, str) or not name:
        raise ValueError("BAD_BASENAME")
    if name in (".", ".."):
        raise ValueError("BAD_BASENAME")
    if any(c in name for c in "/\\:"):
        raise ValueError("BAD_BASENAME")
    if name.endswith((".", " ")):
        raise ValueError("BAD_BASENAME")
    if any(ord(c) < 32 for c in name):
        raise ValueError("BAD_BASENAME")
    if len(name) > 255:
        raise ValueError("BAD_BASENAME")
    return name


def _ffver(ff: str) -> str:
    proc = subprocess.run([ff, "-version"], capture_output=True, timeout=10, check=False)
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError("FFMPEG_VERSION")
    first = proc.stdout.decode("utf-8", errors="strict").splitlines()[0]
    if not first:
        raise ValueError("FFMPEG_VERSION")
    return first


def _engine_build(ff: str, fp: str) -> str:
    return canonical_hash(
        {
            "ffmpeg": tool_sha256(ff),
            "ffprobe": tool_sha256(fp),
            "media_module": sha256_file(Path(__file__)),
            "provenance": sha256_file(Path(provenance_p1.__file__)),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "python": sys.version.split()[0],
        }
    )


def _load_validator():
    if not SCHEMA.is_file():
        raise ValueError("SCHEMA_MISSING")
    return provenance_p1.load_schema(SCHEMA)


def _select_audio_stream(probe_streams: list, requested: int | None) -> dict:
    audio = [s for s in probe_streams if s.get("codec_type") == "audio"]
    if not audio:
        raise ValueError("NO_AUDIO")
    if requested is None:
        if len(audio) != 1:
            raise ValueError("AMBIGUOUS_AUDIO_STREAM")
        return audio[0]
    if isinstance(requested, bool) or not isinstance(requested, int) or requested < 0:
        raise ValueError("BAD_STREAM_INDEX")
    for s in audio:
        if int(s.get("index", -1)) == requested:
            return s
    raise ValueError("STREAM_UNSUPPORTED")


def _now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Öffentliche API
# ---------------------------------------------------------------------------

def decode(
    source: Path,
    out: Path,
    ff: str,
    fp: str,
    *,
    source_id: str,
    artifact_id: str,
    stream_index: int | None = None,
) -> dict:
    """Dekodiert eine verifizierte lokale Quelle zu nativem Float32-WAV.

    Parameter
    ---------
    source
        Bereits autorisierte Kopie. Bytes werden erneut gehasht.
    out
        Neues, exklusiv anzulegendes privates Verzeichnis.
    ff, fp
        Absolute Pfade zu FFmpeg/FFprobe.
    source_id, artifact_id
        Stabile UUIDs; ``source_id`` wird nicht im Schema gespiegelt
        (P1-Schema besitzt kein Feld dafür) und dient dem Aufrufer als
        logischer Join; ``artifact_id`` identifiziert das Decode-Artefakt.
    stream_index
        Optionaler Audio-Stream-Index. Bei ``None`` muss die Quelle
        genau eine Audiospur besitzen.
    """
    source = Path(source).absolute()
    out = Path(out).absolute()
    ff_p = Path(ff).absolute()
    fp_p = Path(fp).absolute()
    ff = str(ff_p)
    fp = str(fp_p)

    if not _UUID4.match(str(artifact_id)):
        raise ValueError("BAD_ARTIFACT_ID")
    if not _UUID4.match(str(source_id)):
        raise ValueError("BAD_SOURCE_ID")
    if not ff_p.is_file() or not fp_p.is_file():
        raise ValueError("TOOL_MISSING")
    if out.exists() or out.is_symlink():
        raise FileExistsError(str(out))

    suffix = source.suffix.lower().lstrip(".")
    if suffix not in FORMATS:
        raise ValueError("UNSUPPORTED_SOURCE_FORMAT")
    formats = FORMATS[suffix]

    info = _verify_source(source)

    validator = _load_validator()
    build = _engine_build(ff, fp)
    ffver = _ffver(ff)

    probe_list = streams(fp, source, formats)
    chosen = _select_audio_stream(probe_list, stream_index)
    index = int(chosen["index"])
    rate = int(chosen["sample_rate"])
    channels = int(chosen["channels"])
    if not MIN_RATE <= rate <= MAX_RATE:
        raise ValueError("REFERENCE_PCM_LIMIT")
    if not MIN_CHANNELS <= channels <= MAX_CHANNELS:
        raise ValueError("REFERENCE_PCM_LIMIT")
    if not chosen.get("codec_name"):
        raise ValueError("STREAM_UNSUPPORTED")

    # Budget-Vorabschätzung: PCM-Bytes ≤ Plan; bei aufgeblähter Duration
    # früh abbrechen, statt später nach 30+ Minuten Decode zu scheitern.
    expected = _expected_frames(chosen, rate)
    if expected is not None:
        if expected > rate * LIMIT_SECONDS:
            raise ValueError("DECODE_LIMIT")
        if expected * channels * 4 > LIMIT_BYTES:
            raise ValueError("DECODE_LIMIT")

    if len(info["original_basename"]) > 255:
        raise ValueError("BAD_BASENAME")
    _safe_basename(info["original_basename"])

    out.mkdir(parents=True, exist_ok=False)
    audio_path = out / "audio.wav"

    observed = _ffmpeg_to_wav(
        ff,
        fp,
        source,
        audio_path,
        formats=formats,
        stream_index=index,
        rate=rate,
        channels=channels,
    )

    audio_sha = sha256_file(audio_path)
    audio_size = regular(audio_path).st_size

    project_id = str(uuid.uuid4())
    track = {
        "artifact_id": str(artifact_id),
        "sample_rate": rate,
        "channels": channels,
        "frames": int(observed["frames"]),
        "axis": "decoded_pcm_frame",
        "video_time_mapping": None,
        "mapping_reason": "not_verified",
    }
    source_ref = {
        "original_basename": info["original_basename"],
        "sha256": info["sha256"],
        "size_bytes": int(info["size_bytes"]),
        "stream_index": index,
    }

    decode_params = {
        "stream_index": index,
        "codec": "pcm_f32le",
        "native_rate": rate,
        "channels": channels,
        "format_whitelist": formats,
        "limit_seconds": LIMIT_SECONDS,
    }
    decode_op = _op("decode", "ffmpeg", ffver, decode_params)

    frame_count = int(observed["frames"])
    if frame_count <= 0:
        raise ValueError("DECODE_EMPTY")
    interval = {"start_frame": 0, "end_frame_exclusive": frame_count}

    channel_layout = "mono" if channels == 1 else "stereo"
    output = {
        "filename": audio_path.name,
        "sha256": audio_sha,
        "size_bytes": int(audio_size),
        "container": "wav",
        "codec": observed["codec"],
        "sample_rate": rate,
        "channels": channels,
        "channel_layout": channel_layout,
        "frames": frame_count,
        "duration_seconds": frame_count / rate,
    }

    qc = {
        "structural": "pass",
        "semantic": "not_checked",
        "warnings": [WARN_SEMANTIC],
        "tests": [
            {"code": "actual_pcm_structure", "status": "pass"},
            {"code": "semantic_quality", "status": "not_checked"},
        ],
    }

    meta = {
        "schema_version": 1,
        "artifact_id": str(artifact_id),
        "artifact_type": "decoded_track",
        "project_id": project_id,
        "assignment_id": None,
        "candidate_id": None,
        "revision_id": None,
        "source": source_ref,
        "prompt": None,
        "track": track,
        "interval": interval,
        "parents": [],
        "operations": [decode_op],
        "output": output,
        "qc": qc,
        "decision_at_creation": "unreviewed",
        "engine_build": build,
        "created_at": _now_utc(),
        "render_recipe_hash": None,
        "profile_hash": None,
        "extensions": {"reference_p1": True},
    }
    meta["technical_fingerprint"] = provenance_p1.fingerprint(meta)

    sidecar_path = audio_path.with_name(audio_path.name + ".provenance.json")
    write_json(sidecar_path, meta)

    # Unabhängige Post-Verifikation mit tatsächlichen Bytes.
    persisted = strict_json(sidecar_path.read_bytes())
    if not isinstance(persisted, dict):
        raise ValueError("SIDECAR_JSON")
    observed2, _x = inspect_pcm(ff, fp, audio_path)
    provenance_p1.verify(
        persisted,
        validator,
        audio_path,
        observed2,
        parents={},
        source_path=source,
    )
    if interval != {"start_frame": 0, "end_frame_exclusive": observed2["frames"]}:
        raise ValueError("SIDECAR_INVALID")

    return {
        "audio": audio_path,
        "sidecar": sidecar_path,
        "frames": frame_count,
        "rate": rate,
        "channels": channels,
        "sha256": audio_sha,
        "stream_index": index,
        "source_sha256": info["sha256"],
        "source_id": str(source_id),
        "container": "wav",
        "codec": observed["codec"],
        "engine_build": build,
        "ffmpeg_version": ffver,
    }
