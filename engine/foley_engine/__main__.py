"""CLI-Einstiegspunkt.

* ``python -m foley_engine doctor`` -- Umgebungsbericht, Exit 0/1.
* ``python -m foley_engine controller --stdio`` -- JSONL-Controller ueber
  stdin/stdout. Kein Log auf stdout; stderr bleibt strukturiert.
* ``python -m foley_engine batch --project <dir> --config <json>`` -- plant
  und startet einen Batch ueber dieselbe Controller-/Batch-Service-Schicht.
* ``python -m foley_engine verify --export <dir-or-zip>`` -- unabhaengige
  Manifest-Pruefung einer bereits publizierten Lieferung.

Die CLI teilt sich alle Services mit dem Controller. Es gibt keinen zweiten
Markdown-Parser; ein optionaler ``parse-requests``-Pfad wird hier nicht
angeboten.
"""

from __future__ import annotations

import argparse
import json
import logging
import multiprocessing
import os
import queue
import signal
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Mapping, Optional

from . import BUILD, CONTRACT_ID, PROTOCOL_VERSION
from .controller import Controller, build_controller, verify_export_dir
from .lib.i18n import load_language, tr
from .lib.rpc import (ServiceError, TransportError, dispatch_request,
                      encode_message, read_message)

_LOG = logging.getLogger("foley_engine")

# Bounded Queue fuer den stdin-Reader: verhindert unbegrenzten Speicher bei
# blockierendem Owner-Thread. 64 Nachrichten reichen fuer typische
# Pipeline-Nutzung; bei Ueberlauf sperrt der Reader selbst (Backpressure).
_READER_QUEUE_SIZE = 64
# Maximale Wartezeit im Owner-Loop, bevor ``tick`` erneut laeuft (100 ms
# Vorgabe, plus kleine Reserve fuer Timeout-Jitter).
_TICK_INTERVAL_S = 0.1
# Begrenzter Restart: max. ein Neustart des Readers pro Session.
_READER_RESTARTS_MAX = 1


# ---------------------------------------------------------------------------
# Logging (stderr, ohne private Pfade)
# ---------------------------------------------------------------------------

def _setup_logging(verbose: bool) -> None:
    handler = logging.StreamHandler(stream=sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG if verbose else logging.INFO)


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

def cmd_doctor(args: argparse.Namespace) -> int:
    try:
        controller = build_controller()
    except ServiceError as exc:
        print(json.dumps({"ok": False, "error": exc.code, "message": exc.message}))
        return 1
    report = controller.dispatch("doctor", {})
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if report.get("ok") else 1


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------

def cmd_verify(args: argparse.Namespace) -> int:
    path = Path(args.export)
    if not path.is_absolute():
        print(json.dumps({"status": "invalid", "error": "BAD_PATH"}))
        return 2
    try:
        report = verify_export_dir(path)
    except Exception as exc:  # noqa: BLE001 - CLI-Exitcode
        code = str(getattr(exc, "code", "") or "INTERNAL")
        print(json.dumps({"status": "invalid", "error": code}))
        return 2
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if report.get("status") == "ok" else 2


# ---------------------------------------------------------------------------
# controller --stdio
# ---------------------------------------------------------------------------

def _methods_map(controller: Controller) -> dict[str, Any]:
    def dispatch(method: str):
        def _call(params: Mapping[str, Any]) -> dict[str, Any]:
            return controller.dispatch(method, params)
        return _call
    # Nur Methoden aus dem geladenen Vertrag anbieten.
    names = sorted(controller._contract.keys())  # noqa: SLF001 - gleiche Klasse
    return {name: dispatch(name) for name in names}


def _default_project_root() -> Optional[Path]:
    """CLI: optionales Projekt aus --project oeffnen."""
    env = os.environ.get("FOLEY_PROJECT_ROOT", "").strip()
    if not env:
        return None
    candidate = Path(env)
    if not candidate.is_absolute():
        _LOG.error("bad_project_root")
        return None
    return candidate


