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

    decode(source, out, ff, fp, *, source_id, artifact_id, stream_index=None,
           original_basename=None, limit_seconds=LIMIT_SECONDS)
        -> dict mit Keys: audio, sidecar, frames, rate, channels,
           sha256, stream_index, source_sha256, container, codec,
           start_time_seconds, source_channels, warnings

    SUPPORTED_EXTENSIONS: einzige massgebliche Liste importierbarer Endungen.

Zeitachse: Frame 0 der dekodierten Spur ist das erste Sample des
Audiostreams. Beginnt der Stream spaeter als die Datei, steht der Versatz in
``start_time_seconds`` (Warnung ``AUDIO_STARTS_LATE``). Zeitstempel-LUECKEN
innerhalb des Streams bleiben als Stille erhalten
(``TIMESTAMP_GAPS_FILLED``), sonst wuerde alles danach verrutschen.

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
import threading
import uuid
from importlib import metadata as _metadata
from pathlib import Path

import numpy as np

from . import provenance_p1
from .contracts import (_tool_identity, canonical_hash, sha256_file, strict_json,
                        tool_sha256)
from .pcm_track import PcmTrack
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
MAX_CHANNELS = 64                             # Quelle; > 2 wird auf Stereo gemischt
OUTPUT_CHANNELS_MAX = 2                       # Projektspuren sind mono oder stereo
PROBE_TIMEOUT_SECONDS = 600                   # Grundwert, siehe tool_timeout()
DECODE_TIMEOUT_SECONDS = 4 * 3600             # Obergrenze fuer jeden Toolaufruf
VERIFY_BLOCK_FRAMES = 1 << 18
START_OFFSET_WARN_SECONDS = 0.04              # ein Videobild; darunter: Encoder-Priming
GAP_SECONDS = 0.04                            # kuerzere Spruenge sind Rundung/Jitter
SHORTFALL_SECONDS = 0.1
STDERR_LIMIT = 256 * 1024
WARN_SEMANTIC = "SEMANTIC_QUALITY_NOT_CHECKED"

WARN_FIRST_STREAM = "FIRST_AUDIO_STREAM_USED"
WARN_DOWNMIX = "MULTICHANNEL_DOWNMIXED"
WARN_STARTS_LATE = "AUDIO_STARTS_LATE"
WARN_GAPS_FILLED = "TIMESTAMP_GAPS_FILLED"
WARN_GAPS_KEPT = "TIMESTAMP_GAPS_NOT_FILLED"
WARN_SHORT = "AUDIO_SHORTER_THAN_EXPECTED"
WARN_DAMAGED = "DECODE_ERRORS_SKIPPED"
WARN_WAV_HEADER = "WAV_HEADER_INCOMPLETE"

# Format-Allowlist. Nur getestete Demuxer, keine Playlists/Concat/Netzwerk.
# EINZIGE massgebliche Liste: Endung -> erlaubte Demuxer. Dialoge und andere
# Schichten spiegeln ``SUPPORTED_EXTENSIONS``.
_MOV = "mov,mp4,m4a,3gp,3g2,mj2"
FORMATS = {
    # Video-Container
    "mp4": _MOV,
    "m4v": _MOV,
    "mov": _MOV,
    "mkv": "matroska,webm",
    "webm": "matroska,webm",
    "avi": "avi",
    "mts": "mpegts",
    "m2ts": "mpegts",
    # Audio
    "wav": "wav",
    "flac": "flac",
    "mp3": "mp3",
    "ogg": "ogg",
    "opus": "ogg",
    "m4a": _MOV,
    "aac": "aac",
    "aif": "aiff",
    "aiff": "aiff",
}
SUPPORTED_EXTENSIONS = tuple(sorted("." + ext for ext in FORMATS))

# Container mit echten Paket-Zeitstempeln (nur dort gibt es Luecken).
_TIMED = frozenset((_MOV, "matroska,webm", "mpegts"))

