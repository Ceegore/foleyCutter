"""Portable-import Windows-Metrik-Sampler für Foley Sound Studio.

Sammelt ausschließlich lesend und best-effort Prozess- und Projektbaum-Metriken
für einen überwachten Wurzelprozess (controller_pid) und dessen aktuelle
Nachfahren, die über die Windows-Toolhelp-API entdeckt werden. Keine Schreib-,
Netzwerk- oder Telemetrieaktivitäten. Auf Nicht-Windows-Plattformen bleibt das
Modul importierbar; Monitor.start()/stop() sind dort funktional no-op bzw. liefern
eine leere Struktur.
"""

from __future__ import annotations

import os
import pathlib
import statistics
import sys
import threading
import time
from typing import Dict, Iterable, List, Optional, Set, Tuple

if sys.platform == "win32":  # pragma: no cover - plattformspezifisch
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _psapi = ctypes.WinDLL("psapi", use_last_error=True)

    # --- Konstanten ---
    TH32CS_SNAPPROCESS = 0x00000002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    PROCESS_VM_READ = 0x0010
    PROCESS_TERMINATE = 0x0001  # nicht verwendet
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    MAX_PATH = 260
    STILL_ACTIVE = 259
    INVALID_PROCESS_ID = 0

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * MAX_PATH),
        ]

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    class FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    # --- Funktionsprototypen mit korrekten Typen ---
    _kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

    _kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _kernel32.Process32FirstW.restype = wintypes.BOOL

    _kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    _kernel32.Process32NextW.restype = wintypes.BOOL

    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE

    _kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
    ]
    _kernel32.GetProcessTimes.restype = wintypes.BOOL

    _kernel32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetProcessHandleCount.restype = wintypes.BOOL

    _kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MEMORYSTATUSEX)]
    _kernel32.GlobalMemoryStatusEx.restype = wintypes.BOOL

    _kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL

    _psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
        wintypes.DWORD,
    ]
    _psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

    _has_win32 = True
else:
    _has_win32 = False


def _filetime_to_100ns(ft: "FILETIME") -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


