"""Import/Decode mit echten Dateien: Isolation, Formate, Zeitachse, Reparatur.

Jede Quelle wird mit dem gepinnten FFmpeg erzeugt und numerisch gegen das
bekannte Ausgangssignal geprueft; nichts am Importweg ist ersetzt, ausser wo
ein Test ausdruecklich einen Ausfall simuliert.
"""

from __future__ import annotations

import json
import struct
import subprocess
import time
import uuid
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from foley_engine import batch, cuts, ingest, library, requests
from foley_engine.lib import media
from foley_engine.lib.pcm_track import PcmTrack
from foley_engine.store import Project

REPO = Path(__file__).resolve().parents[2]
RPC = json.loads((REPO / "engine/contracts/rpc.json").read_text(encoding="utf-8"))
RATE = 48000


@pytest.fixture(scope="session")
def tools():
    local = REPO / ".local" / "tools.json"
    if not local.is_file():
        pytest.skip("repo/.local/tools.json fehlt")
    raw = json.loads(local.read_text(encoding="utf-8"))["tools"]
    return {k: raw[k]["path"] for k in ("ffmpeg", "ffprobe")}


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    p = Project.create(root, name="import")
    yield p
    p.close()


@pytest.fixture
def ff(tools):
    def run(*args):
        r = subprocess.run([tools["ffmpeg"], "-nostdin", "-v", "error", "-y",
                            *map(str, args)], capture_output=True)
        assert r.returncode == 0, r.stderr.decode("utf-8", "replace")[-600:]
    return run


def wav(path: Path, x, rate=RATE, *, declared=None) -> Path:
    """PCM16-WAV ohne Kanalmaske; ``declared`` faelscht die Datenlaenge."""
    x = np.asarray(x, dtype=np.float64)
    x = x[:, None] if x.ndim == 1 else x
    ch = x.shape[1]
    q = np.rint(x * 32767).astype("<i2").tobytes()
    size = len(q) if declared is None else declared
    path.write_bytes(
        b"RIFF" + struct.pack("<I", 36 + len(q) if declared is None else declared)
        + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, ch, rate, rate * ch * 2, ch * 2, 16)
        + b"data" + struct.pack("<I", size) + q)
    return path


def noise(n, ch=1, seed=0):
    return np.random.default_rng(seed).uniform(-0.8, 0.8, (n, ch))


def bursts(seconds, times, rate=RATE):
    """Kurze 1,5-kHz-Impulse an bekannten Zeiten."""
    x = np.zeros(int(seconds * rate))
    m = int(0.02 * rate)
    tone = 0.7 * np.sin(2 * np.pi * 1500 * np.arange(m) / rate) * np.hanning(m)
    for t in times:
        s = int(round(t * rate))
        x[s:s + m] += tone
    return x


def lag(ref, y):
    """Verschiebung (Samples) von ``y`` gegen ``ref``."""
    n = 1 << int(np.ceil(np.log2(len(ref) + len(y))))
    c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(ref, n)), n)
    k = int(np.argmax(c))
    return k if k < n // 2 else k - n


def call(p, tools, method, **q):
    if method == "import.commit":
        q.setdefault("mutation_token", uuid.uuid4().hex)
    out = ingest.handle(p, tools, method, q)
    jsonschema.validate(out, RPC[method]["result"])
    return out


def commit(p, tools, *paths, **q):
    return call(p, tools, "import.commit", paths=[str(x) for x in paths], **q)


def preview(p, tools, *paths, **q):
    return call(p, tools, "import.preview", paths=[str(x) for x in paths], **q)


def one(p, tools, path, **q):
    out = commit(p, tools, path, **q)
    assert out["errors"] == [], out["errors"]
    return out["items"][0]


def audio_path(p, item):
    rel = p.db.execute("SELECT relative_audio_path FROM artifact WHERE id=?",
                       (item["artifact_id"],)).fetchone()[0]
    return Path(p.root) / rel


def pcm(p, item):
    t = PcmTrack(audio_path(p, item))
    return t.read(0, t.frames)


def codes(out):
    return [e["code"] for e in out["errors"]]


def count(p, table):
    return p.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def assert_no_residue(p):
    """Jeder Ordner auf der Platte gehoert zu einer Zeile."""
    known = {str(r[0]).split("/")[1] for r in p.db.execute(
        "SELECT local_ref FROM source WHERE local_ref LIKE 'sources/%'")}
    assert {d.name for d in (Path(p.root) / "sources").iterdir()} == known
    known = {str(r[0]).split("/")[1] for r in p.db.execute(
        "SELECT relative_audio_path FROM artifact")}
    assert {d.name for d in (Path(p.root) / "artifacts").iterdir()} == known


