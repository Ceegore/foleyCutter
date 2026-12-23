"""Unit-/Fehlerpfadtests fuer foley_engine.scheduler."""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import scheduler


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(scheduler, "_STATE", scheduler._State())


def _fresh(**kwargs):
    scheduler._STATE = scheduler._State(**kwargs)
    return scheduler._STATE


# ---------------------------------------------------------------------------
# Schätzungen
# ---------------------------------------------------------------------------

def test_estimates_and_minimums():
    assert scheduler.estimate_analysis_ram(0, 48000, 2) == 64 * scheduler.MiB
    assert scheduler.estimate_analysis_ram(-1, 48000, 1) == 64 * scheduler.MiB
    assert scheduler.estimate_analysis_ram(48000, 48000, 2) >= 64 * scheduler.MiB
    assert scheduler.estimate_analysis_disk(0, 2) == 4 * scheduler.MiB
    assert scheduler.estimate_analysis_disk(100, 2) >= 4 * scheduler.MiB
    assert scheduler.estimate_render_ram(0, 1, 48000) == 64 * scheduler.MiB
    assert scheduler.estimate_render_ram(48000, 2, 48000) >= 64 * scheduler.MiB
    assert scheduler.estimate_render_disk(0, 2, -1) == 8 * scheduler.MiB
    assert scheduler.estimate_render_disk(48000, 2, 2.0) >= 8 * scheduler.MiB
    assert scheduler.estimate_min_worker_ram() == 128 * scheduler.MiB


def test_test_hooks_and_disk_minimum():
    scheduler.set_ram_ceiling_for_tests(123)
    assert scheduler._STATE.ram_ceiling == 123
    scheduler.set_ram_ceiling_for_tests(-5)
    assert scheduler._STATE.ram_ceiling == 0
    scheduler.set_disk_min_for_tests(456)
    assert scheduler._STATE.disk_min == 456
    scheduler.set_disk_min_for_tests(-1)
    assert scheduler._STATE.disk_min == 0
    scheduler._STATE.disk_min = 0
    assert scheduler.disk_minimum() == max(
        scheduler.DISK_MIN_ABS, scheduler.DISK_NEXT_STAGE_ESTIMATE + scheduler.DISK_SAFETY)
    scheduler._STATE.disk_min = 10 * scheduler.GiB
    assert scheduler.disk_minimum() == 10 * scheduler.GiB
    scheduler.reset_for_tests()
    assert scheduler._STATE.ram_ceiling == scheduler.WORKER_RAM_BUDGET
    assert scheduler._STATE.disk_min == scheduler.DISK_MIN_ABS


# ---------------------------------------------------------------------------
# RAM-/Disk-Plattformpfade
# ---------------------------------------------------------------------------

def test_available_ram_windows_and_posix(monkeypatch):
    monkeypatch.setattr(scheduler.os, "name", "nt")
    monkeypatch.setattr(scheduler, "_win_available_ram", lambda: 77)
    assert scheduler._available_ram_bytes() == 77

    monkeypatch.setattr(scheduler.os, "name", "posix")
    monkeypatch.setattr(
        scheduler.os, "sysconf",
        lambda key: 100 if key == "SC_AVPHYS_PAGES" else 4096, raising=False)
    assert scheduler._available_ram_bytes() == 409600

    monkeypatch.setattr(scheduler.os, "sysconf", lambda _key: 0, raising=False)
    assert scheduler._available_ram_bytes() is None

    def fail(_key):
        raise OSError("sysconf")

    monkeypatch.setattr(scheduler.os, "sysconf", fail, raising=False)
    assert scheduler._available_ram_bytes() is None


