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
from pathlib import Path
from typing import Any, Mapping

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
    from .lib import media as lib_media  # local import

    if not audio_path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    if not sidecar_path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    if _sha256_file(audio_path) != expected_sha:
        raise ValueError("HASH_MISMATCH")
    info, x = lib_media.inspect_pcm(ff, fp, audio_path)
    if int(info["frames"]) != int(expected_frames):
        raise ValueError("HASH_MISMATCH")
    if int(info["sample_rate"]) != int(expected_rate):
        raise ValueError("FORMAT_MISMATCH")
    if int(info["channels"]) != int(expected_channels):
        raise ValueError("FORMAT_MISMATCH")
    return x, int(info["sample_rate"])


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
        out.append({
            "start_frame": start,
            "end_frame": end,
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


def analyze_task(payload: dict[str, Any], conn) -> None:
    """Worker-Hauptfunktion (Modul-Ebene, spawn-tauglich).

    ``conn`` ist das Schreibende einer unidirektionalen Pipe. Es wird genau
    ein JSON-Objekt gesendet und die Pipe danach geschlossen.
    """
    try:
        _run(payload)
    except ValueError as exc:
        _send(conn, _error(str(exc) or "WORKER_ERROR"))
    except Exception as exc:  # noqa: BLE001 - kein Traceback in die Pipe
        _send(conn, _error("WORKER_CRASH", type(exc).__name__))
    else:
        _send(conn, _run_result[0] if _run_result else _error("WORKER_EMPTY"))
    finally:
        try:
            conn.close()
        except Exception:
            pass


_run_result: list[dict[str, Any]] = []


def _send(conn, obj: dict[str, Any]) -> None:
    try:
        raw = json.dumps(obj, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        raw = json.dumps(_error("WORKER_JSON")).encode("utf-8")
    if len(raw) > RESULT_LIMIT:
        raw = json.dumps(_error("WORKER_RESULT_TOO_LARGE")).encode("utf-8")
    try:
        conn.send_bytes(raw)
    except (OSError, ValueError, EOFError):
        pass


def _run(payload: dict[str, Any]) -> None:
    del _run_result[:]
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
    from .lib import segment as lib_segment
    try:
        events = lib_segment.analyze(x, rate, profile)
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
        _run_result.append(_error("NO_EVENTS"))
        return
    filtered = [ev for ev in events if isinstance(ev, Mapping)
                and not any(f in (ev.get("flags") or [])
                            for f in ("NO_VALID_EVENTS", "SILENCE", "EMPTY_SIGNAL"))]
    if not filtered:
        _run_result.append(_error("NO_EVENTS"))
        return
    summaries = _summarize_events(filtered)
    if not summaries:
        _run_result.append(_error("NO_EVENTS"))
        return
    _run_result.append({
        "kind": "ok",
        "attempt_uuid": attempt_uuid,
        "sample_rate": rate,
        "events": summaries,
        "profile": profile,
        "event_count": len(summaries),
        "engine": {"segment_version": getattr(lib_segment, "SEGMENT_VERSION", "unknown")},
    })


def spawn_context():
    import multiprocessing
    return multiprocessing.get_context("spawn")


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


def read_result(conn, budget: float) -> dict[str, Any]:
    """Liest genau ein JSON-Objekt mit Deadline; ohne Blockierung."""
    if not conn.poll(max(0.0, float(budget))):
        return {"kind": "timeout"}
    try:
        raw = conn.recv_bytes()
    except (EOFError, OSError, ValueError):
        return _error("WORKER_PIPE")
    if len(raw) > RESULT_LIMIT:
        return _error("WORKER_RESULT_TOO_LARGE")
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _error("WORKER_JSON")
    if not isinstance(obj, dict):
        return _error("WORKER_JSON")
    kind = obj.get("kind")
    if kind not in ("ok", "error"):
        return _error("WORKER_PROTOCOL")
    return obj


def _priority_bonus() -> int:
    # Für den Fall, dass ein Worker ausnahmsweise nicht im Zeitfenster
    # antwortet: der Controller beendet ihn und wertet ``timeout``.
    return 0


__all__ = [
    "analyze_task", "spawn_analyze", "read_result", "spawn_context",
    "RESULT_LIMIT",
]

# ``sys`` bleibt importiert, damit ``spawn`` ``main`` nicht erneut startet
# (Python-Doku: freeze_support auf Windows).
if __name__ == "__main__":  # pragma: no cover
    sys.exit(0)
