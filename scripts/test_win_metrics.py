"""Minimaler Windows-Test für scripts.win_metrics.Monitor.

Testet am aktuellen Python-Prozess plus einem schlafenden Kindprozess sowie
einer kleinen Testdatei. Auf Nicht-Windows wird der Test übersprungen.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from scripts.win_metrics import Monitor  # noqa: E402


pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows-only Metrik-Sampler"
)


def test_monitor_samples_current_process_and_child(tmp_path: pathlib.Path) -> None:
    # Kleine Testdatei anlegen, damit tree_size > 0 gemessen wird.
    sample_file = tmp_path / "sample.bin"
    sample_file.write_bytes(b"x" * 4096)

    # Schlafendes Kindprozess, das während der Messung läuft.
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(4)"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        mon = Monitor(controller_pid=os.getpid(), run_dir=tmp_path, poll_interval=0.3)
        mon.start()
        time.sleep(1.5)
        report = mon.stop()
        # stop() idempotent prüfen
        report2 = mon.stop()
    finally:
        try:
            child.terminate()
            child.wait(timeout=5)
        except Exception:
            pass

    assert isinstance(report, dict)
    assert report is report2 or report2 == report
    assert report["observations"] >= 3, "Mindestens drei Beobachtungen erwartet"
    assert report["process_count_peak"] >= 1

    # Aktueller Prozess muss als PID erfasst sein.
    my_pid = os.getpid()
    assert my_pid in report["per_pid_rss_peak_bytes"]
    assert report["per_pid_rss_peak_bytes"][my_pid] > 0
    assert report["total_rss_peak_bytes"] > 0
    assert report["per_pid_handles_peak"][my_pid] > 0
    assert report["total_handles_peak"] > 0

    # System-RAM messbar.
    sysmem = report["system_memory"]
    assert sysmem["total_phys_bytes"] and sysmem["total_phys_bytes"] > 0
    assert sysmem["avail_phys_bytes"] is not None

    # Baumgröße mindestens die Testdatei.
    assert report["tree_size_peak_bytes"] >= 4096

    # CPU-Sample-Block-Struktur.
    cpu = report["cpu_percent_of_single_core"]
    assert "median" in cpu and "p95" in cpu and "samples" in cpu
    assert isinstance(cpu["samples"], list)

    # Caveats vorhanden.
    assert "sampling_misses_short_subprocesses" in report["caveats"]

    # JSON-safe: round-trip
    import json

    json.dumps(report)


def test_stop_without_start_is_idempotent(tmp_path: pathlib.Path) -> None:
    mon = Monitor(controller_pid=os.getpid(), run_dir=tmp_path)
    r1 = mon.stop()
    r2 = mon.stop()
    assert isinstance(r1, dict)
    assert r1 == r2
    assert r1["observations"] == 0