def test_win_available_ram_success_none_and_exception(monkeypatch):
    def fake_ctypes(return_value=1, exc=None):
        module = types.ModuleType("ctypes")

        class FakeStructure:
            def __init__(self):
                self.ullAvailPhys = 123456

        def gms(_status):
            if exc is not None:
                raise exc
            return return_value

        module.Structure = FakeStructure
        module.sizeof = lambda _value: 64
        module.byref = lambda value: value
        module.c_ulonglong = int
        module.wintypes = SimpleNamespace(DWORD=int)
        module.windll = SimpleNamespace(
            kernel32=SimpleNamespace(GlobalMemoryStatusEx=gms))
        return module

    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes(1))
    assert scheduler._win_available_ram() == 123456
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes(0))
    assert scheduler._win_available_ram() is None
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes(1, OSError("ctypes")))
    assert scheduler._win_available_ram() is None


def test_free_disk_and_reservations(monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler.shutil, "disk_usage",
                        lambda _path: SimpleNamespace(free=4096))
    assert scheduler.free_disk_bytes(tmp_path) == 4096

    def fail(_path):
        raise OSError("disk")

    monkeypatch.setattr(scheduler.shutil, "disk_usage", fail)
    assert scheduler.free_disk_bytes(tmp_path) is None

    other_volume = "Q:/andere" if tmp_path.drive.upper() != "Q:" else "R:/andere"
    _fresh(reservations=[
        scheduler.Reservation(ram_bytes=1, disk_bytes=200,
                              volume=str(tmp_path), kind="analysis"),
        scheduler.Reservation(ram_bytes=1, disk_bytes=300,
                              volume=other_volume, kind="analysis"),
    ])
    monkeypatch.setattr(scheduler.shutil, "disk_usage",
                        lambda _path: SimpleNamespace(free=1000))
    assert scheduler._free_with_reservations(tmp_path) == 800
    assert scheduler._reserved_ram() == 2

    monkeypatch.setattr(scheduler, "free_disk_bytes", lambda _volume: None)
    assert scheduler._free_with_reservations(tmp_path) is None
    assert scheduler._free_with_reservations(Path("C:/x")) is None


def test_same_volume_windows_posix_and_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler.os, "name", "nt")
    assert scheduler._same_volume("C:\\a", "C:\\b") is True
    assert scheduler._same_volume("C:\\a", "D:\\b") is False

    monkeypatch.setattr(scheduler.os, "name", "posix")
    a = tmp_path / "a.dat"
    b = tmp_path / "b.dat"
    a.write_bytes(b"a")
    b.write_bytes(b"b")

    def fake_stat(path, *args, **kwargs):
        return SimpleNamespace(st_dev=2 if "other" in str(path) else 1)

    monkeypatch.setattr(scheduler.os, "stat", fake_stat)
    assert scheduler._same_volume("/same/a", "/same/b") is True
    assert scheduler._same_volume("/same/a", "/other/c") is False

    def missing_stat(*_a, **_k):
        raise FileNotFoundError()

    monkeypatch.setattr(scheduler.os, "stat", missing_stat)
    assert scheduler._same_volume("/x", "/x") is True
    assert scheduler._same_volume("/x", "/y") is False

    def fail_abspath(*_a, **_k):
        raise OSError("abspath")

    monkeypatch.setattr(scheduler.os.path, "abspath", fail_abspath)
    assert scheduler._same_volume("C:\\a", "C:\\a") is True