class _StdoutWriter:
    """Serialisiert stdout-Schreibvorgaenge aus Owner- und Eventpfad.

    Antworten und Events duerfen sich nicht ineinander schieben; Bounded
    line-Atomik ist durch einen Lock plus ``write`` + ``flush`` gesichert.
    """

    def __init__(self, stream: Any) -> None:
        self._stream = stream
        self._lock = threading.Lock()

    def write(self, payload: Mapping[str, Any]) -> bool:
        try:
            line = encode_message(payload)
        except TransportError as exc:
            _LOG.error("response_oversize %s", exc)
            rid = str(payload.get("id", "") or "")
            fallback = {
                "v": 1, "type": "response", "id": rid,
                "error": {"code": "RESPONSE_TOO_LARGE",
                          "message": tr("Ergebnis zu gross", "The result is too large"),
                          "retryable": False, "details": {}},
            }
            try:
                line = encode_message(fallback)
            except TransportError:
                return False
        with self._lock:
            try:
                self._stream.write(line)
                self._stream.flush()
            except OSError:
                return False
        return True


class _StdinReader(threading.Thread):
    """Liest JSON-Zeilen aus ``stream`` in eine bounded ``queue``.

    EOF oder ein nicht mehr behebbarer Fehler setzt ``done`` und legt ein
    ``None``-Sentinel in die Queue. Friert der Reader ohne Sentinel, erkennt
    der Owner den Zustand nur ueber die Queue; darum ist die Reader-Schleife
    auf EOF/Transportfehler begrenzt. Kein Neustart nach bereits gelesenen
    Requests (bounded, ``_READER_RESTARTS_MAX``), weil eine neue Leseschleife
    die verbrauchte Byteposition nicht rekonstruieren kann.
    """

    def __init__(self, stream: Any, sink: "queue.Queue[Any]") -> None:
        super().__init__(name="foley-stdin-reader", daemon=True)
        self._stream = stream
        self._sink = sink

    def run(self) -> None:
        while True:
            try:
                message = read_message(self._stream)
            except TransportError as exc:
                _LOG.error("framing_error %s", exc)
                self._sink.put(_ReaderFailure(exc))
                return
            except OSError:
                self._sink.put(_ReaderFailure(TransportError("IO")))
                return
            if message is None:
                self._sink.put(None)
                return
            # Blocking put mit Backpressure; Queue ist bounded.
            self._sink.put(message)


class _ReaderFailure:
    def __init__(self, exc: TransportError) -> None:
        self.exc = exc


def _private_protocol_streams() -> tuple[Any, Any]:
    """Moves the JSON-lines pipes off fds 0/1 and returns ``(reader, writer)``.

    Why: the reader thread sits in a blocking read on the request pipe for the
    whole life of the controller. On Windows a child process is handed the
    parent's standard handles, and a pipe handle with a synchronous read
    pending blocks every other operation on it. The analysis worker touches
    its stdin while Python starts up, so it froze right there until the next
    request arrived on the pipe: a batch only moved while something happened
    to be polling, and stood still otherwise. The same sharing let any stray
    ``print`` in a child process write into the response pipe and break the
    protocol for the desktop app.

    Afterwards the protocol pipes are private, non-inheritable descriptors;
    fd 0 is the null device and fd 1 is stderr, which is all a child (or a
    library that prints) can reach.
    """
    try:
        # Only when the process really talks over its own fds 0 and 1. With
        # replaced streams (embedding, tests) the descriptors are not ours to
        # rearrange.
        if sys.stdin.buffer.fileno() != 0 or sys.stdout.buffer.fileno() != 1:
            return sys.stdin.buffer, sys.stdout.buffer
    except (AttributeError, OSError, ValueError):
        return sys.stdin.buffer, sys.stdout.buffer
    try:
        in_fd = os.dup(0)
        out_fd = os.dup(1)
        os.set_inheritable(in_fd, False)
        os.set_inheritable(out_fd, False)
        null_fd = os.open(os.devnull, os.O_RDWR)
        try:
            os.dup2(null_fd, 0)
            os.dup2(2, 1)
        finally:
            os.close(null_fd)
        return os.fdopen(in_fd, "rb"), os.fdopen(out_fd, "wb")
    except (OSError, ValueError):
        # No real descriptors (embedded interpreter, tests with fake streams):
        # fall back to the standard streams.
        return sys.stdin.buffer, sys.stdout.buffer