# ---------------------------------------------------------------------------
# 1 / 3: Isolation, keine Reste, Wiederholung
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("failure,code", [
    (jsonschema.ValidationError("x"), "SIDECAR_INVALID"),
    (subprocess.TimeoutExpired("ffmpeg", 1), "TOOL_TIMEOUT"),
    (OSError(28, "voll"), "DISK_FULL"),
    (RuntimeError("C:/geheim"), "IMPORT_FAILED"),
])
def test_bad_file_does_not_cost_the_good_ones(project, tools, tmp_path, monkeypatch,
                                              failure, code):
    good = [wav(tmp_path / f"{n}.wav", noise(4800, seed=i)) for i, n in enumerate("ac")]
    bad = wav(tmp_path / "b.wav", noise(4800, seed=9))
    real = media.decode

    def decode(*a, original_basename=None, **k):
        out = real(*a, original_basename=original_basename, **k)
        if original_basename == "b.wav":
            raise failure
        return out

    monkeypatch.setattr(media, "decode", decode)
    out = commit(project, tools, good[0], bad, good[1])
    assert [i["basename"] for i in out["items"]] == ["a.wav", "c.wav"]
    assert out["errors"] == [{"basename": "b.wav", "code": code}]
    assert (count(project, "source"), count(project, "track"),
            count(project, "source_alias"), count(project, "assignment")) == (2, 2, 2, 2)
    assert_no_residue(project)

    monkeypatch.undo()
    assert one(project, tools, bad)["frames"] == 4800
    assert count(project, "track") == 3


def test_store_failure_leaves_no_files(project, tools, tmp_path, monkeypatch):
    f = wav(tmp_path / "a.wav", noise(4800))
    monkeypatch.setattr("foley_engine.store.RECEIPT_LIMIT", 1)
    with pytest.raises(Exception, match="RECEIPT_LIMIT|zu gross"):
        commit(project, tools, f)
    assert count(project, "source") == 0
    assert_no_residue(project)


@pytest.mark.parametrize("mode", ["copy", "reference"])
def test_source_row_without_track_is_completed(project, tools, tmp_path, mode):
    """Altprojekte enthalten Quellen, deren erster Import gescheitert war."""
    f = wav(tmp_path / "a.wav", noise(4800))
    first = one(project, tools, f, copy_mode=mode)
    for sql in ("DELETE FROM assignment", "DELETE FROM artifact", "DELETE FROM track"):
        project.db.execute(sql)
    again = one(project, tools, f, copy_mode=mode)
    assert again["source_id"] == first["source_id"]
    assert np.allclose(pcm(project, again), noise(4800), atol=2e-4)


def test_damaged_track_is_decoded_again(project, tools, tmp_path):
    f = wav(tmp_path / "a.wav", noise(4800))
    first = one(project, tools, f)
    audio_path(project, first).write_bytes(b"kaputt")
    again = one(project, tools, f)
    assert again["assignment_id"] == first["assignment_id"]
    assert again["track_id"] != first["track_id"]
    listed = call(project, tools, "tracks.list")["items"]
    assert [t["track_id"] for t in listed] == [again["track_id"]]


# ---------------------------------------------------------------------------
# 2: Zeitlimits
# ---------------------------------------------------------------------------

def test_tool_timeouts_scale_and_have_a_code(monkeypatch, tools):
    assert media.tool_timeout() >= 120
    assert media.tool_timeout(4 << 30, 3600) > 7200
    assert media.tool_timeout(1 << 50) == media.DECODE_TIMEOUT_SECONDS
    with pytest.raises(ValueError, match="TOOL_TIMEOUT"):
        media.run(tools["ffmpeg"], "-version", timeout=0.0001)
    media._ffver(tools["ffmpeg"])
    monkeypatch.setattr(media.subprocess, "run", None)
    assert media._ffver(tools["ffmpeg"]).startswith("ffmpeg version")


def test_hanging_decoder_is_stopped(tools, tmp_path):
    """Das Limit greift, obwohl das Lesen von stderr blockiert."""
    f = wav(tmp_path / "a.wav", noise(4800))
    with pytest.raises(ValueError, match="DECODE_TIMEOUT"):
        media._ffmpeg_to_wav(
            tools["ffmpeg"], tools["ffprobe"], f, tmp_path / "o.wav", formats="wav",
            stream_index=0, rate=RATE, channels=1, timeout=1,
            input_args=("-readrate", "0.001", "-stream_loop", "-1"))