def test_effective_ram_ceiling_and_workers(monkeypatch):
    monkeypatch.setattr(scheduler, "_available_ram_bytes", lambda: None)
    scheduler._STATE.ram_ceiling = 123
    assert scheduler._effective_ram_ceiling() == 123

    monkeypatch.setattr(scheduler, "_available_ram_bytes",
                        lambda: 3 * scheduler.GiB)
    scheduler._STATE.ram_ceiling = 100 * scheduler.GiB
    assert scheduler._effective_ram_ceiling() == 1 * scheduler.GiB

    monkeypatch.setattr(scheduler, "_available_ram_bytes",
                        lambda: 10 * scheduler.GiB)
    scheduler._STATE.ram_ceiling = 10
    assert scheduler._effective_ram_ceiling() == 10

    _fresh(active_cpu=0)
    monkeypatch.setattr(scheduler, "_available_ram_bytes", lambda: None)
    assert scheduler.current_cpu_workers() == scheduler.CPU_WORKERS_INITIAL

    monkeypatch.setattr(scheduler, "_available_ram_bytes", lambda: 1)
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 0)
    assert scheduler.current_cpu_workers() == 1
    scheduler._STATE.active_cpu = 2
    assert scheduler.current_cpu_workers() == 1

    _fresh()
    monkeypatch.setattr(scheduler, "_available_ram_bytes",
                        lambda: 100 * scheduler.GiB)
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling",
                        lambda: 1 * scheduler.GiB)
    assert scheduler.current_cpu_workers() == scheduler.CPU_WORKERS_INITIAL


# ---------------------------------------------------------------------------
# Admission / Release
# ---------------------------------------------------------------------------

def _disk_helpers(monkeypatch, *, free=1000, minimum=10):
    monkeypatch.setattr(scheduler, "_free_with_reservations",
                        lambda _volume: free)
    monkeypatch.setattr(scheduler, "disk_minimum", lambda: minimum)
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 1000)


def test_admit_analysis_matrix(monkeypatch, tmp_path):
    _fresh(active_cpu=2)
    busy = scheduler.admit_analysis(tmp_path, ram_bytes=1, disk_bytes=1)
    assert busy.code == "CPU_BUSY" and busy.wait == "busy"

    # Larger than the fixed budget: can never run, however long it waits.
    _fresh(ram_ceiling=5)
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 5)
    assert scheduler.admit_analysis(tmp_path, ram_bytes=6, disk_bytes=1) == \
        scheduler.Admission(False, "RAM_BUDGET_EXCEEDED", 0, "0+6>5", "never")

    # Our own job holds the budget: it will be released, so wait.
    _fresh(reservations=[scheduler.Reservation(3, 1, str(tmp_path), "analysis")])
    held = scheduler.admit_analysis(tmp_path, ram_bytes=3, disk_bytes=1)
    assert (held.code, held.wait, held.detail) == ("RAM_BUDGET_EXCEEDED", "busy", "3+3>5")

    # Nothing of ours runs and the comfort margin is missing, but the machine
    # really has the memory: the job runs alone instead of starving.
    _fresh()
    _disk_helpers(monkeypatch, free=1000, minimum=10)
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 5)
    monkeypatch.setattr(scheduler, "_available_ram_bytes", lambda: 100)
    assert scheduler.admit_analysis(tmp_path, ram_bytes=6, disk_bytes=1).ok is True

    # ... and when it has not, the refusal says that waiting on us is useless.
    _fresh()
    monkeypatch.setattr(scheduler, "_available_ram_bytes", lambda: 7)
    low = scheduler.admit_analysis(tmp_path, ram_bytes=6, disk_bytes=1)
    assert (low.ok, low.code, low.wait, low.retry_after_seconds) == (False, "RAM_LOW", "starved", 5)
    assert low.detail == "6>5"

    # Unknown free memory is not a reason to refuse a single job.
    _fresh()
    monkeypatch.setattr(scheduler, "_available_ram_bytes", lambda: None)
    assert scheduler.admit_analysis(tmp_path, ram_bytes=6, disk_bytes=1).ok is True

    _fresh()
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 1000)
    monkeypatch.setattr(scheduler, "_free_with_reservations", lambda _v: None)
    unknown = scheduler.admit_analysis(tmp_path, ram_bytes=1, disk_bytes=1)
    assert unknown.code == "DISK_UNKNOWN" and unknown.wait == "starved"

    _fresh()
    _disk_helpers(monkeypatch, free=5, minimum=10)
    low = scheduler.admit_analysis(tmp_path, ram_bytes=1, disk_bytes=1)
    assert low.code == "DISK_LOW" and low.retry_after_seconds == 30
    assert low.detail == "5<10" and low.wait == "starved"

    # The same shortage while one of our jobs holds space on that volume.
    _fresh(reservations=[scheduler.Reservation(1, 10, str(tmp_path), "render")])
    _disk_helpers(monkeypatch, free=5, minimum=10)
    assert scheduler.admit_analysis(tmp_path, ram_bytes=1, disk_bytes=1).wait == "busy"

    _fresh()
    _disk_helpers(monkeypatch, free=1000, minimum=10)
    ok = scheduler.admit_analysis(tmp_path, ram_bytes=20, disk_bytes=20)
    assert ok.ok is True
    assert scheduler._STATE.active_cpu == 1
    assert scheduler._STATE.reservations == [
        scheduler.Reservation(ram_bytes=20, disk_bytes=20,
                              volume=str(tmp_path), kind="analysis")]


