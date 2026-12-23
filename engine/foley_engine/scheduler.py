"""Ressourcen-/Kapazitaetsplanung fuer P4.

Der Scheduler kapselt:

* den Job-DAG (Import -> Probe -> Decode -> Analyze -> Render -> QC -> Publish)
  als *Buchfuehrung*; P4 nutzt ihn fuer Analyse- und Render-Stufen.
* globale Speicher-/Disk-Admission (kein per-Worker-Isolat).
* Worker-Slots (CPU=2, ML=1) und BLAS-/FFmpeg-Threadlimits.
* dynamische Reduktion auf einen Worker, wenn der freie Speicher unter
  Reserve faellt.
* MMAP-/Chunk-Lesegrenzen fuer Batch-Streaming (analysiertes Event wird
  nur als Metadaten gehalten; PCM wird immer auf Platte gelassen).

Der Scheduler fuehrt keine DB-Schreibvorgaenge durch. Er liefert reine
Decision-Objekte an ``batch``; dort werden Leases/Attempts persistiert.
"""

from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional

GiB = 1024 ** 3
MiB = 1024 ** 2

# Vertragswerte aus §7.1/7.4 (Messbudgets, keine harten Caps).
CPU_WORKERS_INITIAL = 2
CPU_WORKERS_MIN = 1
ML_WORKERS = 1
WORKER_RAM_BUDGET = 6 * GiB            # reservierter Arbeits-RAM fuer Worker
UI_RAM_RESERVE = 2 * GiB                # bleibt der UI/Controller
DISK_MIN_ABS = 2 * GiB
DISK_SAFETY = 2 * GiB                   # Sicherheitsreserve
DISK_NEXT_STAGE_ESTIMATE = 512 * MiB    # konservativ fuer naechste Stage
OOM_RETRY_FACTOR = 0.5                  # kleinerer Chunk bei OOM
OOM_RETRIES_MAX = 1
TRANSIENT_RETRIES_MAX = 2
RENDER_MIN_FRAMES = 1
ANALYSIS_MAX_SECONDS = 900              # Referenzgrenze fuer segment.analyze

# BLAS/FFmpeg-Threads werden auf 1 begrenzt, damit zwei Prozesse nicht alle
# Kerne belegen. Die tatsaechliche Multiplikation prueft der Controller in
# der Admission, nicht hier.
BLAS_THREADS = "1"
FFMPEG_THREADS = "1"


# Anteil des tatsaechlich freien Speichers, den ein einzelner Job belegen
# darf, wenn sonst nichts von uns laeuft (siehe ``_ram_decision``).
SOLO_RAM_FRACTION = 0.75
# Proxy-Rate/Hop/Fenster der Analyse (lib.segment); nur fuer die Schaetzung.
_PROXY_RATE = 24000
_FEATURE_HOP = 240
_FEATURE_WINDOW = 1024
_FEATURE_BLOCK_FRAMES = 4096             # features() arbeitet blockweise
_ENVELOPE_BLOCK_SECONDS = 30             # Blocklaenge der Pegelkurve (lib.segment)
ANALYSIS_BASELINE = 160 * MiB            # Interpreter + numpy + scipy im Worker
RENDER_BASELINE = 96 * MiB


@dataclass(frozen=True)
class Admission:
    """Ergebnis einer Zulassungsentscheidung.

    ``ok`` False enthaelt einen stabilen ``code``; der Aufrufer soll den Job
    mit ``retry_at`` (optional) zurueckstellen oder als Fehler markieren,
    nicht dauerhaft queuen.

    ``wait`` sagt dem Aufrufer, ob Warten ueberhaupt helfen kann:

    * ``"busy"``    - eigene Jobs halten die Ressource; sie wird wieder frei.
    * ``"starved"`` - nichts Eigenes laeuft, dem Rechner fehlt gerade
      Speicher/Platz. Nur begrenzt warten, dann ehrlich fehlschlagen.
    * ``"never"``   - passt auch auf einem leeren System nicht ins Budget.
      Sofort fehlschlagen.
    """
    ok: bool
    code: str = ""
    retry_after_seconds: int = 0
    detail: str = ""
    wait: str = ""


@dataclass
class Reservation:
    """Reservierung fuer einen bereits gestarteten Worker/Job.

    ``disk_bytes`` ist der tatsaechlich reservierte (ggf. auf das Minimum
    angehobene) Wert; ``release`` muss exakt diese Werte zurueckgeben.
    """
    ram_bytes: int
    disk_bytes: int
    volume: str
    kind: str


@dataclass
class _State:
    active_cpu: int = 0
    active_ml: int = 0
    reservations: list[Reservation] = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)
    ram_ceiling: int = WORKER_RAM_BUDGET
    disk_min: int = DISK_MIN_ABS


_STATE = _State()