# ---------------------------------------------------------------------------
# 9: Formate, Priming
# ---------------------------------------------------------------------------

FORMATS = {
    "wav": ["-c:a", "pcm_s24le"], "flac": ["-c:a", "flac"],
    "mp3": ["-c:a", "libmp3lame"], "ogg": ["-c:a", "libvorbis"],
    "opus": ["-c:a", "libopus"], "m4a": ["-c:a", "aac"], "aac": ["-c:a", "aac"],
    "aif": ["-c:a", "pcm_s16be", "-f", "aiff"], "aiff": ["-c:a", "pcm_s24be"],
    "mp4": ["-c:a", "aac"], "mov": ["-c:a", "pcm_s16le"], "mkv": ["-c:a", "flac"],
    "webm": ["-c:a", "libopus"], "avi": ["-c:a", "pcm_s16le"],
    "m4v": ["-c:a", "aac", "-f", "mp4"], "mts": ["-c:a", "ac3", "-f", "mpegts"],
    "m2ts": ["-c:a", "ac3", "-f", "mpegts"],
}
VIDEO = {"mp4": "mpeg4", "mov": "mpeg4", "mkv": "mpeg4", "webm": "libvpx",
         "avi": "mpeg4", "m4v": "mpeg4", "mts": "mpeg2video", "m2ts": "mpeg2video"}


def test_extension_list_is_the_tested_one():
    assert set(media.SUPPORTED_EXTENSIONS) == {"." + e for e in FORMATS}
    assert ingest.EXT_SUPPORTED == frozenset(media.SUPPORTED_EXTENSIONS)


def test_every_format_imports_in_sync(project, tools, tmp_path, ff):
    x = bursts(2.0, (0.25, 0.8, 1.1, 1.7))
    ref = wav(tmp_path / "ref.wav", x)
    src = tmp_path / "in"
    src.mkdir()
    for ext, codec in FORMATS.items():
        pre = (["-f", "lavfi", "-i", "color=c=black:s=64x64:r=25:d=2"] if ext in VIDEO else [])
        vid = ["-c:v", VIDEO[ext]] if ext in VIDEO else []
        ff(*pre, "-i", ref, *vid, *codec, src / f"t.{ext}")
    seen = preview(project, tools, src)
    assert seen["errors"] == []
    assert {i["basename"] for i in seen["items"]} == {f"t.{e}" for e in FORMATS}
    out = commit(project, tools, src)
    assert out["errors"] == []
    report = {}
    for item in out["items"]:
        y = pcm(project, item)[:, 0]
        shift = lag(x, y) + round(item["start_time_seconds"] * RATE)
        report[item["basename"]] = (shift, len(y) - len(x), item["warnings"])
    print(report)
    for name, (shift, extra, warnings) in report.items():
        # Rohes ADTS-AAC traegt keine Priming-Angabe: genau ein Paket Vorlauf.
        # MPEG-TS/AC-3: 256 Samples Vorlauf des Encoders.
        allowed = {"t.aac": 1024, "t.mts": 256, "t.m2ts": 256}.get(name, 2)
        assert abs(shift) <= allowed, report
        assert -2 <= extra <= 2048, report
        assert warnings == [], report