def _run_controller_loop(controller: Controller, args: argparse.Namespace) -> int:
    stdin, stdout = _private_protocol_streams()
    writer = _StdoutWriter(stdout)
    methods = _methods_map(controller)

    # Signale: sauberer Shutdown-Wunsch. Durch den Owner-Thread verarbeitet.
    def _graceful(_signum: int, _frame: Any) -> None:
        controller._shutdown = True  # noqa: SLF001 - Controller-Eigentuemer

    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is None:
            continue
        try:
            signal.signal(sig, _graceful)
        except (ValueError, OSError):
            pass

    sink: "queue.Queue[Any]" = queue.Queue(maxsize=_READER_QUEUE_SIZE)
    reader = _StdinReader(stdin, sink)
    reader.start()
    reader_restarts = 0

    while True:
        # Nichtblockierend drainen; tickt Batch und Shutdown-Status.
        try:
            item = sink.get(timeout=_TICK_INTERVAL_S)
            reader_eof = isinstance(item, type(None))
        except queue.Empty:
            item = _TICK_SENTINEL
            reader_eof = False

        # 1) Batch-Tick unabhaengig vom Request: nur Owner-Thread darf ticken.
        try:
            controller.tick()
        except Exception:  # noqa: BLE001 - kein Crash des Controllers
            _LOG.error("tick_failed: %s", traceback.format_exc(limit=4))

        if controller.shutdown_requested:
            _close_project_quiet(controller)
            return 0

        if reader_eof:
            _close_project_quiet(controller)
            return 0 if item is not _TICK_SENTINEL else 0

        if isinstance(item, _ReaderFailure):
            _LOG.error("framing_error %s", item.exc)
            _close_project_quiet(controller)
            return 1
        if item is _TICK_SENTINEL:
            if not reader.is_alive() and sink.empty() and \
                    reader_restarts < _READER_RESTARTS_MAX:
                # Begrenzter Restartversuch; fehlende Bytes sind nicht
                # rekonstruierbar, daher nur ein Versuch ohne Fortschritt.
                _LOG.error("reader_dead_without_eof")
                return 1
            continue

        message = item
        try:
            response = dispatch_request(message, methods)
        except TransportError as exc:
            _LOG.error("framing_error %s", exc)
            _close_project_quiet(controller)
            return 1
        if not writer.write(response):
            _close_project_quiet(controller)
            return 1
        if controller.shutdown_requested:
            _close_project_quiet(controller)
            return 0


def _close_project_quiet(controller: Controller) -> None:
    """Begrenzter Close ohne neue Jobs; Fehler duerfen nie werfen."""
    try:
        # Best-effort: Controller-State markiert Shutdown ohnehin; Projekt
        # wird ueber den regulaeren Close-Pfad (Ticks/Auftraege) beendet.
        if controller.project is not None:
            controller.dispatch("project.close", {})
    except Exception as exc:  # noqa: BLE001 - Shutdown-Pfad
        _LOG.error("close_project_failed %s", type(exc).__name__)
    try:
        controller.dispatch("shutdown", {})
    except Exception as exc:  # noqa: BLE001 - Shutdown-Pfad
        _LOG.error("shutdown_failed %s", type(exc).__name__)


_TICK_SENTINEL = object()


def cmd_controller(args: argparse.Namespace) -> int:
    initial_root = _default_project_root()
    try:
        controller = build_controller(initial_root=initial_root)
    except ServiceError as exc:
        _LOG.error("controller_init_failed %s", exc.code)
        return 1
    except Exception:  # noqa: BLE001 - z.B. StoreError beim initialen Open
        _LOG.error("controller_init_failed_unexpected")
        return 1
    return _run_controller_loop(controller, args)


# ---------------------------------------------------------------------------
# batch (Headless-CLI)
# ---------------------------------------------------------------------------

_BATCH_PROFILES = frozenset({"general", "event", "impulse", "texture"})