# Layouts, fuer die FFmpeg eine Standard-Stereomatrix kennt. Alles andere
# (Polywav vom Fieldrecorder ohne Kanalmaske) wird gleichgewichtet gemischt,
# damit kein Mikrofonkanal als vermeintlicher LFE verschwindet.
_STANDARD_LAYOUTS = frozenset((
    "2.1", "3.0", "3.0(back)", "4.0", "quad", "quad(side)", "3.1", "4.1",
    "5.0", "5.0(side)", "5.1", "5.1(side)", "6.0", "6.0(front)", "hexagonal",
    "6.1", "6.1(back)", "6.1(front)", "7.0", "7.0(front)", "7.1", "7.1(wide)",
    "7.1(wide-side)", "octagonal",
))

_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)


# ---------------------------------------------------------------------------
# Kleine Helfer (identisch zur bisherigen Referenz-Schnittstelle)
# ---------------------------------------------------------------------------

def uid() -> str:
    return str(uuid.uuid4())


def tool_timeout(size_bytes: int = 0, seconds: float = 0.0) -> int:
    """Zeitlimit eines Toolaufrufs, skaliert mit Dateigroesse und Dauer.

    Grosszuegig (10 min Grundwert, 4 MB/s, halbe Echtzeit), weil das Limit
    nur haengende Prozesse beenden soll und nicht eine ausgelastete Maschine:
    dort wurden schon fuer 0,1 s Audio ueber 2 min gemessen.
    """
    want = PROBE_TIMEOUT_SECONDS + size_bytes / (4 * 1024 * 1024) + 2.0 * seconds
    return int(min(DECODE_TIMEOUT_SECONDS, want))