class Monitor:
    """Überwacht einen Prozessbaum und sammelt minimal-metrik in ein Report-Dict."""

    DEFAULT_POLL_INTERVAL = 0.4
    DEFAULT_TREE_INTERVAL = 3.0

    def __init__(
        self,
        controller_pid: int,
        run_dir: pathlib.Path,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        tree_interval: float = DEFAULT_TREE_INTERVAL,
    ) -> None:
        self.controller_pid = int(controller_pid)
        self.run_dir = pathlib.Path(run_dir)
        self.poll_interval = max(0.2, float(poll_interval))
        self.tree_interval = max(1.0, float(tree_interval))

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._started = False
        self._stopped = False
        self._final_report: Optional[Dict[str, object]] = None

        self._observations = 0
        self._cpu_pct_samples: List[float] = []
        self._sample_start_ts: Optional[float] = None
        self._sample_last_cpu_total: Optional[float] = None

        self._total_rss_peak = 0
        self._total_handles_peak = 0
        self._process_count_peak = 0
        self._per_pid_rss_peak: Dict[int, int] = {}
        self._per_pid_handles_peak: Dict[int, int] = {}
        self._per_pid_cpu_100ns_last: Dict[int, int] = {}

        self._tree_size_peak_bytes = 0
        self._last_tree_size_bytes = 0

        self._caveats: Set[str] = {
            "sampling_misses_short_subprocesses",
            "polling_interval_ms",
            "cpu_percent_of_single_core",
        }

    # ---- public API ----

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            self._stopped = False
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run, name="win-metrics-monitor", daemon=True
            )
            self._thread.start()

    def stop(self) -> Dict[str, object]:
        with self._lock:
            if self._stopped:
                if self._final_report is None:
                    self._final_report = self._build_report_locked()
                return self._final_report
            self._stopped = True
            self._stop_event.set()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5.0)
        with self._lock:
            if self._final_report is None:
                self._final_report = self._build_report_locked()
            return self._final_report

    # ---- worker ----

    def _run(self) -> None:
        if not _has_win32:
            self._sample_start_ts = time.monotonic()
            # Nicht-Windows: nur leichte Baumgrößenmessung, kein API-Zugriff.
            last_tree = 0.0
            while not self._stop_event.is_set():
                now = time.monotonic()
                if now - last_tree >= self.tree_interval:
                    last_tree = now
                    size = self._measure_tree_size()
                    with self._lock:
                        self._update_tree_locked(size)
                self._stop_event.wait(self.poll_interval)
            return

        last_tree = 0.0
        first = True
        while not self._stop_event.is_set():
            now = time.monotonic()
            pids, parent_map = self._discover_pids()
            total_rss, total_handles, per_pid_cpu = self._collect_per_pid(pids)
            self._record_snapshot(per_pid_cpu, total_rss, total_handles, pids)

            if first or now - last_tree >= self.tree_interval:
                last_tree = now
                size = self._measure_tree_size()
                with self._lock:
                    self._update_tree_locked(size)
            first = False
            if self._stop_event.wait(self.poll_interval):
                break

    # ---- Toolhelp32 ----

    def _discover_pids(self) -> Tuple[List[int], Dict[int, int]]:
        parent_map: Dict[int, int] = {}
        snapshot = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snapshot is None or snapshot == INVALID_HANDLE_VALUE:
            return [], parent_map
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = _kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            if not ok:
                return [], parent_map
            while ok:
                pid = int(entry.th32ProcessID)
                ppid = int(entry.th32ParentProcessID)
                if pid > 0:
                    parent_map[pid] = ppid
                ok = _kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            _kernel32.CloseHandle(snapshot)

        root = self.controller_pid
        children_of: Dict[int, List[int]] = {}
        for pid, ppid in parent_map.items():
            children_of.setdefault(ppid, []).append(pid)

        result: List[int] = []
        seen: Set[int] = set()
        if root in parent_map or root > 0:
            result.append(root)
            seen.add(root)
        stack = list(children_of.get(root, ()))
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            result.append(cur)
            stack.extend(children_of.get(cur, ()))
        return result, parent_map

    # ---- Per-PID-Metriken ----

    def _collect_per_pid(
        self, pids: Iterable[int]
    ) -> Tuple[int, int, Dict[int, int]]:
        per_pid_cpu: Dict[int, int] = {}
        total_rss = 0
        total_handles = 0
        for pid in pids:
            sample = self._sample_pid(pid)
            if sample is None:
                continue
            cpu_100ns, rss, handles = sample
            if rss is not None:
                total_rss += rss
            if handles is not None:
                total_handles += handles
            if cpu_100ns is not None:
                per_pid_cpu[pid] = cpu_100ns
        return total_rss, total_handles, per_pid_cpu

    def _sample_pid(self, pid: int) -> Optional[Tuple[Optional[int], Optional[int], Optional[int]]]:
        handle = _kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, wintypes.DWORD(pid)
        )
        if not handle:
            return None
        try:
            # Arbeitset/RSS
            mem = PROCESS_MEMORY_COUNTERS_EX()
            mem.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS_EX)
            rss = None
            if _psapi.GetProcessMemoryInfo(handle, ctypes.byref(mem), mem.cb):
                rss = int(mem.WorkingSetSize)

            # CPU-Zeiten: creation, exit ignorierbar
            c_time = FILETIME()
            t_time = FILETIME()
            k_time = FILETIME()
            u_time = FILETIME()
            cpu_total_100ns: Optional[int] = None
            if _kernel32.GetProcessTimes(
                handle,
                ctypes.byref(c_time),
                ctypes.byref(t_time),
                ctypes.byref(k_time),
                ctypes.byref(u_time),
            ):
                cpu_total_100ns = _filetime_to_100ns(k_time) + _filetime_to_100ns(u_time)

            # Handle-Zahl
            hcount = wintypes.DWORD(0)
            handles = None
            if _kernel32.GetProcessHandleCount(handle, ctypes.byref(hcount)):
                handles = int(hcount.value)

            with self._lock:
                if rss is not None:
                    prev = self._per_pid_rss_peak.get(pid, 0)
                    if rss > prev:
                        self._per_pid_rss_peak[pid] = rss
                if handles is not None:
                    prev_h = self._per_pid_handles_peak.get(pid, 0)
                    if handles > prev_h:
                        self._per_pid_handles_peak[pid] = handles
            return cpu_total_100ns, rss, handles
        finally:
            _kernel32.CloseHandle(handle)

    # ---- Snapshot-Aggregation ----

    def _record_snapshot(
        self,
        per_pid_cpu: Dict[int, int],
        total_rss: int,
        total_handles: int,
        pids: List[int],
    ) -> None:
        now = time.monotonic()
        with self._lock:
            self._observations += 1
            if self._sample_start_ts is None:
                self._sample_start_ts = now

            if total_rss > self._total_rss_peak:
                self._total_rss_peak = total_rss
            if total_handles > self._total_handles_peak:
                self._total_handles_peak = total_handles
            if len(pids) > self._process_count_peak:
                self._process_count_peak = len(pids)

            # CPU%: Delta der Summe aller aktuellen PIDs gegen vorherige Messung
            if per_pid_cpu:
                total_cpu_now = float(sum(per_pid_cpu.values()))
                prev = self._sample_last_cpu_total
                if prev is not None:
                    delta = total_cpu_now - prev
                    if delta < 0:
                        delta = 0.0
                    wall = now - (self._prev_sample_ts or now)
                    if wall > 0:
                        # 100ns-Einheiten -> Sekunden = /1e7
                        cpu_seconds = delta / 10_000_000.0
                        pct = (cpu_seconds / wall) * 100.0
                        if pct < 0:
                            pct = 0.0
                        self._cpu_pct_samples.append(pct)
                self._sample_last_cpu_total = total_cpu_now
                self._prev_sample_ts = now
            else:
                self._prev_sample_ts = now

    def _update_tree_locked(self, size: int) -> None:
        self._last_tree_size_bytes = int(size)
        if size > self._tree_size_peak_bytes:
            self._tree_size_peak_bytes = int(size)

    # ---- Baumgröße ----

    def _measure_tree_size(self) -> int:
        root = self.run_dir
        if not root.exists():
            return 0
        try:
            base = root.resolve(strict=False)
        except OSError:
            return 0
        total = 0
        try:
            for dirpath, dirnames, filenames in os.walk(base, topdown=True, followlinks=False):
                # Reject symlinks/junctions: os.walk folgt ihnen mit followlinks=False nicht,
                # aber wir entfernen sie zusätzlich defensiv aus der Traversierung.
                dirnames[:] = [
                    d for d in dirnames
                    if not self._is_link_like(os.path.join(dirpath, d))
                ]
                for name in filenames:
                    fp = os.path.join(dirpath, name)
                    if self._is_link_like(fp):
                        continue
                    try:
                        if os.path.isfile(fp) and not self._is_outside(base, fp):
                            total += os.path.getsize(fp)
                    except OSError:
                        continue
        except OSError:
            pass
        return total

    @staticmethod
    def _is_link_like(path: str) -> bool:
        try:
            if os.path.islink(path):
                return True
        except OSError:
            return True
        if _has_win32:
            try:
                attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
                if attrs != 0xFFFFFFFF and (attrs & 0x400):
                    # FILE_ATTRIBUTE_REPARSE_POINT -> Junction oder Symlink
                    return True
            except (AttributeError, OSError):
                pass
        return False

    @staticmethod
    def _is_outside(base_path: pathlib.Path, candidate: str) -> bool:
        try:
            c = pathlib.Path(candidate).resolve(strict=False)
            return base_path not in c.parents and c != base_path
        except OSError:
            return True

    # ---- Report ----

    def _build_report_locked(self) -> Dict[str, object]:
        cpu_samples = list(self._cpu_pct_samples)
        if cpu_samples:
            median_cpu = float(statistics.median(cpu_samples))
            sorted_s = sorted(cpu_samples)
            idx = int(round(0.95 * (len(sorted_s) - 1)))
            p95_cpu = float(sorted_s[idx])
        else:
            median_cpu = 0.0
            p95_cpu = 0.0

        mem_status = self._system_memory_status()

        return {
            "schema": "foley.win_metrics.v1",
            "platform": sys.platform,
            "controller_pid": self.controller_pid,
            "run_dir": str(self.run_dir),
            "poll_interval_s": self.poll_interval,
            "tree_interval_s": self.tree_interval,
            "observations": int(self._observations),
            "total_rss_peak_bytes": int(self._total_rss_peak),
            "total_handles_peak": int(self._total_handles_peak),
            "process_count_peak": int(self._process_count_peak),
            "per_pid_rss_peak_bytes": {
                int(k): int(v) for k, v in self._per_pid_rss_peak.items()
            },
            "per_pid_handles_peak": {
                int(k): int(v) for k, v in self._per_pid_handles_peak.items()
            },
            "cpu_percent_of_single_core": {
                "median": median_cpu,
                "p95": p95_cpu,
                "samples": [float(s) for s in cpu_samples],
            },
            "tree_size_current_bytes": int(self._last_tree_size_bytes),
            "tree_size_peak_bytes": int(self._tree_size_peak_bytes),
            "system_memory": mem_status,
            "caveats": sorted(self._caveats),
        }

    def _system_memory_status(self) -> Dict[str, object]:
        if not _has_win32:
            return {
                "total_phys_bytes": None,
                "avail_phys_bytes": None,
                "memory_load_percent": None,
            }
        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not _kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return {
                "total_phys_bytes": None,
                "avail_phys_bytes": None,
                "memory_load_percent": None,
            }
        return {
            "total_phys_bytes": int(status.ullTotalPhys),
            "avail_phys_bytes": int(status.ullAvailPhys),
            "memory_load_percent": int(status.dwMemoryLoad),
        }


__all__ = ["Monitor"]