def _load_batch_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ServiceError("BATCH_CONFIG_MISSING", tr("batch config fehlt",
                                                      "Batch config is missing"))
    try:
        doc = json.loads(path.read_bytes())
    except (OSError, ValueError) as exc:
        raise ServiceError("BATCH_CONFIG_INVALID", tr("batch config unlesbar",
                                                      "Batch config cannot be read")) from exc
    if not isinstance(doc, dict):
        raise ServiceError("BATCH_CONFIG_INVALID", tr("batch config kein Objekt",
                                                      "Batch config is not an object"))
    ids = doc.get("assignment_ids")
    if not isinstance(ids, list) or not ids or len(ids) > 200:
        raise ServiceError("BATCH_CONFIG_INVALID", tr("assignment_ids ungueltig",
                                                      "assignment_ids is invalid"))
    for one in ids:
        if not isinstance(one, str) or not one:
            raise ServiceError("BATCH_CONFIG_INVALID", tr("assignment_id ungueltig",
                                                          "assignment_id is invalid"))
    profile = doc.get("profile", "general")
    if not isinstance(profile, str) or profile not in _BATCH_PROFILES:
        raise ServiceError("BATCH_CONFIG_INVALID", tr("profile ungueltig", "profile is invalid"))
    token = doc.get("mutation_token")
    if token is not None and (not isinstance(token, str) or not token):
        raise ServiceError("BATCH_CONFIG_INVALID", tr("mutation_token ungueltig",
                                                      "mutation_token is invalid"))
    return {"assignment_ids": ids, "profile": profile, "mutation_token": token}


def _wait_batch_terminal(controller: Controller, batch_id: str,
                         timeout_s: float = 1800.0) -> dict[str, Any]:
    """Pumpt ``controller.tick`` bis der Batch terminal ist oder Timeout.

    Polling ueber ``batch.status`` entspricht dem UI-Vertrag (snapshot-based,
    keine Events). Verifizierte Zaehler stammen ausschliesslich aus dem
    Snapshot; die CLI erfindet keine Prozentwerte.
    """
    import time as _time
    deadline = _time.monotonic() + timeout_s
    last: dict[str, Any] = {}
    while True:
        try:
            controller.tick()
        except Exception:  # noqa: BLE001 - CLI-Fortschritt
            _LOG.error("tick_failed: %s", traceback.format_exc(limit=4))
        last = controller.dispatch("batch.status", {"batch_id": batch_id})
        state = str(last.get("state", ""))
        if state in {"completed", "completed_with_issues", "cancelled", "failed", "interrupted"}:
            return last
        if _time.monotonic() > deadline:
            raise ServiceError("BATCH_TIMEOUT", tr("Batch hat Zeitlimit ueberschritten",
                                                   "The batch exceeded its time limit"),
                               details={"state": state})
        _time.sleep(_TICK_INTERVAL_S)


def cmd_batch(args: argparse.Namespace) -> int:
    root = Path(args.project)
    if not root.is_absolute():
        print(json.dumps({"ok": False, "error": "BAD_PROJECT"}))
        return 1
    if not root.is_dir():
        print(json.dumps({"ok": False, "error": "PROJECT_MISSING"}))
        return 1
    try:
        cfg = _load_batch_config(Path(args.config))
        controller = build_controller()
    except ServiceError as exc:
        print(json.dumps({"ok": False, "error": exc.code}))
        return 1
    if controller.project is not None:
        print(json.dumps({"ok": False, "error": "PROJECT_ALREADY_OPEN"}))
        return 1
    try:
        opened = controller.dispatch("project.open", {"root": str(root)})
        params: dict[str, Any] = {
            "assignment_ids": cfg["assignment_ids"],
            "profile": cfg["profile"],
            "mutation_token": cfg["mutation_token"] or f"cli-{BUILD}-{os.getpid()}-create",
        }
        created = controller.dispatch("batch.create", params)
        start_params: dict[str, Any] = {
            "batch_id": created["batch_id"],
            "mutation_token": f"cli-{BUILD}-{os.getpid()}-start",
        }
        controller.dispatch("batch.start", start_params)
        final = _wait_batch_terminal(controller, created["batch_id"])
    except ServiceError as exc:
        print(json.dumps({"ok": False, "error": exc.code, "message": exc.message}))
        try:
            controller.dispatch("project.close", {})
            controller.dispatch("shutdown", {})
        except Exception:  # noqa: BLE001 - kein zweiter Fehler nach CLI-Abbruch
            pass
        return 1
    try:
        controller.dispatch("project.close", {})
        controller.dispatch("shutdown", {})
    except Exception:  # noqa: BLE001 - bereits finaler Zustand
        pass
    state = final.get("state")
    failed = final.get("failed", 0)
    review_needed = final.get("review_needed")
    if review_needed is None:
        review_needed = state in {"completed", "completed_with_issues", "interrupted"}
    out = {
        "ok": state == "completed" and failed == 0,
        "review_needed": bool(review_needed),
        "project_id": opened.get("project_id"),
        "batch_id": final.get("batch_id"),
        "state": state,
        "total": final.get("total"),
        "succeeded": final.get("succeeded"),
        "failed": failed,
    }
    print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False))
    if state == "interrupted":
        return 1
    if state in {"completed", "completed_with_issues"}:
        return 2 if bool(review_needed) or state == "completed_with_issues" else 0
    return 1