# ---------------------------------------------------------------------------
# 7 / 8: hohe Raten, Mehrkanal
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("rate,ch", [(96000, 1), (96000, 2), (192000, 2)])
def test_waveform_above_48k(project, tools, tmp_path, rate, ch):
    x = noise(rate // 4 + 7, ch, 3)
    item = one(project, tools, wav(tmp_path / "hi.wav", x, rate))
    y = pcm(project, item)
    out = library._media_peaks(project, {
        "artifact_id": item["artifact_id"], "start_frame": 100,
        "end_frame_exclusive": item["frames"], "bins": 200})
    jsonschema.validate(out, RPC["media.peaks"]["result"])
    assert (out["rate"], out["channels"]) == (rate, ch)
    assert (out["bin_starts"][0], out["bin_ends"][-1]) == (100, item["frames"])
    for i, (a, b) in enumerate(zip(out["bin_starts"], out["bin_ends"])):
        assert out["min"][i] == pytest.approx(y[a:b].min())
        assert out["max"][i] == pytest.approx(y[a:b].max())


def test_declared_surround_uses_normalized_standard_downmix(project, tools, tmp_path, ff):
    x = noise(9600, 6, 4)
    raw = tmp_path / "raw.f32"
    raw.write_bytes(x.astype("<f4").tobytes())
    f = tmp_path / "cam.wav"
    ff("-f", "f32le", "-ar", RATE, "-ch_layout", "5.1", "-i", raw, "-c:a", "pcm_f32le", f)
    seen = preview(project, tools, f)["items"][0]
    assert seen["warnings"] == [media.WARN_DOWNMIX]
    assert (seen["audio_streams"][0]["channels"],
            seen["audio_streams"][0]["channel_layout"]) == (6, "5.1")
    item = one(project, tools, f)
    assert (item["channels"], item["source_channels"]) == (2, 6)
    assert item["warnings"] == [media.WARN_DOWNMIX]
    g = 1 / (1 + 2 * np.sqrt(0.5))
    fl, fr, fc, _lfe, bl, br = x.T
    want = g * np.stack([fl + np.sqrt(.5) * (fc + bl), fr + np.sqrt(.5) * (fc + br)], 1)
    assert np.abs(pcm(project, item) - want).max() < 1e-4
    side = json.loads((audio_path(project, item).parent
                       / "audio.wav.provenance.json").read_text(encoding="utf-8"))
    params = side["operations"][0]["params"]
    assert (params["source_channels"], params["channels"], params["downmix"],
            params["source_channel_layout"]) == (6, 2, "standard_normalized", "5.1")


@pytest.mark.parametrize("ch", [3, 4, 6, 10])
def test_recorder_polywav_loses_no_channel(project, tools, tmp_path, ch):
    """Ohne Kanalmaske ist Kanal 4 ein Mikrofon und kein LFE."""
    x = noise(9600, ch, ch)
    item = one(project, tools, wav(tmp_path / "poly.wav", x))
    y = pcm(project, item)
    assert y.shape == (9600, 2)
    assert np.abs(y - x.mean(axis=1, keepdims=True)).max() < 2e-4
    assert item["source_channels"] == ch


# ---------------------------------------------------------------------------
# 4: mehrere Tonspuren
# ---------------------------------------------------------------------------

def test_second_stream_of_imported_file(project, tools, tmp_path, ff):
    a, b = noise(9600, 1, 1), noise(9600, 2, 2)
    f = tmp_path / "multi.mkv"
    ff("-f", "lavfi", "-i", "color=c=black:s=64x64:r=25:d=0.2",
       "-i", wav(tmp_path / "a.wav", a), "-i", wav(tmp_path / "b.wav", b),
       "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "mpeg4", "-c:a", "pcm_s16le",
       "-metadata:s:a:0", "language=ger", "-metadata:s:a:1", "title=Boom", f)
    seen = preview(project, tools, f)
    assert seen["errors"] == []
    item = seen["items"][0]
    assert item["selected_stream_index"] == 1
    assert item["warnings"] == [media.WARN_FIRST_STREAM]
    s1, s2 = item["audio_streams"]
    assert (s1["index"], s1["channels"], s1["language"], s1["title"]) == (1, 1, "ger", None)
    assert (s2["index"], s2["channels"], s2["codec"], s2["sample_rate"], s2["title"]) == (
        2, 2, "pcm_s16le", RATE, "Boom")
    assert preview(project, tools, f, stream_index=2)["items"][0]["warnings"] == []
    assert codes(preview(project, tools, f, stream_index=0)) == ["STREAM_UNSUPPORTED"]

    first = one(project, tools, f)
    assert (first["stream_index"], first["warnings"]) == (1, [media.WARN_FIRST_STREAM])
    second = one(project, tools, f, stream_index=2)
    assert second["warnings"] == []
    assert first["source_id"] == second["source_id"]
    assert np.abs(pcm(project, first) - a).max() < 1e-4
    assert np.abs(pcm(project, second) - b).max() < 1e-4
    listed = call(project, tools, "tracks.list")["items"]
    assert [(t["stream_index"], t["channels"], t["versions"]) for t in listed] == [
        (1, 1, 1), (2, 2, 1)]


# ---------------------------------------------------------------------------
# 5 / 6: Zeitachse
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ext,codec,vcodec", [
    ("mkv", "pcm_s16le", "mpeg4"), ("mkv", "aac", "mpeg4"), ("mp4", "aac", "mpeg4"),
    ("mov", "pcm_s16le", "mpeg4"), ("mts", "ac3", "mpeg2video")])