def run(tool: str, *args, timeout: int | None = None) -> bytes:
    """Startet ein externes Tool mit ``argv`` und ohne Shell."""
    try:
        proc = subprocess.run(
            [str(tool), *map(str, args)],
            capture_output=True,
            timeout=PROBE_TIMEOUT_SECONDS if timeout is None else timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("TOOL_TIMEOUT") from exc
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


def _path_size(path) -> int:
    try:
        return int(Path(path).stat().st_size)
    except OSError:
        return 0


def probe(fp: str, path: Path, formats: str) -> dict:
    """FFprobe-Streams und Formatangaben mit Format-Allowlist und Größenlimit."""
    raw = run(
        fp,
        "-v", "error",
        "-protocol_whitelist", "file",
        "-format_whitelist", formats,
        "-show_streams", "-show_format",
        "-of", "json",
        str(path),
        timeout=tool_timeout(_path_size(path)),
    )
    if len(raw) > LIMIT_PROBE_BYTES:
        raise ValueError("PROBE_BYTES_LIMIT")
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return {"streams": data["streams"], "format": data.get("format") or {}}
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("PROBE_JSON") from exc


def streams(fp: str, path: Path, formats: str) -> list:
    """Nur die Streamliste von :func:`probe`."""
    return probe(fp, path, formats)["streams"]


# ---------------------------------------------------------------------------
# Quellfakten: Dauer, Startversatz, WAV-Header
# ---------------------------------------------------------------------------

def _seconds(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if -1e9 <= f <= 1e9 else None


def _tag(st: dict, name: str) -> str | None:
    tags = st.get("tags")
    if not isinstance(tags, dict):
        return None
    for key, value in tags.items():
        if str(key).lower() == name.lower() and isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _clock_seconds(value: str | None) -> float | None:
    m = re.fullmatch(r"(\d{1,4}):(\d{2}):(\d{2}(?:\.\d+)?)", value or "")
    if m is None:
        return None
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def start_time_seconds(st: dict, fmt: dict, formats: str) -> float:
    """Beginn der Audiospur auf der Zeitachse der Datei (>= 0).

    MPEG-TS beginnt bei einem beliebigen Zeitstempel; dort zaehlt der Abstand
    zum Dateianfang. Formate ohne Zeitstempel (MP3, WAV, ...) melden als
    ``start_time`` hoechstens das bereits entfernte Encoder-Priming: 0.
    """
    if formats not in _TIMED:
        return 0.0
    start = _seconds(st.get("start_time"))
    if start is None:
        return 0.0
    if formats == "mpegts":
        start -= _seconds(fmt.get("start_time")) or 0.0
    return round(max(0.0, start), 6)


def _mp3_has_length(path: Path) -> bool:
    """Xing/Info/VBRI-Header vorhanden? Sonst ist die Dauer nur geschaetzt."""
    try:
        with Path(path).open("rb") as fh:
            head = fh.read(10)
            skip = 0
            if len(head) == 10 and head[:3] == b"ID3":
                skip = 10 + sum((b & 0x7F) << (7 * (3 - i)) for i, b in enumerate(head[6:10]))
            fh.seek(skip)
            block = fh.read(8192)
    except OSError:
        return False
    return any(mark in block for mark in (b"Xing", b"Info", b"VBRI"))


def _wav_layout(path: Path) -> dict | None:
    """Datenchunk eines WAV: deklarierte und tatsaechlich vorhandene Bytes."""
    try:
        size = Path(path).stat().st_size
        with Path(path).open("rb") as fh:
            head = fh.read(12)
            if head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
                return None
            pos, fmt, ds64 = 12, None, None
            for _ in range(4096):
                fh.seek(pos)
                hdr = fh.read(8)
                if len(hdr) < 8:
                    return None
                cid, csize = hdr[:4], int.from_bytes(hdr[4:8], "little")
                if cid == b"ds64":
                    ds64 = int.from_bytes(fh.read(16)[8:16], "little")
                elif cid == b"fmt ":
                    raw = fh.read(16)
                    if len(raw) < 16:
                        return None
                    fmt = (int.from_bytes(raw[0:2], "little"),
                           int.from_bytes(raw[4:8], "little"),
                           int.from_bytes(raw[12:14], "little"))
                elif cid == b"data":
                    if fmt is None:
                        return None
                    available = size - pos - 8
                    follow = fh.read(8)
                    declared = csize
                    if head[:4] == b"RF64" and ds64 is not None and csize == 0xFFFFFFFF:
                        declared = ds64
                    break
                pos += 8 + csize + (csize & 1)
            else:
                return None
    except OSError:
        return None
    # Ein leerer Datenchunk, dem ein weiterer gueltiger Chunk folgt, ist
    # wirklich leer und kein abgebrochener Aufnahmeheader.
    empty = (declared == 0 and len(follow) == 8
             and all(32 <= b < 127 for b in follow[:4])
             and int.from_bytes(follow[4:8], "little") + 8 in (available, available - 1))
    tag, rate, block = fmt
    block = max(1, block)
    incomplete = declared in (0, 0xFFFFFFFF) and available >= block and not empty
    return {
        "declared": declared, "available": available, "incomplete": incomplete,
        "truncated": not incomplete and declared - available >= block,
        "pcm": tag in (1, 3, 0xFFFE) and rate > 0,
        "bytes_per_second": rate * block,
    }


def source_facts(path: Path, st: dict, fmt: dict, formats: str,
                 stream_count: int = 1) -> dict:
    """Belastbare Angaben zu einer gewaehlten Spur vor dem Decode.

    ``duration`` ist die wahrscheinliche Laenge (Anzeige, Limit), ``expected``
    die Laenge, die der Container verspricht und an der ein zu kurzer Decode
    gemessen wird (``None``, wenn nur geschaetzt). ``tolerance`` ist der
    Spielraum des Vergleichs in Sekunden.
    """
    start = start_time_seconds(st, fmt, formats)
    warnings: list[str] = []
    tolerance = SHORTFALL_SECONDS
    input_args: tuple[str, ...] = ()
    duration = _seconds(st.get("duration"))
    if duration is None:
        end = _clock_seconds(_tag(st, "DURATION"))
        if end is not None:
            duration = end - start
    if duration is None:
        end = _seconds(fmt.get("duration"))
        if end is not None:
            # Containerdauer umfasst auch das Bild; der Ton darf kuerzer sein.
            duration = end - (0.0 if formats == "mpegts" else start)
            if stream_count > 1:
                tolerance = 0.5
    expected = duration
    estimated = formats == "aac" or (formats == "mp3" and not _mp3_has_length(path))
    if estimated:
        expected = None
    if formats == "wav":
        wav = _wav_layout(path)
        if wav is not None and wav["incomplete"]:
            warnings.append(WARN_WAV_HEADER)
            input_args = ("-ignore_length", "1")
            duration = expected = (wav["available"] / wav["bytes_per_second"]
                                   if wav["pcm"] and wav["bytes_per_second"] else None)
        elif wav is not None and wav["truncated"] and wav["pcm"] and wav["bytes_per_second"]:
            expected = wav["declared"] / wav["bytes_per_second"]
    if duration is not None and duration <= 0:
        duration = expected = None
    if start >= START_OFFSET_WARN_SECONDS:
        warnings.append(WARN_STARTS_LATE)
    if int(st.get("channels") or 0) > OUTPUT_CHANNELS_MAX:
        warnings.append(WARN_DOWNMIX)
    return {"start_time": start, "duration": duration, "expected": expected,
            "estimated": estimated, "tolerance": tolerance,
            "input_args": input_args, "warnings": warnings}


def scan_gaps(fp: str, source: Path, formats: str, index: int,
              codec: str = "") -> list[float]:
    """Laengen (s) der Zeitstempel-Luecken einer Spur; liest nur Pakete.

    Gemessen wird der Sprung zwischen Ende eines Pakets und Beginn des
    naechsten. Ein langsamer Uhren-Drift ist damit keine Luecke. MP4/MOV
    speichert nur Abstaende: dort steckt die Luecke in der Dauer des Pakets
    davor, die deshalb an der Dauer seines Vorgaengers gemessen wird. Fuer PCM
    gilt das nicht, dort sind verschieden grosse Pakete normal.
    """
    proc = subprocess.Popen(
        [str(fp), "-v", "error", "-protocol_whitelist", "file",
         "-format_whitelist", formats, "-select_streams", str(index),
         "-show_entries", "packet=pts_time,duration_time,flags",
         "-of", "compact=p=0", str(source)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    expired = threading.Event()

    def _expire() -> None:
        expired.set()
        proc.kill()

    timer = threading.Timer(tool_timeout(_path_size(source)), _expire)
    timer.daemon = True
    timer.start()
    gaps: list[float] = []
    end = previous = step = nominal = None
    try:
        for line in proc.stdout:
            entry = dict(part.split("=", 1) for part in
                         line.decode("ascii", "replace").strip().split("|") if "=" in part)
            pts = _seconds(entry.get("pts_time"))
            if pts is None or "D" in entry.get("flags", ""):
                continue
            if end is not None and pts - end >= GAP_SECONDS:
                gaps.append(pts - end)
            elif previous is not None and pts > previous:
                step = pts - previous
            length = _seconds(entry.get("duration_time")) or step
            if formats == _MOV and length and not codec.startswith("pcm_"):
                if nominal is not None and length - nominal >= GAP_SECONDS:
                    length = nominal
                else:
                    nominal = length
            previous = pts
            end = pts + length if length else None
        proc.wait()
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
    if expired.is_set():
        raise ValueError("TOOL_TIMEOUT")
    return gaps


def downmix_filter(channels: int, layout: str | None) -> tuple[str, str]:
    """(Name, FFmpeg-Filter) fuer die Stereomischung einer Mehrkanalspur.

    Bekannte Layouts nutzen FFmpegs Standardmatrix, normiert auf Summe 1:
    ohne Normierung uebersteuert ein lauter 5.1-Mix als Float um bis zu 7 dB.
    """
    if layout in _STANDARD_LAYOUTS:
        return "standard_normalized", ("aresample=rematrix_maxval=1.0,"
                                       "aformat=channel_layouts=stereo")
    mix = "+".join(f"{1.0 / channels:.9f}*c{i}" for i in range(channels))
    return "equal_mix", f"pan=stereo|c0={mix}|c1={mix}"


# ---------------------------------------------------------------------------
# PCM-Pruefung
# ---------------------------------------------------------------------------

def pcm_structure(path: Path) -> dict:
    """Struktur eines PCM-WAV aus Header und Dateigroesse (kein Signal)."""
    path = Path(path)
    if regular(path).st_size > LIMIT_BYTES:
        raise ValueError("REFERENCE_FILE_LIMIT")
    track = PcmTrack(path)
    return {"container": "wav", "codec": track.codec(), "sample_rate": track.rate,
            "channels": track.channels, "frames": track.frames}


def verify_pcm(path: Path) -> dict:
    """Prueft ein dekodiertes WAV blockweise; Speicherbedarf ist konstant."""
    observed = pcm_structure(path)
    rate, channels = observed["sample_rate"], observed["channels"]
    if not MIN_RATE <= rate <= MAX_RATE or not MIN_CHANNELS <= channels <= MAX_CHANNELS:
        raise ValueError("REFERENCE_PCM_LIMIT")
    track = PcmTrack(path)
    for lo in range(0, track.frames, VERIFY_BLOCK_FRAMES):
        block = track.read_native(lo, min(track.frames, lo + VERIFY_BLOCK_FRAMES))
        if not np.isfinite(block).all():
            raise ValueError("REFERENCE_DURATION_OR_SIGNAL_LIMIT")
    return observed


def inspect_pcm(ff: str, fp: str, path: Path) -> tuple[dict, np.ndarray]:
    """Liest eine native Float32-WAV vollständig in den Speicher.

    Wird nur für kurze Referenztracks und Test-Verifikation genutzt.
    Längenlimit ist das Produktbudget aus §6.1a (nicht 30 s) und wird
    zusätzlich gegen das tatsächliche Shapes geprüft. Der Import selbst
    nutzt :func:`verify_pcm`.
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
        timeout=tool_timeout(regular(path).st_size),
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
    filters: str | None = None,
    input_args: tuple[str, ...] = (),
    limit_seconds: int | None = None,
    tolerant: bool = False,
    timeout: int | None = None,
) -> dict:
    """Dekodiert eine gewählte Audiospur nach Float32-WAV (Streaming).

    ``tolerant`` ueberspringt unlesbare Pakete, statt abzubrechen.
    """
    target = Path(target)
    if target.exists() or target.is_symlink():
        raise FileExistsError(str(target))
    limit = LIMIT_SECONDS if limit_seconds is None else int(limit_seconds)
    max_frames = int(rate) * limit
    if timeout is None:
        timeout = DECODE_TIMEOUT_SECONDS
    stderr_bytes = bytearray()
    proc = subprocess.Popen(
        [
            ff,
            "-nostdin", "-hide_banner",
            *(("-v", "fatal") if tolerant else ("-v", "error", "-xerror")), "-n",
            "-protocol_whitelist", "file",
            "-format_whitelist", formats,
            *input_args,
            "-i", str(source),
            "-map", f"0:{stream_index}",
            "-vn", "-sn", "-dn",
            *(("-af", filters) if filters else ()),
            "-t", str(limit + 1),
            "-c:a", "pcm_f32le",
            "-rf64", "auto",
            "-f", "wav",
            str(target),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    expired = threading.Event()

    def _expire() -> None:
        expired.set()
        proc.kill()

    # Das Lesen von stderr blockiert, solange FFmpeg laeuft: das Zeitlimit
    # muss deshalb unabhaengig davon greifen.
    timer = threading.Timer(timeout, _expire)
    timer.daemon = True
    timer.start()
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
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise ValueError("DECODE_TIMEOUT")
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        proc.stderr.close()
    if expired.is_set():
        raise ValueError("DECODE_TIMEOUT")
    if code != 0:
        # Teilausgabe bleibt als Diagnose; niemals als gültige Quelle melden.
        raise ValueError("DECODE_FAILED")
    if not target.is_file():
        raise ValueError("DECODE_EMPTY")
    if regular(target).st_size > LIMIT_BYTES:
        raise ValueError("DECODE_FILE_LIMIT")

    observed = verify_pcm(target)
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


_VERSION_CACHE: dict[str, tuple] = {}


def _ffver(ff: str) -> str:
    """Erste Zeile von ``ffmpeg -version``; je Tool-Identitaet einmal."""
    try:
        key = str(Path(ff).resolve())
        identity = _tool_identity(Path(ff).stat())
    except OSError:
        key = identity = None
    if key is not None:
        hit = _VERSION_CACHE.get(key)
        if hit is not None and hit[0] == identity:
            return hit[1]
    try:
        proc = subprocess.run([ff, "-version"], capture_output=True,
                              timeout=PROBE_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("TOOL_TIMEOUT") from exc
    if proc.returncode != 0 or not proc.stdout:
        raise ValueError("FFMPEG_VERSION")
    first = proc.stdout.decode("utf-8", errors="strict").splitlines()[0]
    if not first:
        raise ValueError("FFMPEG_VERSION")
    if key is not None:
        _VERSION_CACHE[key] = (identity, first)
    return first


def _engine_build(ff: str, fp: str) -> str:
    return canonical_hash(
        {
            "ffmpeg": tool_sha256(ff),
            "ffprobe": tool_sha256(fp),
            "media_module": sha256_file(Path(__file__)),
            "provenance": sha256_file(Path(provenance_p1.__file__)),
            "numpy": np.__version__,
            "scipy": _metadata.version("scipy"),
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
    original_basename: str | None = None,
    limit_seconds: int | None = None,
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
    original_basename
        Dateiname der Quelle beim Nutzer; Projektkopien heissen intern
        ``original.<ext>``. Ohne Angabe gilt der Name von ``source``.
    limit_seconds
        Laengste zulaessige Spur; darueber ``DECODE_LIMIT``.
    """
    limit = LIMIT_SECONDS if limit_seconds is None else int(limit_seconds)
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
    if original_basename is not None:
        info["original_basename"] = original_basename

    validator = _load_validator()
    build = _engine_build(ff, fp)
    ffver = _ffver(ff)

    probed = probe(fp, source, formats)
    chosen = _select_audio_stream(probed["streams"], stream_index)
    index = int(chosen["index"])
    rate = int(chosen.get("sample_rate") or 0)
    source_channels = int(chosen.get("channels") or 0)
    if not MIN_RATE <= rate <= MAX_RATE:
        raise ValueError("REFERENCE_PCM_LIMIT")
    if not MIN_CHANNELS <= source_channels <= MAX_CHANNELS:
        raise ValueError("REFERENCE_PCM_LIMIT")
    if not chosen.get("codec_name"):
        raise ValueError("STREAM_UNSUPPORTED")
    channels = min(source_channels, OUTPUT_CHANNELS_MAX)

    # Budget-Vorabschätzung: PCM-Bytes ≤ Plan; bei aufgeblähter Duration
    # früh abbrechen, statt später nach 30+ Minuten Decode zu scheitern.
    facts = source_facts(source, chosen, probed["format"], formats,
                         len(probed["streams"]))
    warnings = list(facts["warnings"])
    if not facts["estimated"] and not facts["input_args"]:
        expected = _expected_frames(chosen, rate)
        if expected is not None:
            if expected > rate * (limit + 1):
                raise ValueError("DECODE_LIMIT")
            if expected * channels * 4 > LIMIT_BYTES:
                raise ValueError("DECODE_LIMIT")

    if len(info["original_basename"]) > 255:
        raise ValueError("BAD_BASENAME")
    _safe_basename(info["original_basename"])

    out.mkdir(parents=True, exist_ok=False)
    audio_path = out / "audio.wav"

    filters: list[str] = []
    fill = f"aresample=async=1:min_hard_comp={GAP_SECONDS}"
    timed = formats in _TIMED
    gaps = scan_gaps(
        fp, source, formats, index, str(chosen["codec_name"])) if timed else []
    # FFmpeg wertet TS-Spruenge ueber 10 s als neue Zeitbasis, nicht als
    # Luecke; und eine Luecke darf die Spur nicht ueber das Limit treiben.
    fillable = [g for g in gaps if formats != "mpegts" or g < 10.0]
    if sum(fillable) >= limit:
        fillable = []
    if len(fillable) < len(gaps):
        warnings.append(WARN_GAPS_KEPT)
    if fillable:
        warnings.append(WARN_GAPS_FILLED)
        filters.append(fill)
    downmix = None
    if source_channels > OUTPUT_CHANNELS_MAX:
        downmix, mix = downmix_filter(source_channels, chosen.get("channel_layout"))
        filters.append(mix)

    def _attempt(chain: list[str], tolerant: bool) -> dict:
        return _ffmpeg_to_wav(
            ff,
            fp,
            source,
            audio_path,
            formats=formats,
            stream_index=index,
            rate=rate,
            channels=channels,
            filters=",".join(chain) or None,
            input_args=facts["input_args"],
            limit_seconds=limit,
            tolerant=tolerant,
            timeout=tool_timeout(int(info["size_bytes"]), facts["duration"] or 0.0),
        )

    # Mit -ignore_length meldet FFmpeg das Dateiende immer als defektes Paket.
    unbounded = bool(facts["input_args"])
    try:
        observed = _attempt(filters, unbounded)
    except ValueError as exc:
        if str(exc) != "DECODE_FAILED" or unbounded:
            raise
        # Einzelne defekte Pakete (abgebrochene Aufnahme, Muell am Ende eines
        # MP3) machen den Rest nicht wertlos: lesbares Audio retten und melden.
        # Verlorene Pakete werden, wo Zeitstempel vorliegen, durch Stille ersetzt.
        audio_path.unlink(missing_ok=True)
        chain = filters if not timed or fill in filters else [fill, *filters]
        observed = _attempt(chain, True)
        if observed["frames"] < rate // 20:
            raise ValueError("DECODE_FAILED") from exc
        filters = chain
        warnings.append(WARN_DAMAGED)

    if facts["expected"] is not None and WARN_GAPS_KEPT not in warnings and (
            facts["expected"] - observed["frames"] / rate > facts["tolerance"]):
        warnings.append(WARN_SHORT)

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
        "limit_seconds": limit,
        "source_channels": source_channels,
        "start_time_ms": int(round(facts["start_time"] * 1000)),
        "filled_gap_count": len(fillable),
        "filled_gap_ms": int(round(sum(fillable) * 1000)),
    }
    if downmix is not None:
        decode_params["source_channel_layout"] = str(chosen.get("channel_layout") or "unknown")
        decode_params["downmix"] = downmix
    if filters:
        decode_params["filters"] = ",".join(filters)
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
        "warnings": [WARN_SEMANTIC, *warnings],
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
    observed2 = pcm_structure(audio_path)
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
        "start_time_seconds": facts["start_time"],
        "source_channels": source_channels,
        "warnings": warnings,
    }
