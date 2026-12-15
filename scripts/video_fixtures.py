"""Deterministischer Video-Fixture-Generator fuer Windows-Lasttests.

Erzeugt ``--count`` (Standard 500) kleine, echte MKV-Videos ``000.mkv`` bis
``N.mkv`` in einem neuen Verzeichnis unter ``repo/.local``. Alle Clips sind
unterschiedlich (andere PCM-Samples), rein synthetisch (Rauschen mit kurzem
Impuls am Sekundenanfang, danach Stille) und werden mit einem einzigen
FFmpeg-Segment-Muxer-Lauf in einem Subprozess geschrieben.

Verwendet ausschliesslich das per SHA-256 gepinnte Werkzeug aus
``repo/.local/tools.json``. Kein Netz, keine globale Installation.

Beispiel::

    python scripts/video_fixtures.py --out .local/video-load-500
    python scripts/video_fixtures.py --out .local/video-load-50 --count 50
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LOCAL = REPO / ".local"
TOOLS_JSON = LOCAL / "tools.json"

DEFAULT_COUNT = 500
MAX_COUNT = 5000

SEGMENT_SECONDS = 1
SEGMENTS_PER_CLIP = 1
DURATION_SECONDS = SEGMENT_SECONDS * SEGMENTS_PER_CLIP
WIDTH = 64
HEIGHT = 64
FPS = 10

SAMPLE_RATE = 48000
CHANNELS = 1
SAMPLE_WIDTH = 2
SAMPLES_PER_PACKET = 480
TOTAL_FRAMES = SAMPLE_RATE * DURATION_SECONDS

# Impuls: 30 ms Rauschburst bei 200 ms im Sekundenabschnitt, davor/danach Stille.
IMPULSE_OFFSET_FRAMES = int(SAMPLE_RATE * 0.2)
IMPULSE_FRAMES = int(SAMPLE_RATE * 0.03)
IMPULSE_PEAK = 18000

RUN_TIMEOUT = 3600
FFPROBE_TIMEOUT = 120
HASH_CHUNK = 1 << 20


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _load_tool(tools: dict, name: str) -> str:
    entry = tools.get(name)
    if isinstance(entry, dict):
        entry = entry.get("path")
    if not isinstance(entry, str) or not entry:
        raise RuntimeError(f"tools.json: Werkzeug '{name}' fehlt oder ungueltig")
    path = Path(entry)
    if not path.is_file():
        raise RuntimeError(f"tools.json: Werkzeug '{name}' nicht gefunden: {path}")
    return str(path)


def _load_tools() -> tuple[str, str]:
    if not TOOLS_JSON.is_file():
        raise RuntimeError(f"tools.json fehlt: {TOOLS_JSON}")
    try:
        doc = json.loads(TOOLS_JSON.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise RuntimeError(f"tools.json nicht lesbar: {exc}") from exc
    if not isinstance(doc, dict):
        raise RuntimeError("tools.json: Wurzel muss ein Objekt sein")
    raw = doc.get("tools")
    if not isinstance(raw, dict):
        raise RuntimeError("tools.json: 'tools' muss ein Objekt sein")

    ffmpeg = _load_tool(raw, "ffmpeg")
    ffprobe = _load_tool(raw, "ffprobe")

    for name, path_str in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe)):
        entry = raw.get(name)
        want = entry.get("sha256") if isinstance(entry, dict) else None
        if not isinstance(want, str) or len(want) != 64:
            raise RuntimeError(
                f"tools.json: SHA-256 fuer '{name}' fehlt (unter 'tools.{name}.sha256')"
            )
        actual = _sha256_file(Path(path_str))
        if actual.lower() != want.lower():
            raise RuntimeError(
                f"SHA-256-Pruefung fehlgeschlagen fuer {name}: "
                f"erwartet {want}, erhalten {actual}"
            )
    return ffmpeg, ffprobe


def _expected_names(count: int) -> list[str]:
    width = max(3, len(str(count - 1)))
    return [f"{i:0{width}d}.mkv" for i in range(count)]


def _write_pcm(path: Path, count: int) -> None:
    """Schreibt einen WAV-Strom: pro Sekunde ein Impuls + Stille.

    Clip i belegt den Segmentblock [i*TOTAL_FRAMES, (i+1)*TOTAL_FRAMES).
    Jedes Segment ist exakt 48000 Samples lang und damit ein Vielfaches von
    480 Samples (PCM-Paketausrichtung fuer den Segment-Muxer).
    """
    rng = random.Random(0xF01E7)
    silence_packet = b"\x00\x00" * SAMPLES_PER_PACKET
    packets_per_segment = SAMPLE_RATE // SAMPLES_PER_PACKET
    if IMPULSE_OFFSET_FRAMES % SAMPLES_PER_PACKET:
        raise RuntimeError("Impulsversatz nicht paketausgerichtet")
    if IMPULSE_FRAMES % SAMPLES_PER_PACKET:
        raise RuntimeError("Impulslaenge nicht paketausgerichtet")
    offset_packets = IMPULSE_OFFSET_FRAMES // SAMPLES_PER_PACKET
    impulse_packets = IMPULSE_FRAMES // SAMPLES_PER_PACKET

    with wave.open(str(path), "wb") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(SAMPLE_WIDTH)
        w.setframerate(SAMPLE_RATE)
        for _clip in range(count):
            for packet in range(packets_per_segment):
                if offset_packets <= packet < offset_packets + impulse_packets:
                    data = bytearray()
                    for _ in range(SAMPLES_PER_PACKET):
                        value = rng.randint(-IMPULSE_PEAK, IMPULSE_PEAK)
                        data += int(value).to_bytes(2, "little", signed=True)
                    w.writeframes(bytes(data))
                else:
                    w.writeframes(silence_packet)
            # Kein Zusatzsample: Segmentende ist exakt Clipgrenze.


def _run_ffmpeg(ffmpeg: str, wave_path: Path, out_dir: Path, count: int) -> None:
    pattern = str(out_dir / "%03d.mkv") if count <= 1000 else str(out_dir / "%04d.mkv")
    total_seconds = count * DURATION_SECONDS
    cmd = [
        ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c=black:s={WIDTH}x{HEIGHT}:r={FPS}",
        "-i", str(wave_path),
        "-t", str(total_seconds),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "ffv1", "-pix_fmt", "gray", "-g", "1",
        "-c:a", "pcm_s16le",
        "-af", f"asetnsamples=n={SAMPLES_PER_PACKET}:p=1",
        "-f", "segment",
        "-segment_time", str(SEGMENT_SECONDS),
        "-segment_format", "matroska",
        "-segment_format_options", "reserve_index_space=0",
        "-reset_timestamps", "1",
        pattern,
    ]
    proc = subprocess.run(
        cmd, capture_output=True, timeout=RUN_TIMEOUT, check=False, shell=False
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg rc={proc.returncode}: "
            f"{proc.stderr.decode('utf-8', 'replace')[:2048]}"
        )


def _ffprobe_json(ffprobe: str, path: Path) -> dict:
    cmd = [
        ffprobe, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    proc = subprocess.run(
        cmd, capture_output=True, timeout=FFPROBE_TIMEOUT, check=False, shell=False
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"ffprobe rc={proc.returncode} ({path.name}): "
            f"{proc.stderr.decode('utf-8', 'replace')[:1024]}"
        )
    try:
        return json.loads(proc.stdout.decode("utf-8", "replace"))
    except ValueError as exc:
        raise RuntimeError(f"ffprobe lieferte kein JSON ({path.name})") from exc


def _validate_probe(doc: dict, name: str) -> dict:
    streams = doc.get("streams")
    if not isinstance(streams, list):
        raise RuntimeError(f"{name}: keine Streams im ffprobe-Ergebnis")
    video = [s for s in streams if s.get("codec_type") == "video"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if len(video) != 1:
        raise RuntimeError(f"{name}: erwartet 1 Videostream, gefunden {len(video)}")
    if len(audio) != 1:
        raise RuntimeError(f"{name}: erwartet 1 Audiostream, gefunden {len(audio)}")
    v = video[0]
    a = audio[0]
    if v.get("codec_name") != "ffv1":
        raise RuntimeError(f"{name}: Videocodec {v.get('codec_name')!r} != 'ffv1'")
    if int(v.get("width", 0)) != WIDTH or int(v.get("height", 0)) != HEIGHT:
        raise RuntimeError(f"{name}: Aufloesung {v.get('width')}x{v.get('height')} != {WIDTH}x{HEIGHT}")
    if v.get("pix_fmt") != "gray":
        raise RuntimeError(f"{name}: Pixelfomat {v.get('pix_fmt')!r} != 'gray'")
    if a.get("codec_name") != "pcm_s16le":
        raise RuntimeError(f"{name}: Audiocodec {a.get('codec_name')!r} != 'pcm_s16le'")
    if int(a.get("sample_rate", 0)) != SAMPLE_RATE:
        raise RuntimeError(f"{name}: Samplerate {a.get('sample_rate')} != {SAMPLE_RATE}")
    if int(a.get("channels", 0)) != CHANNELS:
        raise RuntimeError(f"{name}: Kanaele {a.get('channels')} != {CHANNELS}")
    fmt = doc.get("format") or {}
    duration = float(fmt.get("duration", 0.0) or 0.0)
    if abs(duration - DURATION_SECONDS) > 0.25:
        raise RuntimeError(
            f"{name}: Dauer {duration:.3f}s weicht von {DURATION_SECONDS}s ab"
        )
    return {
        "video_codec": v.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"),
        "width": int(v.get("width", 0)),
        "height": int(v.get("height", 0)),
        "audio_codec": a.get("codec_name"),
        "sample_rate": int(a.get("sample_rate", 0)),
        "channels": int(a.get("channels", 0)),
        "duration": round(duration, 3),
    }


def build(out: Path, count: int) -> Path:
    if count < 1 or count > MAX_COUNT:
        raise RuntimeError(f"--count muss zwischen 1 und {MAX_COUNT} liegen")
    out = out.resolve() if out.is_absolute() else (REPO / out).resolve()
    if out == LOCAL or LOCAL not in out.parents:
        raise RuntimeError(f"--out muss unterhalb von {LOCAL} liegen: {out}")
    if not LOCAL.is_dir():
        raise RuntimeError(f"Verzeichnis fehlt: {LOCAL}")
    if out.exists():
        raise RuntimeError(f"Zielverzeichnis existiert bereits: {out}")

    ffmpeg, ffprobe = _load_tools()

    with tempfile.TemporaryDirectory(prefix="foley-fixtures-", dir=str(LOCAL)) as tmp:
        wav = Path(tmp) / "signal.wav"
        _write_pcm(wav, count)
        out.mkdir(parents=True, exist_ok=False)
        _run_ffmpeg(ffmpeg, wav, out, count)

    expected = _expected_names(count)
    actual = sorted(p.name for p in out.iterdir())
    if actual != expected:
        raise RuntimeError(
            f"Dateiliste unerwartet: erwartet {len(expected)}, erhalten {len(actual)} "
            f"({actual[:5]} ... {actual[-5:]})"
        )

    digests: dict[str, str] = {}
    for name in expected:
        digests[name] = _sha256_file(out / name)
    if len(set(digests.values())) != count:
        raise RuntimeError("Clips sind nicht eindeutig (identische SHA-256)")

    entries: list[dict] = []
    for name in (expected[0], expected[-1]):
        meta = _validate_probe(_ffprobe_json(ffprobe, out / name), name)
        entries.append({"file": name, "sha256": digests[name], **meta})

    inventory = {
        "schema": 1,
        "count": count,
        "duration_seconds": DURATION_SECONDS,
        "video": {
            "codec": "ffv1",
            "pix_fmt": "gray",
            "width": WIDTH,
            "height": HEIGHT,
            "fps": FPS,
            "intra_only": True,
        },
        "audio": {
            "codec": "pcm_s16le",
            "sample_rate": SAMPLE_RATE,
            "channels": CHANNELS,
            "packet_frames": SAMPLES_PER_PACKET,
            "impulse_offset_frames": IMPULSE_OFFSET_FRAMES,
            "impulse_frames": IMPULSE_FRAMES,
        },
        "tool_sha256": {
            "ffmpeg": _sha256_file(Path(ffmpeg)),
            "ffprobe": _sha256_file(Path(ffprobe)),
        },
        "files_sha256": digests,
        "validated": entries,
    }
    inventory_path = out.parent / f"{out.name}.inventory.json"
    if inventory_path.exists():
        raise RuntimeError(f"Inventardatei existiert bereits: {inventory_path}")
    inventory_path.write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return inventory_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="video_fixtures.py",
        description="Deterministischer Video-Fixture-Satz fuer Lasttests.",
    )
    parser.add_argument(
        "--out", required=True,
        help="Neues Zielverzeichnis unterhalb von repo/.local (nur MKV-Dateien).",
    )
    parser.add_argument(
        "--count", type=int, default=DEFAULT_COUNT,
        help=f"Anzahl Clips (Standard {DEFAULT_COUNT}).",
    )
    args = parser.parse_args(argv)
    try:
        inventory_path = build(Path(args.out), args.count)
    except RuntimeError as exc:
        print(f"FEHLER: {exc}", file=sys.stderr)
        return 2
    print(f"{args.count} Clips erzeugt. Inventar: {inventory_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