def test_late_audio_keeps_its_offset(project, tools, tmp_path, ff, ext, codec, vcodec):
    x = bursts(2.0, (0.25, 0.8, 1.1, 1.7))
    f = tmp_path / f"late.{ext}"
    ff("-f", "lavfi", "-i", "color=c=black:s=64x64:r=25:d=3", "-itsoffset", "0.5",
       "-i", wav(tmp_path / "r.wav", x), "-map", "0:v", "-map", "1:a",
       "-c:v", vcodec, "-c:a", codec, *(["-f", "mpegts"] if ext == "mts" else []), f)
    item = one(project, tools, f)
    y = pcm(project, item)[:, 0]
    # Position im Track + gespeicherter Versatz = wahre Zeit in der Datei.
    true = lag(x, y) / RATE + item["start_time_seconds"]
    print(ext, codec, item["start_time_seconds"], lag(x, y), true, item["warnings"])
    assert true == pytest.approx(0.5, abs=0.006)
    assert item["warnings"] == [media.WARN_STARTS_LATE]
    listed = call(project, tools, "tracks.list")["items"][0]
    assert listed["start_time_seconds"] == item["start_time_seconds"]
    assert listed["warnings"] == item["warnings"]


@pytest.mark.parametrize("ext,codec", [("mkv", "pcm_s16le"), ("mp4", "aac"), ("mkv", "aac")])
def test_timestamp_hole_stays_silence(project, tools, tmp_path, ff, ext, codec):
    x = bursts(4.0, (0.25, 1.0, 1.75, 2.5, 3.5))
    f = tmp_path / f"gap.{ext}"
    ff("-i", wav(tmp_path / "r.wav", x), "-c:a", codec, "-bsf:a",
       "setts=pts='if(gte(PTS*TB,2),PTS+1/TB,PTS)':dts='if(gte(DTS*TB,2),DTS+1/TB,DTS)'", f)
    item = one(project, tools, f)
    assert item["warnings"] == [media.WARN_GAPS_FILLED]
    assert abs(item["frames"] - 5 * RATE) <= 2048
    y = pcm(project, item)[:, 0]
    want = bursts(5.0, (0.25, 1.0, 1.75, 3.5, 4.5))
    cut = int(2.2 * RATE)
    print(ext, codec, item["frames"], lag(want[:cut], y[:cut]), lag(want[cut:], y[cut:]))
    assert abs(lag(want[:cut], y[:cut])) <= 2
    assert abs(lag(want[cut:], y[cut:])) <= RATE // 1000  # mkv: ms-Zeitstempel
    assert np.abs(y[int(2.2 * RATE):int(2.9 * RATE)]).max() < 1e-3