def test_admit_render_matrix(monkeypatch, tmp_path):
    _fresh(active_cpu=2)
    assert scheduler.admit_render(tmp_path, ram_bytes=1, disk_bytes=1).code == "CPU_BUSY"

    _fresh(active_ml=1)
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 100)
    assert scheduler.admit_render(tmp_path, ram_bytes=51, disk_bytes=1).code == "ML_BUSY"

    _fresh(active_ml=1)
    _disk_helpers(monkeypatch, free=1000, minimum=10)
    assert scheduler.admit_render(tmp_path, ram_bytes=50, disk_bytes=5).ok is True

    _fresh(ram_ceiling=5)
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 5)
    never = scheduler.admit_render(tmp_path, ram_bytes=6, disk_bytes=1)
    assert never.code == "RAM_BUDGET_EXCEEDED" and never.wait == "never"

    _fresh()
    monkeypatch.setattr(scheduler, "_available_ram_bytes", lambda: 7)
    starved = scheduler.admit_render(tmp_path, ram_bytes=6, disk_bytes=1)
    assert starved.code == "RAM_LOW" and starved.wait == "starved"

    _fresh()
    monkeypatch.setattr(scheduler, "_effective_ram_ceiling", lambda: 1000)
    monkeypatch.setattr(scheduler, "_free_with_reservations", lambda _v: None)
    assert scheduler.admit_render(tmp_path, ram_bytes=1, disk_bytes=1).code == "DISK_UNKNOWN"

    _fresh()
    _disk_helpers(monkeypatch, free=5, minimum=10)
    assert scheduler.admit_render(tmp_path, ram_bytes=1, disk_bytes=1).code == "DISK_LOW"

    _fresh()
    _disk_helpers(monkeypatch, free=1000, minimum=10)
    result = scheduler.admit_render(tmp_path, ram_bytes=3, disk_bytes=7)
    assert result.ok is True
    assert scheduler._STATE.active_cpu == 1
    assert scheduler._STATE.reservations[0].kind == "render"
    assert scheduler._STATE.reservations[0].disk_bytes == 10


def test_analysis_estimate_matches_what_the_worker_really_holds():
    """The old estimate priced the STFT per sample instead of per hop: an
    8 s stereo file came out at 8.8 GiB and was never admitted."""
    gib = scheduler.GiB
    assert scheduler.estimate_analysis_ram(8 * 48000, 48000, 2) < 0.5 * gib
    assert scheduler.estimate_analysis_ram(600 * 48000, 48000, 2) < 2 * gib
    half_hour = scheduler.estimate_analysis_ram(1800 * 48000, 48000, 2)
    assert half_hour < scheduler.WORKER_RAM_BUDGET
    # The decoded float32 track itself is always part of the price.
    assert half_hour > 1800 * 48000 * 2 * 4
    # A render is priced by the cut, not by the track it is cut from.
    assert scheduler.estimate_render_ram(48000, 2, 48000) < 0.2 * gib
    assert scheduler.estimate_render_ram(300 * 48000, 2, 48000) < 2 * gib
    assert scheduler.estimate_render_ram(48000, 2, 8000) > scheduler.estimate_render_ram(48000, 2, 48000)


