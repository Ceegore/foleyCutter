"""End to end against ground truth: real controller process, real FFmpeg.

A recording with known events goes in; the test follows it through import,
automatic detection, review and export and checks the files that land on disk
against the source, sample for sample. This is the path a user takes, and the
one the unit suites could not vouch for: they exercised every line with
one-second fixtures while a batch over any real recording never started, a cut
from a source longer than 30 s was refused, and every clip needed a warning
ticked before it could be accepted.

No mocks. Scenes come from ``test_segment_ground_truth``.
"""
from __future__ import annotations

import tempfile
import time
import uuid
import wave
from pathlib import Path

import numpy as np
import pytest

from test_rpc_product import ControllerProcess, _load_tools
from test_segment_ground_truth import RATE, Take, hit, sustained

TERMINAL = ("completed", "completed_with_issues", "cancelled", "interrupted")
FADE_IN, FADE_OUT = RATE * 2 // 1000, RATE * 5 // 1000


def write_wav24(path: Path, audio: np.ndarray, rate: int) -> np.ndarray:
    """Write 24-bit PCM and return exactly what was written, as floats."""
    q = np.clip(np.rint(audio.astype(np.float64) * 2 ** 23), -2 ** 23, 2 ** 23 - 1).astype("<i4")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(q.shape[1])
        w.setsampwidth(3)
        w.setframerate(rate)
        w.writeframes(q.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
    return q.astype(np.float64) / 2 ** 23


def read_wav24(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 3, path
        rate, channels = w.getframerate(), w.getnchannels()
        raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, 3).astype(np.int32)
    v = raw[:, 0] | (raw[:, 1] << 8) | (raw[:, 2] << 16)
    v = np.where(v >= 2 ** 23, v - 2 ** 24, v)
    return (v / 2 ** 23).reshape(-1, channels), rate


class Session:
    """One controller process with an open project."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.ctl = ControllerProcess()
        self.ctl.ok("hello", {"protocol_version": 1})
        self.ctl.ok("project.create", {"root": str(tmp / "project"), "name": "ground-truth"})

    def close(self) -> None:
        self.ctl.close()

    def import_file(self, path: Path) -> dict:
        res = self.ctl.ok("import.commit", {"paths": [str(path)], "copy_mode": "copy",
                                            "recurse": False,
                                            "mutation_token": "imp-" + uuid.uuid4().hex})
        assert not res["errors"], res["errors"]
        return res["items"][0]

    def detect(self, assignment_ids: list[str], profile: str = "general",
               timeout_s: float = 420.0) -> dict:
        created = self.ctl.ok("batch.create", {"assignment_ids": assignment_ids, "profile": profile,
                                               "mutation_token": "bc-" + uuid.uuid4().hex})
        self.ctl.ok("batch.start", {"batch_id": created["batch_id"],
                                    "mutation_token": "bs-" + uuid.uuid4().hex})
        deadline = time.monotonic() + timeout_s
        while True:
            status = self.ctl.ok("batch.status", {"batch_id": created["batch_id"]})
            if status["state"] in TERMINAL:
                return status
            assert time.monotonic() < deadline, f"batch did not finish: {status}"
            time.sleep(1.0)

    def clips(self, assignment_id: str | None = None) -> list[dict]:
        out, offset = [], 0
        while True:
            params = {"limit": 200, "offset": offset}
            if assignment_id:
                params["assignment_id"] = assignment_id
            page = self.ctl.ok("candidates.list", params)["items"]
            out += page
            if len(page) < 200:
                return sorted(out, key=lambda c: c["start_frame"])
            offset += 200

    def accept(self, clip: dict) -> None:
        self.ctl.ok("review.set", {"candidate_id": clip["candidate_id"],
                                   "revision_id": clip["revision_id"],
                                   "expected_state_version": clip["state_version"],
                                   "decision": "accepted", "ack": clip["warnings"],
                                   "mutation_token": "rv-" + uuid.uuid4().hex})

    def export(self, clips: list[dict]) -> dict[str, Path]:
        target = self.tmp / ("export-" + uuid.uuid4().hex[:6])
        target.mkdir()
        ids = [c["candidate_id"] for c in clips]
        preview = self.ctl.ok("export.preview", {"candidate_ids": ids, "target": str(target),
                                                 "kind": "folder", "mode": "full"})
        assert not preview["blocked"], preview["blocked"]
        done = self.ctl.ok("export.start", {"candidate_ids": ids, "target": str(target),
                                            "kind": "folder", "mode": "full",
                                            "preview_hash": preview["preview_hash"],
                                            "mutation_token": "ex-" + uuid.uuid4().hex})
        assert done["verified"] is True, done
        return {p.name: p for p in (target / done["name"]).rglob("*.wav")}


@pytest.fixture()
def session():
    _load_tools()
    s = Session(Path(tempfile.mkdtemp(prefix="foley-gt-")))
    yield s
    s.close()


def assert_clip_is_the_source(exported: np.ndarray, source_slice: np.ndarray, name: str) -> None:
    """Between the automatic fades the file is the source, bit for bit at
    24 bit; the edges are faded to zero and never louder than the source."""
    assert exported.shape == source_slice.shape, name
    body = slice(FADE_IN, len(exported) - FADE_OUT)
    assert np.max(np.abs(exported[body] - source_slice[body])) <= 2 ** -23, name
    assert not exported[0].any() and not exported[-1].any(), name
    assert np.all(np.abs(exported[:FADE_IN]) <= np.abs(source_slice[:FADE_IN]) + 2 ** -23), name
    assert np.all(np.abs(exported[-FADE_OUT:]) <= np.abs(source_slice[-FADE_OUT:]) + 2 ** -23), name


def test_footsteps_take_from_import_to_exported_files(session):
    """Ten heel-and-toe footsteps: ten clips, named after the source, no
    warnings to tick, exported files equal to the source."""
    take = Take(8.0, noise_db=-58, seed=13)
    for i in range(10):
        heel, toe = hit(take.rng, 25, -8), hit(take.rng, 30, -12)
        gap = int(RATE * 0.13)
        step = np.zeros(gap + len(toe))
        step[:len(heel)] += heel
        step[gap:] += toe
        take.add(0.5 + i * 0.7, step)
    source = write_wav24(session.tmp / "Schritte Holz.wav", take.audio(), RATE)

    item = session.import_file(session.tmp / "Schritte Holz.wav")
    assert (item["rate"], item["frames"]) == (RATE, take.n)
    status = session.detect([item["assignment_id"]])
    assert status["state"] == "completed", status
    assert status["items"][0]["candidate_count"] == 10

    clips = session.clips()
    assert [c["name"] for c in clips] == [f"schritte_holz_v{n:03d}.wav" for n in range(1, 11)]
    for (onset, end), clip in zip(take.events, clips):
        lead_ms = (onset - clip["start_frame"]) / RATE * 1000
        assert -1.0 <= lead_ms <= 12.0, lead_ms
        assert clip["end_frame_exclusive"] >= end
        assert clip["warnings"] == [] and clip["decision"] == "unreviewed"
        session.accept(clip)

    files = session.export(clips)
    assert sorted(files) == [c["name"] for c in clips]
    for clip in clips:
        exported, rate = read_wav24(files[clip["name"]])
        assert rate == RATE
        assert_clip_is_the_source(exported, source[clip["start_frame"]:clip["end_frame_exclusive"]],
                                  clip["name"])


def test_ninety_second_stereo_take(session):
    """A source three times longer than the old 30 s render limit, in stereo
    (never admitted for analysis before): twenty events, twenty clips."""
    take = Take(90.0, noise_db=-65, seed=17, channels=2)
    for i in range(20):
        take.add(2.0 + i * 4.3, hit(take.rng, 80, -6))
    source = write_wav24(session.tmp / "long_take.wav", take.audio(), RATE)
    item = session.import_file(session.tmp / "long_take.wav")
    status = session.detect([item["assignment_id"]])
    assert status["state"] == "completed", status
    clips = session.clips()
    assert len(clips) == 20
    for (onset, end), clip in zip(take.events, clips):
        assert clip["start_frame"] <= onset and clip["end_frame_exclusive"] >= end
        session.accept(clip)
    files = session.export(clips)
    last = clips[-1]                                  # cut at 85 s into the source
    assert last["start_frame"] > 80 * RATE
    exported, _ = read_wav24(files[last["name"]])
    assert exported.shape[1] == 2
    assert_clip_is_the_source(exported, source[last["start_frame"]:last["end_frame_exclusive"]],
                              last["name"])


def test_mixed_batch_reports_each_source_honestly(session):
    """One batch over a normal take, a hot 44.1 kHz take, a long sustained
    sound and digital silence: every source ends with the right count and
    status, and nothing is invented."""
    normal = Take(6.0, noise_db=-66, seed=41)
    for i in range(4):
        normal.add(0.7 + i * 1.3, hit(normal.rng, 60, -9))
    write_wav24(session.tmp / "normal.wav", normal.audio(), RATE)

    hot_rate = 44100
    hot = Take(5.0, noise_db=-70, seed=42, rate=hot_rate)
    for i in range(3):
        hot.add(0.6 + i * 1.4, np.clip(hit(hot.rng, 70, 0.0, hot_rate) * 2.5, -0.99997, 0.99997))
    write_wav24(session.tmp / "hot.wav", hot.audio(), hot_rate)

    rustle = Take(6.0, noise_db=-65, seed=43)
    rustle.add(1.0, sustained(rustle.rng, 3.2, -12))
    write_wav24(session.tmp / "rustle.wav", rustle.audio(), RATE)

    write_wav24(session.tmp / "silence.wav", np.zeros((RATE * 2, 1)), RATE)

    items = {name: session.import_file(session.tmp / f"{name}.wav")
             for name in ("normal", "hot", "rustle", "silence")}
    status = session.detect([it["assignment_id"] for it in items.values()])
    assert status["state"] == "completed_with_issues", status
    assert (status["total"], status["succeeded"], status["failed"]) == (4, 3, 1)
    by_assignment = {it["assignment_id"]: it for it in status["items"]}
    counts = {name: by_assignment[items[name]["assignment_id"]] for name in items}
    assert [counts[n]["candidate_count"] for n in ("normal", "hot", "rustle", "silence")] == [4, 3, 1, 0]
    assert counts["silence"]["state"] == "failed" and counts["silence"]["error_code"] == "NO_EVENTS"

    # Hot source resampled to 48 kHz: rendered (not refused) and flagged.
    hot_clips = session.clips(items["hot"]["assignment_id"])
    assert len(hot_clips) == 3
    assert all("SOURCE_PEAK_REVIEW" in c["warnings"] for c in hot_clips)
    for clip in hot_clips:
        session.accept(clip)                         # warnings acknowledged
    files = session.export(hot_clips)
    for clip in hot_clips:
        exported, rate = read_wav24(files[clip["name"]])
        assert rate == 48000 and np.max(np.abs(exported)) <= 1.0

    # The sustained sound is one clip of its full length, not chopped at 1 s.
    (long_clip,) = session.clips(items["rustle"]["assignment_id"])
    assert (long_clip["end_frame_exclusive"] - long_clip["start_frame"]) / RATE > 3.1

    # Running the same detection again does not duplicate anything.
    again = session.detect([items["normal"]["assignment_id"]])
    assert again["state"] == "completed"
    assert len(session.clips(items["normal"]["assignment_id"])) == 4