def test_truncated_files_are_imported_and_reported(project, tools, tmp_path, ff):
    x = noise(3 * RATE, 1, 5)
    ref = wav(tmp_path / "ref.wav", x)
    src = tmp_path / "in"
    src.mkdir()
    for name, args in (("t.mkv", ["-c:a", "aac"]), ("t.flac", ["-c:a", "flac"]),
                       ("t.m4a", ["-c:a", "aac", "-movflags", "+faststart"]),
                       ("t.mp3", ["-c:a", "libmp3lame"])):
        ff("-i", ref, *args, tmp_path / name)
        raw = (tmp_path / name).read_bytes()
        (src / name).write_bytes(raw[:len(raw) // 2])
    raw = ref.read_bytes()
    (src / "t.wav").write_bytes(raw[:len(raw) // 2 + 1])
    out = commit(project, tools, src)
    assert out["errors"] == []
    for item in out["items"]:
        print(item["basename"], item["frames"], item["warnings"])
        assert media.WARN_SHORT in item["warnings"]
        assert 0.3 * len(x) < item["frames"] < 0.6 * len(x)


def test_garbage_is_still_rejected(project, tools, tmp_path):
    for i, ext in enumerate(("mp3", "wav", "mkv", "aac", "flac", "mts")):
        (tmp_path / f"g{i}.{ext}").write_bytes(bytes(range(7, 200)) * 40)
    files = sorted(tmp_path.glob("g*"))
    out = commit(project, tools, *files)
    assert out["items"] == [] and len(out["errors"]) == len(files)
    assert_no_residue(project)


# ---------------------------------------------------------------------------
# 14: unfertige WAV-Header, Versionen
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("declared", [0, 0xFFFFFFFF])
def test_unfinished_wav_header(project, tools, tmp_path, declared):
    x = noise(RATE, 2, 6)
    f = wav(tmp_path / "crash.wav", x, declared=declared)
    seen = preview(project, tools, f)
    assert seen["errors"] == []
    assert seen["items"][0]["duration_seconds"] == pytest.approx(1.0)
    item = one(project, tools, f)
    assert item["warnings"] == [media.WARN_WAV_HEADER]
    assert np.abs(pcm(project, item) - x).max() < 1e-4


def test_changed_source_is_distinguishable(project, tools, tmp_path):
    f = wav(tmp_path / "take.wav", noise(4800, seed=1))
    one(project, tools, f)
    one(project, tools, wav(tmp_path / "other.wav", noise(4800, seed=3)))
    wav(f, noise(4800, seed=2))
    one(project, tools, f)
    listed = call(project, tools, "tracks.list")["items"]
    assert [(t["basename"], t["version"], t["versions"]) for t in listed] == [
        ("take.wav", 1, 2), ("other.wav", 1, 1), ("take.wav", 2, 2)]
    assert call(project, tools, "tracks.list", limit=1, offset=2)["items"][0]["version"] == 2


# ---------------------------------------------------------------------------
# 10: verschobene/geaenderte Referenz
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["copy", "reference"])
@pytest.mark.parametrize("change", ["moved", "overwritten"])
def test_stale_reference_is_relinked(project, tools, tmp_path, mode, change):
    x = noise(4800, seed=1)
    old = wav(tmp_path / "old.wav", x)
    first = one(project, tools, old, copy_mode="reference")
    new = tmp_path / "new.wav"
    new.write_bytes(old.read_bytes())
    if change == "moved":
        old.unlink()
    else:
        wav(old, noise(4800, seed=2))
    item = one(project, tools, new, copy_mode=mode)
    assert item["source_id"] == first["source_id"]
    assert item["track_id"] == first["track_id"]
    assert item["warnings"] == ["SOURCE_RELINKED"]
    row = project.db.execute("SELECT mode,local_ref FROM source").fetchone()
    assert row["mode"] == mode
    disk = Path(project.root) / row["local_ref"]
    assert disk.read_bytes() == new.read_bytes()
    if mode == "reference":
        assert disk == new
    assert one(project, tools, new, copy_mode=mode)["warnings"] == []


# ---------------------------------------------------------------------------
# 11 / 12 / 13: Laengenlimit, Speicher, Name in der Provenance
# ---------------------------------------------------------------------------

def test_length_limit_is_checked_before_copying(project, tools, tmp_path, monkeypatch):
    assert ingest.SCHEMA_SECONDS_LIMIT == 3600
    monkeypatch.setattr(ingest, "SCHEMA_SECONDS_LIMIT", 1)
    long = wav(tmp_path / "long.wav", noise(RATE + 4800))
    monkeypatch.setattr(ingest, "_stage_and_publish",
                        lambda *a, **k: pytest.fail("kopiert vor der Laengenpruefung"))
    assert codes(preview(project, tools, long)) == ["DECODE_LIMIT"]
    assert codes(commit(project, tools, long)) == ["DECODE_LIMIT"]
    assert_no_residue(project)


def test_unknown_length_stops_at_the_limit(project, tools, tmp_path, ff, monkeypatch):
    """ADTS nennt keine Dauer: der Decode selbst bricht ab und raeumt auf."""
    f = tmp_path / "long.aac"
    ff("-i", wav(tmp_path / "r.wav", noise(4 * RATE)), "-c:a", "aac", f)
    monkeypatch.setattr(ingest, "SCHEMA_SECONDS_LIMIT", 1)
    assert codes(commit(project, tools, f)) == ["DECODE_LIMIT"]
    assert_no_residue(project)


def test_import_never_loads_the_whole_track(project, tools, tmp_path, monkeypatch):
    x = noise(3 * media.VERIFY_BLOCK_FRAMES + 5, 1, 7)
    f = wav(tmp_path / "a.wav", x)
    largest = []
    real = PcmTrack._raw

    def raw(self, start, end):
        largest.append(end - start)
        return real(self, start, end)

    monkeypatch.setattr(PcmTrack, "_raw", raw)
    monkeypatch.setattr(media, "inspect_pcm", lambda *a: pytest.fail("ganze Spur geladen"))
    item = one(project, tools, f)
    assert item["frames"] == len(x)
    assert max(largest) <= media.VERIFY_BLOCK_FRAMES


def test_nan_beyond_the_first_block_is_found(tmp_path):
    x = np.zeros(media.VERIFY_BLOCK_FRAMES + 10, dtype="<f4")
    x[-1] = np.nan
    f = tmp_path / "n.wav"
    f.write_bytes(b"RIFF" + struct.pack("<I", 36 + x.nbytes) + b"WAVEfmt "
                  + struct.pack("<IHHIIHH", 16, 3, 1, RATE, RATE * 4, 4, 32)
                  + b"data" + struct.pack("<I", x.nbytes) + x.tobytes())
    with pytest.raises(ValueError, match="REFERENCE_DURATION_OR_SIGNAL_LIMIT"):
        media.verify_pcm(f)


def test_sidecar_names_the_users_file(project, tools, tmp_path):
    item = one(project, tools, wav(tmp_path / "Tür zu 01.wav", noise(4800)))
    side = audio_path(project, item).parent / "audio.wav.provenance.json"
    meta = json.loads(side.read_text(encoding="utf-8"))
    assert meta["source"]["original_basename"] == "Tür zu 01.wav"


# ---------------------------------------------------------------------------
# 15 / 16: Suche und Reihenfolge der Kandidaten
# ---------------------------------------------------------------------------

def _candidate(p, item, start, variant):
    now = "2026-01-01T00:00:00+00:00"
    cid, rid = str(uuid.uuid4()), str(uuid.uuid4())
    columns = {r[1] for r in p.db.execute("PRAGMA table_info(candidate)")}
    row = {"id": cid, "assignment_id": item["assignment_id"], "lifecycle": "active",
           "state_version": 0, "current_revision_id": None, "variant_no": variant,
           "name_namespace": "n" + item["assignment_id"], "created_at": now}
    row = {k: v for k, v in row.items() if k in columns}
    p.db.execute(f"INSERT INTO candidate({','.join(row)}) "
                 f"VALUES({','.join('?' * len(row))})", tuple(row.values()))
    columns = {r[1] for r in p.db.execute("PRAGMA table_info(revision)")}
    row = {"id": rid, "candidate_id": cid, "revision_no": 1, "origin": "auto",
           "track_id": item["track_id"], "start_frame": start,
           "end_frame_exclusive": start + 100, "recipe_hash": "a" * 64,
           "render_recipe_hash": "a" * 64, "recipe_json": '{"format": "wav24", "fade_ms": 5}', "created_at": now}
    row = {k: v for k, v in row.items() if k in columns}
    p.db.execute(f"INSERT INTO revision({','.join(row)}) "
                 f"VALUES({','.join('?' * len(row))})", tuple(row.values()))
    p.db.execute("UPDATE candidate SET current_revision_id=? WHERE id=?", (rid, cid))
    return cid


def test_candidates_follow_the_recording_and_search_folds_case(project, tools, tmp_path):
    names = ["z_erste.wav", "Über.wav", "a_letzte.wav", "Straße.wav"]
    want = []
    for i, name in enumerate(names):
        item = one(project, tools, wav(tmp_path / name, noise(4800, seed=i)))
        late = _candidate(project, item, 3000, 1)
        early = _candidate(project, item, 100, 2)
        want += [early, late]

    def listing(**q):
        return [c["candidate_id"] for c in library._list(project.db, q)["items"]]

    assert listing() == want
    assert listing(limit=3, offset=2) == want[2:5]
    for term in ("Über", "über", "ÜBER", "u\u0308ber"):
        assert listing(search=term) == want[2:4], term
    assert listing(search="STRASSE") == want[6:8]
    assert listing(search="nichts") == []
    assert library._list(project.db, {"search": "über"})["counts"]["total"] == 2


def test_candidate_of_second_stream_gets_its_own_track(project, tools, tmp_path, ff):
    f = tmp_path / "two.mkv"
    ff("-i", wav(tmp_path / "a.wav", noise(4800, seed=1)),
       "-i", wav(tmp_path / "b.wav", noise(4800, seed=2)),
       "-map", "0:a", "-map", "1:a", "-c:a", "pcm_s16le", f)
    one(project, tools, f, stream_index=0)
    second = one(project, tools, f, stream_index=1)
    _candidate(project, second, 0, 1)
    dto = library._list(project.db, {})["items"][0]
    want = {"format": "wav24", "fade_ms": 5}
    assert dto["recipe"] == want
    assert library.detail(project, dto["candidate_id"])["recipe"] == want
    schema = json.loads((REPO / "engine/contracts/_shared/candidate.dto.json")
                        .read_text(encoding="utf-8"))
    # Der Testkandidat hat kein gerendertes Artefakt, also keinen Namen.
    jsonschema.validate({**dto, "name": "x.wav", "artifact_id": second["artifact_id"]}, schema)


def test_list_by_batch_shows_only_that_batch(project, tools, tmp_path):
    """Mehrere echte Stapel ueber dieselbe Quelle."""
    rng = np.random.default_rng(5)
    x = np.zeros(4 * RATE)
    for t in (0.5, 1.5, 2.5):
        n = int(0.15 * RATE)
        x[int(t * RATE):int(t * RATE) + n] = (
            0.6 * rng.uniform(-1, 1, n) * np.exp(-np.linspace(0, 6, n)))
    item = one(project, tools, wav(tmp_path / "take.wav", x))

    def run(profile):
        made = batch.handle(project, tools, "batch.create", {
            "assignment_ids": [item["assignment_id"]], "profile": profile,
            "mutation_token": uuid.uuid4().hex})
        q = {"batch_id": made["batch_id"]}
        batch.handle(project, tools, "batch.start", {**q, "mutation_token": uuid.uuid4().hex})
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline:
            batch.tick(project, tools)
            status = batch.handle(project, tools, "batch.status", q)
            if status["state"] in ("completed", "completed_with_issues"):
                return made["batch_id"], set(status["items"][0]["candidate_ids"])
            time.sleep(0.05)
        pytest.fail(f"Stapel nicht fertig: {status}")

    def listed(**q):
        out = library.handle(project, tools, "candidates.list", q)
        assert out["counts"]["total"] == out["total"] == len(out["items"])
        return {c["candidate_id"] for c in out["items"]}

    try:
        general, first = run("general")
        impulse, second = run("impulse")
        repeat, third = run("general")
    finally:
        batch.shutdown(project)
    print(len(first), len(second), len(third), len(listed()))
    assert len(first) >= 3 and second and first != second
    assert third == first  # identische Grenzen: wiederverwendet
    assert listed(batch_id=general) == first
    assert listed(batch_id=impulse) == second
    assert listed(batch_id=repeat) == third
    assert listed() == first | second


def test_renamed_clip_shows_and_finds_its_new_name(project, tools, tmp_path):
    x = np.zeros(RATE)
    x[4800:9600] = noise(4800, seed=8)[:, 0]
    item = one(project, tools, wav(tmp_path / "take.wav", x))
    for start in (4000, 5000):
        cuts.handle(project, tools, "editor.commit", {
            "assignment_id": item["assignment_id"], "track_id": item["track_id"],
            "start_frame": start, "end_frame_exclusive": start + 4000,
            "mutation_token": uuid.uuid4().hex})

    def listing(**q):
        return library.handle(project, tools, "candidates.list", q)["items"]

    clip, other = listing()
    old = clip["name"]
    assert old.startswith("take")
    shown = requests.handle(project, tools, "naming.preview", {
        "candidate_ids": [clip["candidate_id"]],
        "renames": [{"candidate_id": clip["candidate_id"], "base_stem": "Tür Knall"}]})
    requests.handle(project, tools, "naming.apply", {
        "preview_hash": shown["preview_hash"], "mutation_token": uuid.uuid4().hex,
        "items": [{"candidate_id": i["candidate_id"], "proposed_name": i["proposed_name"],
                   "expected_state_version": clip["state_version"]}
                  for i in shown["items"]]})
    renamed = next(c for c in listing() if c["candidate_id"] == clip["candidate_id"])
    assert renamed["name"].startswith("tuer_knall") and renamed["name"] != old
    assert library.detail(project, clip["candidate_id"])["name"] == renamed["name"]
    # Vollstaendiger Name, Teil und Schreibweise finden genau diesen Clip.
    for term in (renamed["name"], "tuer_knall", "TUER_"):
        assert [c["candidate_id"] for c in listing(search=term)] == [clip["candidate_id"]]
    # Der alte Clipname trifft nur noch den anderen Clip (hier per Endung,
    # weil "take" auch die Quelle heisst).
    assert [c["candidate_id"] for c in listing(search=other["name"])] == [
        other["candidate_id"]]
    assert listing(search=old) == []