def test_release_prefers_exact_and_handles_kinds(tmp_path):
    volume = str(tmp_path)
    _fresh(active_cpu=2, reservations=[
        scheduler.Reservation(10, 20, volume, "analysis"),
        scheduler.Reservation(10, 30, volume, "analysis"),
    ])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=30, kind="analysis")
    assert scheduler._STATE.active_cpu == 1
    assert len(scheduler._STATE.reservations) == 1
    assert scheduler._STATE.reservations[0].disk_bytes == 20

    _fresh(active_cpu=1, reservations=[
        scheduler.Reservation(10, 20, volume, "analysis"),
    ])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=99, kind="analysis")
    assert scheduler._STATE.active_cpu == 0
    assert scheduler._STATE.reservations == []

    _fresh(active_cpu=1, reservations=[
        scheduler.Reservation(10, 20, volume, "render"),
    ])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=20, kind="render")
    assert scheduler._STATE.active_cpu == 0

    _fresh(active_ml=1, active_cpu=1, reservations=[
        scheduler.Reservation(10, 20, volume, "ml"),
    ])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=20, kind="ml")
    assert scheduler._STATE.active_ml == 0 and scheduler._STATE.active_cpu == 1

    _fresh(active_cpu=0, reservations=[])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=20, kind="analysis")
    assert scheduler._STATE.reservations == []


def test_release_ml_without_active_ml_falls_through(tmp_path):
    volume = str(tmp_path)
    _fresh(active_ml=0, active_cpu=1, reservations=[
        scheduler.Reservation(10, 20, volume, "ml"),
    ])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=20, kind="ml")
    assert scheduler._STATE.reservations == []


def test_release_skips_nonmatching_and_handles_zero_active(tmp_path):
    volume = str(tmp_path)
    _fresh(active_cpu=1, reservations=[
        scheduler.Reservation(10, 20, volume, "render"),
        scheduler.Reservation(10, 20, volume, "analysis"),
    ])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=20, kind="analysis")
    assert scheduler._STATE.active_cpu == 0
    assert [r.kind for r in scheduler._STATE.reservations] == ["render"]

    _fresh(active_cpu=0, reservations=[
        scheduler.Reservation(10, 20, volume, "analysis"),
    ])
    scheduler.release(tmp_path, ram_bytes=10, disk_bytes=20, kind="analysis")
    assert scheduler._STATE.reservations == []
    assert scheduler._STATE.active_cpu == 0


# ---------------------------------------------------------------------------
# Env / Report
# ---------------------------------------------------------------------------

def test_worker_env_limits_threads(monkeypatch):
    monkeypatch.setenv("OMP_NUM_THREADS", "original")
    monkeypatch.setenv("MEIN_WERT", "bleibt")
    env = scheduler.worker_env()
    for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
                "VECLIB_MAXIMUM_THREADS"):
        assert env[key] == "1"
    assert env["FOLEY_FFMPEG_THREADS"] == "1"
    assert env["MEIN_WERT"] == "bleibt"
    assert os.environ["OMP_NUM_THREADS"] == "original"


def test_disk_report_variants(monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler, "free_disk_bytes", lambda _volume: 123)
    _fresh(active_cpu=1, active_ml=2)
    report = scheduler.disk_report(tmp_path, volume_hint=tmp_path)
    assert report["volume"] == str(tmp_path)
    assert report["free_bytes"] == 123
    assert report["active_cpu"] == 1 and report["active_ml"] == 2
    assert report["reserved_ram_bytes"] == 0
    assert report["cpu_slots"] in (1, 2)
    assert report["disks"] == [{"path": str(tmp_path), "free_bytes": 123}]

    no_volume = scheduler.disk_report(None)
    assert no_volume["volume"] == "None"
    assert no_volume["disks"] == []
