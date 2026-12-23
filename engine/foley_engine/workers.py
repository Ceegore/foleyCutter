"""Worker-Prozess fuer Batch-Analyse (P4).

Startet als ``spawn``-Prozess (Windows) mit ausschliesslich JSON-tauglichen
Metadaten. Der Worker:

* oeffnet die WAV-Datei ueber :func:`foley_engine.lib.media.inspect_pcm`
  (native Float32-WAV, respektiert das tatsaechliche Format auf Platte),
* verifiziert SHA-256 und Framezahl gegen die vom Controller gelieferten
  Werte (immutable Artefakt),
* ruft :func:`foley_engine.lib.segment.analyze` auf (reine Analyse, keine
  DB-Beruehrung),
* schreibt das Ergebnis als ein JSON-Objekt (LFS) auf die unidirektionale
  Pipe. Kein Pickle von Nutzdaten; nur ``json.dumps``.

Fehler werden als ``{"kind": "error", "code": ..., "message": ...}``
gemeldet. Der Controller prueft jeden Wert gegen ein Whitelist-Schema, bevor
er in die DB gelangt.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Mapping

def _trace(message: str) -> None:
    """Optionale Zeitspur (``FOLEY_WORKER_TRACE=<Datei>``) fuer die Diagnose.

    Ohne die Umgebungsvariable passiert nichts. Mit ihr schreiben Controller
    und Worker je Schritt eine Zeile ``<zeit> <pid> <schritt>``; so laesst sich
    belegen, ob Zeit im Prozessstart, im Import, im Lesen oder in der Analyse
    verloren geht.
    """
    path = os.environ.get("FOLEY_WORKER_TRACE")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{time.time():.3f} {os.getpid()} {message}\n")
    except OSError:
        pass


_trace("workers module imported")

# Begrenzung der gelieferten Nutzdaten pro Worker-Lauf (Bytes, UTF-8 JSON).
RESULT_LIMIT = 4 * 1024 * 1024
# Lesezugriff nur mit Filesize-Check.
MAX_EVENTS = 1024


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _error(code: str, message: str = "") -> dict[str, Any]:
    return {"kind": "error", "code": code, "message": message[:200]}


def _load_signal(audio_path: Path, sidecar_path: Path, ff: str, fp: str,
                 expected_sha: str, expected_frames: int,
                 expected_rate: int, expected_channels: int):
    """Laedt die WAV in ein ``[frames,channels]``-Array, prueft Identitaet.

    Der Sidecar wird nicht interpretiert; nur seine Existenz wird verlangt,
    damit ein halber Publish (Audio ohne Sidecar) nicht als gueltig gilt.
    Die eigentliche Provenance-Wahrheit liegt in der DB.
    """
    # Import hier, damit ``spawn`` nicht den kompletten Engine-Import im
    # Child vor dem Fork ausfuehrt (Win nutzt spawn).
    from .lib.pcm_track import PcmTrack  # local import

    if not audio_path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    if not sidecar_path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    _trace("task: hashing track")
    if _sha256_file(audio_path) != expected_sha:
        raise ValueError("HASH_MISMATCH")
    _trace("task: hash ok")
    # Der Hash beweist die Bytes; der Track wird direkt gelesen statt noch
    # einmal durch FFmpeg in eine float64-Kopie dekodiert.
    try:
        view = PcmTrack(audio_path)
    except (OSError, ValueError) as exc:
        raise ValueError("FORMAT_MISMATCH") from exc
    if view.frames != int(expected_frames):
        raise ValueError("HASH_MISMATCH")
    if view.rate != int(expected_rate):
        raise ValueError("FORMAT_MISMATCH")
    if view.channels != int(expected_channels):
        raise ValueError("FORMAT_MISMATCH")
    # Die Analyse streamt den Track blockweise direkt aus der Datei: der
    # Speicherbedarf haengt nicht mehr von der Laenge der Quelle ab.
    return view, view.rate


def _summarize_events(events: list) -> list[dict[str, Any]]:
    """Reduziert Events auf stabile, DB-taugliche Felder.

    Die Analyse liefert absichtlich ueber ``alternatives`` und
    ``diagnostics`` viel Kontext; wir behalten nur, was fuer spaetere
    Determinismuspruefung und JSON-Groesse notwendig ist.
    """
    out: list[dict[str, Any]] = []
    for ev in events[:MAX_EVENTS]:
        if not isinstance(ev, Mapping):
            continue
        try:
            start = int(ev["start_frame"])
            end = int(ev["end_frame"])
        except (KeyError, TypeError, ValueError):
            continue
        if end <= start or start < 0:
            continue
        flags = [str(f) for f in (ev.get("flags") or []) if isinstance(f, str)]
        diag = ev.get("diagnostics") if isinstance(ev.get("diagnostics"), Mapping) else {}
        alts = []
        for alt in (ev.get("alternatives") or [])[:4]:
            if not isinstance(alt, Mapping):
                continue
            try:
                alts.append({
                    "hypothesis": str(alt.get("hypothesis", ""))[:64],
                    "start_frame": int(alt["start_frame"]),
                    "end_frame": int(alt["end_frame"]),
                })
            except (KeyError, TypeError, ValueError):
                continue
        score = ev.get("score")
        try:
            score = float(score) if score is not None else None
        except (TypeError, ValueError):
            score = None
        safe = {}
        for key in ("safe_pre", "safe_tail"):
            value = ev.get(key)
            safe[key] = int(value) if isinstance(value, int) and not isinstance(value, bool) \
                and 0 <= value <= end - start else 0
        out.append({
            "start_frame": start,
            "end_frame": end,
            "safe_pre": safe["safe_pre"],
            "safe_tail": safe["safe_tail"],
            "score": score,
            "flags": flags[:32],
            "diagnostics": {
                "anchor_proxy_frame": diag.get("anchor_proxy_frame"),
                "anchor_z": diag.get("anchor_z"),
                "reason": diag.get("reason"),
                "profile": diag.get("profile"),
                "event_index": diag.get("event_index"),
            },
            "alternatives": alts,
        })
    return out


# Zustand eines warmen Worker-Prozesses (modulglobale Kopie pro gespawntem Kind).
# Wird ueber das Hauptmodul gesetzt, damit das Kind nicht von einem
# Unpickelbaren Objekt abhaengt.
_WORKER_STATE: dict[str, Any] = {
    "conn": None,
    "project_root": None,
    "max_jobs": 24,
    "idle_timeout": 300.0,
}

# Maximale Jobs pro Worker, bevor er sich recycelt (Neustart durch Controller).
_BASE_MAX_JOBS = 24


def set_worker_state(conn, project_root: str, *, max_jobs: int, idle_timeout: float) -> None:
    """Setzt den Kontext des warmen Workers (im Kind aufgerufen)."""
    _WORKER_STATE["conn"] = conn
    _WORKER_STATE["project_root"] = str(project_root)
    _WORKER_STATE["max_jobs"] = max(1, int(max_jobs))
    _WORKER_STATE["idle_timeout"] = max(1.0, float(idle_timeout))


def _detect_worker_state(conn, project_root: str, max_jobs: int, idle_timeout: float) -> None:
    """Sicherer Spawn-Einstieg: setzt den Zustand nochmals, falls der
    Kindprozess vor ``set_worker_state`` initialisiert wurde."""
    _WORKER_STATE["conn"] = conn
    _WORKER_STATE["project_root"] = str(project_root)
    _WORKER_STATE["max_jobs"] = max(1, int(max_jobs))
    _WORKER_STATE["idle_timeout"] = max(1.0, float(idle_timeout))


def _send_raw(conn, raw: bytes) -> bool:
    """Sendet einen bereits JSON-serialisierten Block ueber die Pipe.

    Ueber ``send_bytes`` wird die Nachricht laengenpraefixiert; das
    Multiprocessing-Transport schreibt vollstaendig oder legt einen
    ``OSError``/``ValueError`` vor. Wir senden in einem Stueck, damit die
    Grenze ``RESULT_LIMIT`` gilt. Fehler werden an den Aufrufer gemeldet,
    damit der Worker sauber endet (keepalive-Antworten duerfen nie
    verschluckt werden).
    """
    try:
        conn.send_bytes(raw)
        return True
    except (OSError, ValueError, EOFError):
        return False


def _send(conn, obj: dict[str, Any]) -> None:
    try:
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        raw = json.dumps(_error("WORKER_JSON")).encode("utf-8")
    if len(raw) > RESULT_LIMIT:
        raw = json.dumps(_error("WORKER_RESULT_TOO_LARGE")).encode("utf-8")
    _send_raw(conn, raw)


def _run(payload: dict[str, Any], *, batch_result: dict[str, Any]) -> None:
    """Fuehrt eine Analyse aus und legt das Ergebnis *in* ``batch_result`` ab.

    Kein modulglobaler Ergebnis-Puffer mehr, damit ein Fehler im vorherigen
    Lauf ein spaeteres Ergebnis nicht verunreinigt.
    """
    try:
        audio_path = Path(payload["audio_path"])
        sidecar_path = Path(payload["sidecar_path"])
        ff = str(payload["ffmpeg"])
        fp = str(payload["ffprobe"])
        expected_sha = str(payload["audio_sha"])
        expected_frames = int(payload["frame_count"])
        expected_rate = int(payload["sample_rate"])
        expected_channels = int(payload["channel_count"])
        profile = str(payload["profile"])
        attempt_uuid = str(payload["attempt_uuid"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("BAD_PAYLOAD") from exc
    if profile not in ("general", "event", "impulse", "texture"):
        raise ValueError("UNSUPPORTED_PROFILE")
    if expected_frames <= 0 or expected_rate <= 0 or expected_channels <= 0:
        raise ValueError("INVALID_TRACK")

    x, rate = _load_signal(audio_path, sidecar_path, ff, fp, expected_sha,
                           expected_frames, expected_rate, expected_channels)
    # Lokaler Import: Segment haengt an scipy/numpy, das im spawn-Kind sowieso
    # geladen wird.
    _trace("task: track loaded")
    from .lib import segment as lib_segment
    _trace("task: detector imported")
    try:
        events = lib_segment.analyze(x, rate, profile)
        _trace("task: analysed")
    except ValueError as exc:
        msg = str(exc)
        if msg in ("INVALID_SIGNAL", "UNSUPPORTED_PROFILE", "UNSUPPORTED_RATE"):
            raise ValueError(msg)
        raise ValueError("ANALYZE_FAILED")

    # Reine Stille/Silence -> kein Vorschlag, Item wird als Vorlage-Fehler
    # (nicht Retry) gemeldet.
    if len(events) == 1 and ("SILENCE" in events[0].get("flags", []) or
                             "EMPTY_SIGNAL" in events[0].get("flags", []) or
                             "NO_VALID_EVENTS" in events[0].get("flags", [])):
        batch_result.update(_error("NO_EVENTS"))
        return
    filtered = [ev for ev in events if isinstance(ev, Mapping)
                and not any(f in (ev.get("flags") or [])
                            for f in ("NO_VALID_EVENTS", "SILENCE", "EMPTY_SIGNAL"))]
    if not filtered:
        batch_result.update(_error("NO_EVENTS"))
        return
    summaries = _summarize_events(filtered)
    if not summaries:
        batch_result.update(_error("NO_EVENTS"))
        return
    batch_result.update({
        "kind": "ok",
        "attempt_uuid": attempt_uuid,
        "sample_rate": rate,
        "events": summaries,
        "profile": profile,
        "event_count": len(summaries),
        # Mehr gefunden, als ein Lauf uebernimmt (``MAX_EVENTS``): die Zahl
        # geht mit, damit der Stapel es melden kann statt still zu kappen.
        "event_total": len(filtered),
        "engine": {"segment_version": getattr(lib_segment, "SEGMENT_VERSION", "unknown")},
    })


def _run_task_safe(payload: dict[str, Any]) -> dict[str, Any]:
    """Fuehrt eine Aufgabe aus und liefert ein frisches Ergebnis-Dict."""
    out: dict[str, Any] = {}
    try:
        _run(payload, batch_result=out)
    except ValueError as exc:
        return _error(str(exc) or "WORKER_ERROR")
    except Exception as exc:  # noqa: BLE001 - kein Traceback in die Pipe
        return _error("WORKER_CRASH", type(exc).__name__)
    if not out:
        return _error("WORKER_EMPTY")
    return out


def analyze_task(payload: dict[str, Any], conn) -> None:
    """Einmaliger Worker-Einstieg (spawn-tauglich, Alt-API).

    Fuehrt genau eine Analyse aus, sendet genau ein JSON-Objekt und schliesst
    die Pipe. Wird von Tests und fuer die einmalige Fallback-Ausfuehrung
    genutzt; ``batch`` verwendet den warmen Worker-Loop.
    """
    result = _run_task_safe(payload)
    _send(conn, result)
    try:
        conn.close()
    except Exception:
        pass


def worker_loop_main(conn, project_root: str, max_jobs: int, idle_timeout: float) -> None:
    """Warmer Worker: nimmt Aufgaben ueber Duplex-Pipe entgegen, bis EOF.

    Protokoll (nur JSON, kein Pickle von Nutzdaten):

    * Controller -> Worker: ``{"kind":"task","payload":{...}}`` oder
      ``{"kind":"bye"}``.
    * Worker -> Controller: ``{"kind":"ready"}`` einmal nach dem Start,
      danach pro Task ein Ergebnis mit ``"kind":"ok"`` oder ``"kind":"error"``
      und ``attempt_uuid`` (bei Tasks) im Envelope.

    Nach ``max_jobs`` Aufgaben oder nach ``idle_timeout`` ohne neue Aufgabe
    beendet sich der Worker selbst. Bei Pipe-EOF sofort.
    """
    _WORKER_STATE["conn"] = conn
    _trace("worker loop started")
    counter = 0
    idle = float(idle_timeout)
    limit = max(1, int(max_jobs))
    while True:
        try:
            if not conn.poll(idle):
                break
            raw = conn.recv_bytes()
        except (EOFError, OSError, ValueError):
            break
        if len(raw) > RESULT_LIMIT:
            _send(conn, _error("WORKER_PAYLOAD_TOO_LARGE"))
            break
        try:
            msg = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            _send(conn, _error("WORKER_PROTOCOL"))
            break
        if not isinstance(msg, dict):
            _send(conn, _error("WORKER_PROTOCOL"))
            break
        kind = msg.get("kind")
        if kind == "bye":
            break
        if kind != "task":
            _send(conn, _error("WORKER_PROTOCOL"))
            break
        payload = msg.get("payload")
        if not isinstance(payload, dict):
            _send(conn, _error("BAD_PAYLOAD"))
            counter += 1
            if counter >= limit:
                break
            continue
        _trace("task received")
        result = _run_task_safe(payload)
        _trace("task finished kind=" + str(result.get("kind")) + " code=" + str(result.get("code")))
        # attempt_uuid aus dem Task immer in den Envelope spiegeln, damit der
        # Controller veraltete Antworten sicher verwerfen kann.
        if isinstance(payload.get("attempt_uuid"), str):
            result["attempt_uuid"] = payload["attempt_uuid"]
        _send(conn, result)
        counter += 1
        if counter >= limit:
            break
    try:
        conn.close()
    except Exception:
        pass


def spawn_context():
    import multiprocessing
    return multiprocessing.get_context("spawn")


def _spawn_process(conn, project_root: str, *, max_jobs: int,
                   idle_timeout: float, name: str):
    ctx = spawn_context()
    try:
        proc = ctx.Process(
            target=_worker_bootstrap,
            args=(conn, project_root, max_jobs, idle_timeout),
            name=name,
        )
        proc.daemon = False
        proc.start()
    except Exception:
        try:
            conn.close()
        except Exception:
            pass
        raise
    return proc


def _worker_bootstrap(conn, project_root: str, max_jobs: int, idle_timeout: float) -> None:
    """Spawn-Ziel: setzt den Worker-Zustand und startet den Loop."""
    trace = os.environ.get("FOLEY_WORKER_TRACE")
    if trace:
        # Diagnose: alle Thread-Stacks periodisch in eine Datei neben der Spur.
        try:
            import faulthandler
            _dump = open(trace + f".stacks.{os.getpid()}", "w", encoding="utf-8")
            faulthandler.dump_traceback_later(45, repeat=True, file=_dump)
        except (OSError, RuntimeError):
            pass
    _detect_worker_state(conn, project_root, max_jobs, idle_timeout)
    worker_loop_main(conn, project_root, max_jobs, idle_timeout)


def spawn_analyze(payload: dict[str, Any]):
    """Startet den Worker im spawn-Kontext; gibt ``(proc, read_conn)`` zurück."""
    ctx = spawn_context()
    read_conn, write_conn = ctx.Pipe(duplex=False)
    try:
        proc = ctx.Process(target=analyze_task, args=(payload, write_conn),
                           name=f"foley-analysis-{payload.get('attempt_uuid','')[:8]}")
        proc.daemon = False
        proc.start()
    except Exception:
        try:
            read_conn.close()
        finally:
            write_conn.close()
        raise
    finally:
        try:
            write_conn.close()
        except Exception:
            pass
    return proc, read_conn


def spawn_warm_worker(project_root: str, *, max_jobs: int = _BASE_MAX_JOBS,
                      idle_timeout: float = 300.0):
    """Startet einen warmen Duplex-Worker; gibt ``(proc, conn)`` zurueck.

    Der Controller haelt ``conn``; der Worker nutzt die andere Seite. Der
    Worker bleibt nach einer Aufgabe am Leben und erwartet die naechste.
    """
    ctx = spawn_context()
    parent_conn, child_conn = ctx.Pipe(duplex=True)
    proc = _spawn_process(child_conn, project_root, max_jobs=max_jobs,
                          idle_timeout=idle_timeout,
                          name=f"foley-analysis-warm-{project_root[-8:]}")
    # Das Kind hat seine Portion der Pipe geerbt; wir schliessen unsere
    # Kopie, damit EOF auf der Gegenseite zuverlaessig ankommt.
    try:
        child_conn.close()
    except Exception:
        pass
    return proc, parent_conn


def send_task(conn, payload: dict[str, Any]) -> bool:
    """Sendet eine Aufgabe als JSON ueber die Duplex-Pipe."""
    msg = {"kind": "task", "payload": payload}
    try:
        raw = json.dumps(msg, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        return False
    if len(raw) > RESULT_LIMIT:
        return False
    return _send_raw(conn, raw)


def send_bye(conn) -> None:
    try:
        raw = json.dumps({"kind": "bye"}).encode("utf-8")
        _send_raw(conn, raw)
    except Exception:
        pass


def _parse_message(raw: bytes) -> dict[str, Any]:
    if len(raw) > RESULT_LIMIT:
        return _error("WORKER_RESULT_TOO_LARGE")
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error("WORKER_JSON")
    if not isinstance(obj, dict):
        return _error("WORKER_JSON")
    return obj


def _proc_alive(proc: Any) -> bool:
    """Prueft Prozessleben defensiv (spawn-Proc auf Windows)."""
    if proc is None:
        return False
    try:
        return bool(proc.is_alive())
    except (OSError, ValueError):
        return False


def _poll_with_proc(conn, budget: float, proc: Any) -> bool:
    """Wartet auf Pipe-Daten, solange der Prozess lebt.

    Ohne ``proc`` bleibt das Verhalten identisch (ein ``poll(budget)``).
    Mit ``proc`` wird in kleinen Scheiben (<=50 ms) gewartet und sofort
    abgebrochen, sobald der Prozess beendet ist. Ein bereits fertiges
    Ergebnis im Pipe-Puffer behaelt den Vorrang, damit ein sauberes Ende
    nicht als Crash fehlinterpretiert wird.
    """
    if proc is None:
        return bool(conn.poll(max(0.0, float(budget))))
    total = max(0.0, float(budget))
    deadline = time.monotonic() + total
    while True:
        remaining = deadline - time.monotonic()
        slice_budget = 0.05 if remaining > 0.05 else max(0.0, remaining)
        try:
            if conn.poll(slice_budget):
                return True
        except (OSError, ValueError, EOFError):
            return False
        if total <= 0.0:
            return False
        if not _proc_alive(proc):
            return False
        if time.monotonic() >= deadline:
            return False


def read_result(conn, budget: float, *, proc: Any = None) -> dict[str, Any]:
    """Liest genau ein JSON-Objekt mit Deadline; ohne Blockierung.

    Optional prueft ``proc`` (spawn-Prozess) auf Leben: ist er bereits
    beendet, wird nur noch ein einzelner nichtblockierender Read versucht;
    andernfalls wird sofort ``WORKER_CRASH`` gemeldet, statt bis zum
    Timeout zu warten.
    """
    if proc is not None and not _proc_alive(proc):
        # Ein bereits fertiges Ergebnis darf noch ankommen.
        try:
            if not conn.poll(0):
                return _error("WORKER_CRASH")
        except (OSError, ValueError, EOFError):
            return _error("WORKER_CRASH")
    else:
        if not _poll_with_proc(conn, budget, proc):
            if proc is not None and not _proc_alive(proc):
                return _error("WORKER_CRASH")
            return {"kind": "timeout"}
    try:
        raw = conn.recv_bytes(RESULT_LIMIT + 1)
    except (EOFError, OSError, ValueError):
        return _error("WORKER_PIPE")
    if len(raw) > RESULT_LIMIT:
        return _error("WORKER_RESULT_TOO_LARGE")
    obj = _parse_message(raw)
    if obj.get("kind") in ("ok", "error"):
        return obj
    return _error("WORKER_PROTOCOL")


def read_message(conn, budget: float) -> dict[str, Any]:
    """Wie :func:`read_result`, akzeptiert zusaetzlich ``ready``/``bye``."""
    if not conn.poll(max(0.0, float(budget))):
        return {"kind": "timeout"}
    try:
        raw = conn.recv_bytes(RESULT_LIMIT + 1)
    except (EOFError, OSError, ValueError):
        return _error("WORKER_PIPE")
    if len(raw) > RESULT_LIMIT:
        return _error("WORKER_RESULT_TOO_LARGE")
    obj = _parse_message(raw)
    kind = obj.get("kind")
    if kind in ("ok", "error", "ready", "bye"):
        return obj
    return _error("WORKER_PROTOCOL")


def _priority_bonus() -> int:
    # Für den Fall, dass ein Worker ausnahmsweise nicht im Zeitfenster
    # antwortet: der Controller beendet ihn und wertet ``timeout``.
    return 0


__all__ = [
    "analyze_task", "spawn_analyze", "read_result", "read_message",
    "spawn_context", "spawn_warm_worker", "send_task", "send_bye",
    "RESULT_LIMIT", "worker_loop_main",
]

# ``sys`` bleibt importiert, damit ``spawn`` ``main`` nicht erneut startet
# (Python-Doku: freeze_support auf Windows).
if __name__ == "__main__":  # pragma: no cover
    sys.exit(0)