# ---------------------------------------------------------------------------
# tools (FFmpeg einer installierten App eintragen und pruefen)
# ---------------------------------------------------------------------------

def cmd_tools(args: argparse.Namespace) -> int:
    """One JSON line on stdout; exit code 0 only when the tools are usable."""
    from . import toolsetup
    try:
        if args.tools_cmd == "register":
            out = toolsetup.register(args.ffmpeg, args.ffprobe, args.config)
        else:
            out = toolsetup.check(args.config)
    except ServiceError as exc:
        print(json.dumps({"ok": False, "code": exc.code, "message": exc.message},
                         ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False, sort_keys=True))
    return 0


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="foley_engine")
    parser.add_argument("--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor")
    p_doc.set_defaults(func=cmd_doctor)

    p_ctl = sub.add_parser("controller")
    p_ctl.add_argument("--stdio", action="store_true", help=tr("JSONL auf stdin/stdout",
                                                               "JSONL on stdin/stdout"))
    p_ctl.set_defaults(func=cmd_controller)

    p_bat = sub.add_parser("batch")
    p_bat.add_argument("--project", required=True, help=tr("Projektordner (absolut)",
                                                           "Project folder (absolute path)"))
    p_bat.add_argument("--config", required=True, help=tr("Batch-Konfiguration (JSON)",
                                                          "Batch configuration (JSON)"))
    p_bat.set_defaults(func=cmd_batch)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--export", required=True, help=tr("Ordner oder ZIP", "Folder or ZIP"))
    p_ver.set_defaults(func=cmd_verify)

    p_tools = sub.add_parser("tools")
    tools_sub = p_tools.add_subparsers(dest="tools_cmd", required=True)
    p_reg = tools_sub.add_parser("register")
    p_reg.add_argument("--ffmpeg", required=True)
    p_reg.add_argument("--ffprobe", required=True)
    p_reg.add_argument("--config", required=True,
                       help=tr("Zieldatei tools.json (absolut)",
                               "Target file tools.json (absolute path)"))
    p_reg.set_defaults(func=cmd_tools)
    p_chk = tools_sub.add_parser("check")
    p_chk.add_argument("--config", required=True)
    p_chk.set_defaults(func=cmd_tools)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    load_language()
    parser = _parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)
    if args.cmd == "controller" and not args.stdio:
        parser.error(tr("controller benoetigt --stdio", "controller requires --stdio"))
    try:
        return int(args.func(args))
    except ServiceError as exc:
        _LOG.error("%s: %s", exc.code, exc.message)
        return 1
    except Exception:  # noqa: BLE001 - CLI-Exitcode
        _LOG.error("fatal: %s", traceback.format_exc(limit=4))
        return 1


if __name__ == "__main__":
    # Windows/Packaging: explizite ``spawn``-Erwartung; freeze_support()
    # ist no-op im Entwicklungsmodus und verhindert Worker-Rekursion im
    # gefrorenen Build.
    multiprocessing.freeze_support()
    _code = main()
    # Der Stdin-Leser ist ein Daemon-Thread, der in einem blockierenden Read
    # haengt, solange die Gegenseite die Pipe offen haelt. Beim normalen
    # Interpreter-Ende versucht Python, den Puffer von ``sys.stdin`` zu
    # sperren, den dieser Thread haelt, und bricht mit "Fatal Python error:
    # _enter_buffered_busy" ab: ein sauberer Shutdown sah nach aussen wie ein
    # Absturz aus. Zu diesem Zeitpunkt ist das Projekt geschlossen und alles
    # geschrieben; also Ausgaben leeren und den Prozess direkt beenden.
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.flush()
        except Exception:  # noqa: BLE001 - Ausgabe kann bereits geschlossen sein
            pass
    os._exit(_code if isinstance(_code, int) else 1)