def reset_for_tests() -> None:
    """Nur Testhilfe: setzt Buchfuehrung zurueck."""
    with _STATE.lock:
        _STATE.active_cpu = 0
        _STATE.active_ml = 0
        _STATE.reservations.clear()
        _STATE.ram_ceiling = WORKER_RAM_BUDGET
        _STATE.disk_min = DISK_MIN_ABS


def _available_ram_bytes() -> Optional[int]:
    """Freier physischer Speicher; ``None`` wenn unbekannt (nicht raten)."""
    if os.name == "nt":
        return _win_available_ram()
    try:
        info = os.sysconf("SC_AVPHYS_PAGES")
        page = os.sysconf("SC_PAGE_SIZE")
        if isinstance(info, int) and isinstance(page, int) and page > 0:
            return int(info) * int(page)
    except (AttributeError, ValueError, OSError):
        pass
    return None


def _win_available_ram() -> Optional[int]:
    try:
        import ctypes
        from ctypes import wintypes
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
        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return int(status.ullAvailPhys)
    except (OSError, AttributeError, ValueError):
        return None


def free_disk_bytes(volume: Path) -> Optional[int]:
    try:
        return int(shutil.disk_usage(str(volume)).free)
    except OSError:
        return None


def _free_with_reservations(volume: Path) -> Optional[int]:
    free = free_disk_bytes(volume)
    if free is None:
        return None
    used = sum(r.disk_bytes for r in _STATE.reservations if _same_volume(r.volume, str(volume)))
    return max(0, free - used)


def _same_volume(a: str, b: str) -> bool:
    try:
        sa = os.path.normcase(os.path.abspath(a))
        sb = os.path.normcase(os.path.abspath(b))
        if os.name == "nt":
            return os.path.splitdrive(sa)[0] == os.path.splitdrive(sb)[0]
        return os.stat(sa).st_dev == os.stat(sb).st_dev if Path(sa).exists() and Path(sb).exists() else sa == sb
    except OSError:
        return os.path.normcase(a) == os.path.normcase(b)


def estimate_analysis_ram(frame_count: int, rate: int, channels: int) -> int:
    """RAM-Schaetzung fuer einen Analyse-Lauf, am tatsaechlichen Verbrauch.

    Der Worker liest den dekodierten Track blockweise direkt aus der Datei
    (``PcmTrack``) und haelt davon nur die Pegelkurve. Der Bedarf waechst mit
    der Laenge der Quelle daher nur noch um einige Byte je 10 ms. Die fruehere
    Formel rechnete eine STFT pro Sample (``proxy_frames*1024*8``),
    ueberschaetzte den Bedarf rund 240-fach und liess jede Stereoquelle ueber
    ~5 s nie zu.
    """
    if frame_count <= 0 or rate <= 0 or channels <= 0:
        return 64 * MiB
    # Ein Block der Huellkurve (30 s): Rohdaten, float64, gefilterte Kopie,
    # Quadrat und die laufende Summe.
    block = min(frame_count, rate * _ENVELOPE_BLOCK_SECONDS)
    stream = block * channels * (4 + 8 * 5)
    # Pro 10-ms-Hop einige float64-Werte (Energie je Kanal, Pegel, Rauschboden).
    hops = frame_count * 100 // rate + 1
    curves = hops * (channels + 6) * 8
    # Das Profil "texture" wandelt abschnittsweise bis zu ANALYSIS_MAX_SECONDS
    # nach float64 und haelt je Fenster ein Kurzspektrum.
    texture = min(frame_count, rate * ANALYSIS_MAX_SECONDS) * channels * 8 * 2
    total = stream + curves + texture + ANALYSIS_BASELINE
    return max(64 * MiB, int(total * 1.25))


def estimate_analysis_disk(frame_count: int, channels: int) -> int:
    # Analyse schreibt nichts final; Scratch (WAV-Kopie) nicht erlaubt.
    # Es bleibt ein kleiner Sidecar/Checkpoint-Puffer.
    return max(4 * MiB, frame_count * channels // 4)


def estimate_render_ram(frame_count: int, channels: int, rate: int) -> int:
    """RAM fuer einen Render; ``frame_count`` ist die Laenge des *Schnitts*.

    Der Render liest nur den Schnitt (float64), resampelt ggf. auf 48 kHz,
    quantisiert (int32), haelt die PCM-Bytes und dekodiert die Ausgabe zur
    Gegenprobe einmal zurueck.
    """
    if frame_count <= 0 or channels <= 0 or rate <= 0:
        return 64 * MiB
    up = max(1.0, 48000.0 / rate)
    per_frame = 8 + up * (8 + 8 + 4 + 4 + 4)
    return max(64 * MiB, int(frame_count * channels * per_frame) + RENDER_BASELINE)


def estimate_render_disk(rate: int, channels: int, seconds: float) -> int:
    # WAV + Sidecar + Stream-Zwischenpuffer; 2x PCM, Sicherheitsaufschlag.
    pcm = int(max(0.0, seconds) * rate) * max(1, channels) * 4
    return max(8 * MiB, 2 * pcm)


def set_ram_ceiling_for_tests(value: int) -> None:
    with _STATE.lock:
        _STATE.ram_ceiling = max(0, int(value))


def set_disk_min_for_tests(value: int) -> None:
    with _STATE.lock:
        _STATE.disk_min = max(0, int(value))


def _effective_ram_ceiling() -> int:
    ceiling = _STATE.ram_ceiling
    avail = _available_ram_bytes()
    if avail is not None:
        # Nie mehr als ~60% des freien Speichers reservieren; UI-Reserve
        # bleibt erhalten.
        cap = max(0, avail - UI_RAM_RESERVE)
        cap = min(cap, int(avail * 0.6))
        ceiling = min(ceiling, cap)
    return max(0, ceiling)


def _reserved_ram() -> int:
    return sum(r.ram_bytes for r in _STATE.reservations)


def current_cpu_workers() -> int:
    with _STATE.lock:
        active = _STATE.active_cpu
    # Dynamische Reduktion: wenn aktive Worker unter 2 und freier Speicher
    # unter Reserve, nur 1 Worker zulassen.
    avail = _available_ram_bytes()
    if avail is not None and _reserved_ram() + estimate_min_worker_ram() > _effective_ram_ceiling():
        return min(CPU_WORKERS_MIN, max(0, CPU_WORKERS_INITIAL - 1)) if active < CPU_WORKERS_MIN else CPU_WORKERS_MIN
    return CPU_WORKERS_INITIAL


def estimate_min_worker_ram() -> int:
    # Kleinste realistische Analyse (1 s Mono) zzgl. natives Reserve.
    return 128 * MiB


def disk_minimum() -> int:
    with _STATE.lock:
        base = _STATE.disk_min
    return max(base, max(DISK_MIN_ABS, DISK_NEXT_STAGE_ESTIMATE + DISK_SAFETY))


def _ram_decision(ram_bytes: int) -> Optional[Admission]:
    """``None`` = RAM zugelassen, sonst die begruendete Ablehnung.

    Drei Faelle, damit kein Job mehr still in der Warteschlange verhungert:

    * Der Job passt nicht einmal ins feste Budget -> ``wait="never"``.
    * Eigene Jobs belegen das Budget -> ``wait="busy"`` (wird wieder frei).
    * Nichts Eigenes laeuft, aber die Komfortreserve fehlt: der Job laeuft
      allein, solange der Rechner den Speicher wirklich hat
      (``SOLO_RAM_FRACTION`` des freien RAM). Andernfalls ``RAM_LOW`` mit
      ``wait="starved"``.
    """
    reserved = _reserved_ram()
    ceiling = _effective_ram_ceiling()
    if reserved + ram_bytes <= ceiling:
        return None
    detail = f"{reserved}+{ram_bytes}>{ceiling}"
    if ram_bytes > _STATE.ram_ceiling:
        return Admission(False, "RAM_BUDGET_EXCEEDED", detail=detail, wait="never")
    if _STATE.reservations:
        return Admission(False, "RAM_BUDGET_EXCEEDED", detail=detail, wait="busy")
    avail = _available_ram_bytes()
    if avail is None or ram_bytes <= int(avail * SOLO_RAM_FRACTION):
        return None
    return Admission(False, "RAM_LOW", retry_after_seconds=5,
                     detail=f"{ram_bytes}>{int(avail * SOLO_RAM_FRACTION)}",
                     wait="starved")


def _disk_decision(volume: Path, disk_bytes: int) -> tuple[Optional[Admission], int]:
    need = max(disk_minimum(), disk_bytes)
    free = _free_with_reservations(volume)
    if free is None:
        return Admission(False, "DISK_UNKNOWN", wait="starved"), need
    if free < need:
        held = any(_same_volume(r.volume, str(volume)) for r in _STATE.reservations)
        return Admission(False, "DISK_LOW", retry_after_seconds=30,
                         detail=f"{free}<{need}",
                         wait="busy" if held else "starved"), need
    return None, need


def admit_analysis(volume: Path, *, ram_bytes: int, disk_bytes: int,
                   kind: str = "analysis") -> Admission:
    with _STATE.lock:
        if _STATE.active_cpu >= CPU_WORKERS_INITIAL:
            return Admission(False, "CPU_BUSY", wait="busy")
        refused = _ram_decision(ram_bytes)
        if refused is not None:
            return refused
        refused, need = _disk_decision(volume, disk_bytes)
        if refused is not None:
            return refused
        _STATE.active_cpu += 1
        _STATE.reservations.append(Reservation(
            ram_bytes=ram_bytes, disk_bytes=need, volume=str(volume), kind=kind))
        return Admission(True)


def admit_render(volume: Path, *, ram_bytes: int, disk_bytes: int) -> Admission:
    with _STATE.lock:
        if _STATE.active_cpu >= CPU_WORKERS_INITIAL:
            return Admission(False, "CPU_BUSY", wait="busy")
        if _STATE.active_ml >= ML_WORKERS and ram_bytes > _effective_ram_ceiling() // 2:
            # ML nicht parallel zu grossen CPU-Jobs.
            return Admission(False, "ML_BUSY", wait="busy")
        refused = _ram_decision(ram_bytes)
        if refused is not None:
            return refused
        refused, need = _disk_decision(volume, disk_bytes)
        if refused is not None:
            return refused
        _STATE.active_cpu += 1
        _STATE.reservations.append(Reservation(
            ram_bytes=ram_bytes, disk_bytes=need, volume=str(volume), kind="render"))
        return Admission(True)


def release(volume: Path, *, ram_bytes: int, disk_bytes: int,
            kind: str = "analysis") -> None:
    """Gibt eine Reservierung genau einmal frei.

    ``admit_analysis``/``admit_render`` speichern ``disk_bytes`` ggf. auf
    :func:`disk_minimum` angehoben. Der Aufrufer kennt diesen Wert nicht
    zwingend; deshalb identifizieren wir die Reservierung primaer ueber
    ``(volume, ram_bytes, kind)`` (RAM ist pro Aufruf eindeutig) und
    akzeptieren zusaetzlich exakte Disk-Treffer. So bleibt die Buchfuehrung
    auch bei angehobenem Disk-Wert konsistent und ``CPU_BUSY``-Schleifen
    entstehen nicht.
    """
    with _STATE.lock:
        match = None
        exact = None
        for i, r in enumerate(_STATE.reservations):
            if r.kind == kind and r.volume == str(volume) and r.ram_bytes == ram_bytes:
                if r.disk_bytes == disk_bytes and exact is None:
                    exact = i
                if match is None:
                    match = i
        chosen = exact if exact is not None else match
        if chosen is None:
            # Nicht vorhanden: nichts tun statt Doppel-Freigabe zu riskieren.
            return
        _STATE.reservations.pop(chosen)
        if kind == "ml" and _STATE.active_ml > 0:
            _STATE.active_ml -= 1
        elif kind == "render" and _STATE.active_cpu > 0:
            _STATE.active_cpu -= 1
        elif _STATE.active_cpu > 0:
            _STATE.active_cpu -= 1


def worker_env() -> dict[str, str]:
    """Umgebungsvariablen fuer Worker-Prozesse (Threads begrenzen)."""
    env = dict(os.environ)
    for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        env[key] = BLAS_THREADS
    # FFmpeg liest ``-threads`` als CLI-Argument; hier setzen wir kein
    # globales FFMPEG-Env, um fremde Tools nicht zu beeinflussen.
    env["FOLEY_FFMPEG_THREADS"] = FFMPEG_THREADS
    return env


def disk_report(project_root: Path, volume_hint: Optional[Path] = None) -> dict[str, Any]:
    """Kleiner Disk-Report fuer UI/Debug (keine Loeschvorgaenge)."""
    volume = volume_hint or project_root
    free = free_disk_bytes(volume)
    return {
        "volume": str(volume),
        "free_bytes": free,
        "minimum_bytes": disk_minimum(),
        "ram_ceiling_bytes": _effective_ram_ceiling(),
        "reserved_ram_bytes": _reserved_ram(),
        "active_cpu": _STATE.active_cpu,
        "active_ml": _STATE.active_ml,
        "cpu_slots": current_cpu_workers(),
        "disks": [
            {
                "path": str(volume),
                "free_bytes": free,
            }
        ] if volume is not None else [],
    }


__all__ = [
    "Admission", "Reservation", "admit_analysis", "admit_render", "release",
    "reset_for_tests", "set_ram_ceiling_for_tests", "set_disk_min_for_tests",
    "current_cpu_workers", "estimate_analysis_ram", "estimate_analysis_disk",
    "estimate_render_ram", "estimate_render_disk", "disk_minimum",
    "disk_report", "worker_env",
    "CPU_WORKERS_INITIAL", "CPU_WORKERS_MIN", "ML_WORKERS",
    "WORKER_RAM_BUDGET", "UI_RAM_RESERVE", "DISK_MIN_ABS", "DISK_SAFETY",
    "OOM_RETRIES_MAX", "TRANSIENT_RETRIES_MAX", "ANALYSIS_MAX_SECONDS",
    "BLAS_THREADS", "FFMPEG_THREADS",
]
