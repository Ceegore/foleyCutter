#!/usr/bin/env python3
"""Windows-Benchmark-Treiber fuer den Controller einer installierten Foley Sound Studio.

Fuehrt die reale Aussenflaeche ``python -B -m foley_engine controller --stdio``
in der Installation aus und misst den Lade-/Analysepfad ueber JSON Lines:

* ``project.create``
* ``import.preview`` + ``import.commit`` (alle Quellen in einem Aufruf, bei
  kleinerem Cap in Chunks)
* ``tracks.list`` (Anzahl muss ``count`` sein)
* optional Reimport (Dedup-Zeit)
* optional ``batch.create``/``batch.start`` + gebundenes Polling bis zu einem
  echten Endzustand; danach ``candidates.list``
* ``project.close`` + ``project.open`` mit persistenter Anzahl und Zeit

Alle Ausgaben, Prozesse und Metriken liegen unter einem eindeutigen
``<repo>/.local/load-<id>``. Es werden keine Umgebungsvariablen-Secrets
protokolliert und keine fremden Prozesse beendet. Gesamtdeadline: 2 Stunden.

Nur stdlib (Windows). Abhaengigkeiten: ``scripts/win_metrics.py`` (Geschwister).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

# Geschwistermodul importierbar machen (stdlib only).
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from win_metrics import Monitor  # noqa: E402


# ---------------------------------------------------------------------------
# Konstanten
# ---------------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[1]
TOTAL_DEADLINE_S = 2 * 60 * 60
BATCH_POLL_TIMEOUT_S = 90 * 60
BATCH_POLL_INTERVAL_S = 1.0
PROGRESS_INTERVAL_S = 5.0
IMPORT_CHUNK = 32                  # rpc.json import paths maxItems 64, Gruppen von 32
TERMINAL_BATCH_STATES = frozenset({
    "completed", "completed_with_issues", "cancelled", "interrupted",
})
VALID_COUNTS = (5, 100, 500)


class DriverError(Exception):
    """Fachlicher Abbruch mit stabilem Code."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code


# ---------------------------------------------------------------------------
# JSONL-Controller-Client (analog zu den RPC-Tests, aber stdlib-only)
# ---------------------------------------------------------------------------

class ControllerProcess:
    """Duennner JSONL-Client mit nicht-blockierender Pipe-Behandlung."""

    def __init__(self, installed: Path, run_dir: Path,
                 deadline: float) -> None:
        self.installed = installed
        self.run_dir = run_dir
        self.deadline = deadline
        self._stderr_path = run_dir / "controller.stderr.log"
        self._stderr_handle = self._stderr_path.open("wb")
        self._proc: Optional[subprocess.Popen] = None

        engine = installed / "engine"
        if not (engine / "foley_engine").is_dir():
            raise DriverError("ENGINE_MISSING", f"engine fehlt: {engine}")
        if not (installed / ".local" / "tools.json").is_file():
            raise DriverError("TOOLS_CONFIG_MISSING",
                              f"tools.json fehlt: {installed / '.local' / 'tools.json'}")

        python_exe = (REPO / ".venv" / "Scripts" / "python.exe" if installed.resolve() == REPO.resolve() else installed / "python.exe")
        if not python_exe.is_file():
            raise DriverError("PYTHON_MISSING", f"python.exe fehlt: {python_exe}")

        # Installation isolieren: keine geerbten Modul-/Basis-Pfade.
        env = {k: v for k, v in os.environ.items()
               if k.upper() not in ("PYTHONPATH", "PYTHONHOME")}
        env["PYTHONUNBUFFERED"] = "1"
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

        self._proc = subprocess.Popen(
            [str(python_exe), "-B", "-X", "utf8", "-m", "foley_engine",
             "--verbose", "controller", "--stdio"],
            cwd=str(engine),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr_handle,
            shell=False,
            bufsize=0,
            creationflags=creationflags,
        )

        # Gesamtdeadline: Timer beendet ausschliesslich diesen Handle.
        remaining = max(1.0, self._remaining())
        self._deadline_timer: Optional[threading.Timer] = threading.Timer(
            remaining, self._kill_on_deadline)
        self._deadline_timer.daemon = True
        self._deadline_timer.start()

    # -- Lebenszyklus ---------------------------------------------------

    @property
    def pid(self) -> int:
        assert self._proc is not None
        return int(self._proc.pid)

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _kill_on_deadline(self) -> None:
        proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.kill()
        except OSError:
            pass

    def _remaining(self) -> float:
        return self.deadline - time.monotonic()

    def _stderr_tail(self) -> str:
        try:
            data = self._stderr_path.read_bytes()
        except OSError:
            return ""
        return data[-4096:].decode("utf-8", "replace")

    def close(self) -> None:
        """Beendet nur den selbst gestarteten Controller."""
        timer = getattr(self, "_deadline_timer", None)
        if timer is not None:
            timer.cancel()
        proc = self._proc
        if proc is not None:
            if proc.poll() is None:
                try:
                    self.ok("shutdown", {})
                except Exception:  # noqa: BLE001 - erzwungenes Beenden folgt
                    pass
            try:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
            for stream in (proc.stdout, proc.stderr):
                try:
                    if stream and not stream.closed:
                        stream.close()
                except OSError:
                    pass
            self._proc = None
        try:
            if not self._stderr_handle.closed:
                self._stderr_handle.close()
        except OSError:
            pass

    # -- Transport ------------------------------------------------------

    def _readline_with_deadline(self) -> bytes:
        """Liest eine Zeile, ohne den Gesamtdeadline zu ueberschreiten."""
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        stream = proc.stdout
        buf = bytearray()
        # Windows-Pipes kennen kein select; wir pollten ueber Kurzintervalle
        # mit nichtblockierender Leseoperation der Pipe-Implementierung.
        while True:
            if self._remaining() <= 0:
                raise DriverError("DEADLINE_EXCEEDED",
                                  "Gesamtdeadline beim Warten auf Antwort")
            try:
                chunk = os.read(stream.fileno(), 65536)
            except OSError:
                chunk = b""
            if chunk:
                buf.extend(chunk)
                idx = buf.find(b"\n")
                if idx >= 0:
                    return bytes(buf[:idx])
                if len(buf) > (1 << 26):
                    raise DriverError("RESPONSE_TOO_LARGE", "Antwortzeile zu gross")
                continue
            # Keine Daten: Prozess beendet?
            if proc.poll() is not None:
                if buf:
                    return bytes(buf)
                return b""
            time.sleep(0.02)

    def request(self, method: str, params: dict) -> dict:
        proc = self._proc
        if proc is None or proc.poll() is not None:
            raise DriverError("CONTROLLER_DEAD",
                              f"Controller beendet; stderr={self._stderr_tail()}")
        rid = "lv-" + uuid.uuid4().hex
        payload = json.dumps(
            {"v": 1, "type": "request", "id": rid, "method": method,
             "params": params},
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
        assert proc.stdin is not None
        try:
            proc.stdin.write(payload + b"\n")
            proc.stdin.flush()
        except OSError as exc:
            raise DriverError("PIPE_WRITE", f"{method}: {exc}") from exc
        line = self._readline_with_deadline()
        if not line:
            raise DriverError(
                "NO_RESPONSE",
                f"{method}: keine Antwort; stderr={self._stderr_tail()}",
            )
        try:
            msg = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise DriverError("BAD_RESPONSE", f"{method}: kein JSON") from exc
        if (msg.get("id") != rid or msg.get("type") != "response"
                or msg.get("v") != 1):
            raise DriverError("BAD_ENVELOPE", f"{method}: Envelope unerwartet")
        return msg

    def ok(self, method: str, params: dict) -> dict:
        msg = self.request(method, params)
        if "error" in msg:
            err = msg["error"]
            raise DriverError(
                str(err.get("code", "RPC_ERROR")),
                f"{method}: {err.get('message')} details={err.get('details')}",
            )
        return msg["result"]


# ---------------------------------------------------------------------------
# Fortschritt + Metriken
# ---------------------------------------------------------------------------

class Progress:
    """Gibt nur bei Statuswechsel/Zaenderung eine kurze Zeile aus (flush)."""

    def __init__(self, phase_log: list[dict[str, Any]]) -> None:
        self._phase_log = phase_log
        self._last_emit = 0.0
        self._last_key = ""
        self._t0 = time.monotonic()

    def phase(self, name: str, **data: Any) -> None:
        entry = {"phase": name, "elapsed_s": round(time.monotonic() - self._t0, 3)}
        entry.update(data)
        self._phase_log.append(entry)
        print(f"[{entry['elapsed_s']:8.3f}s] phase={name} "
              + " ".join(f"{k}={v}" for k, v in data.items()), flush=True)

    def status(self, key: str, text: str) -> None:
        now = time.monotonic()
        if key != self._last_key or (now - self._last_emit) >= PROGRESS_INTERVAL_S:
            self._last_key = key
            self._last_emit = now
            print(f"[{now - self._t0:8.3f}s] {text}", flush=True)


def _write_metrics(path: Path, metrics: dict[str, Any]) -> None:
    tmp = path.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(metrics, indent=2, sort_keys=True,
                                  ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Eingaben
# ---------------------------------------------------------------------------

def _pick_inputs(inputs_dir: Path, count: int) -> list[Path]:
    if not inputs_dir.is_absolute():
        raise DriverError("BAD_INPUTS", "inputs muss absolut sein")
    if not inputs_dir.is_dir():
        raise DriverError("INPUTS_MISSING", f"inputs fehlt: {inputs_dir}")
    mkvs = sorted(p for p in inputs_dir.iterdir()
                  if p.is_file() and p.suffix.lower() == ".mkv")
    if len(mkvs) < count:
        raise DriverError("INPUTS_TOO_FEW",
                          f"{len(mkvs)} mkv gefunden, {count} benoetigt")
    return mkvs[:count]


# ---------------------------------------------------------------------------
# Kernablauf
# ---------------------------------------------------------------------------

def run(args: argparse.Namespace) -> int:
    installed = Path(args.installed)
    if not installed.is_absolute():
        raise DriverError("BAD_INSTALLED", "installed muss absolut sein")
    root = Path(args.root) if args.root else REPO
    run_id = "load-" + uuid.uuid4().hex[:12]
    run_dir = root / ".local" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    project_root = run_dir / "project"
    metrics_path = run_dir / "metrics.json"
    phase_log: list[dict[str, Any]] = []
    progress = Progress(phase_log)

    metrics: dict[str, Any] = {
        "run_id": run_id,
        "installed": str(installed),
        "inputs": str(Path(args.inputs)),
        "count": int(args.count),
        "import_only": bool(args.import_only),
        "skip_reimport": bool(args.skip_reimport),
        "phases": phase_log,
        "timings_s": {},
        "counts": {},
        "errors": [],
        "ok": False,
        "metrics": {},
    }
    _write_metrics(metrics_path, metrics)

    deadline = time.monotonic() + TOTAL_DEADLINE_S
    mon: Optional[Monitor] = None
    ctl: Optional[ControllerProcess] = None

    def _t(name: str, fn):
        start = time.monotonic()
        result = fn()
        metrics["timings_s"][name] = round(time.monotonic() - start, 3)
        return result

    try:
        sources = _pick_inputs(Path(args.inputs), int(args.count))
        progress.phase("inputs", count=len(sources))

        ctl = ControllerProcess(installed, run_dir, deadline)
        mon = Monitor(ctl.pid, run_dir)
        mon.start()

        hello = _t("hello", lambda: ctl.ok("hello", {"protocol_version": 1}))
        if hello.get("protocol_version") != 1:
            raise DriverError("PROTOCOL_MISMATCH", "hello-Protokoll unerwartet")
        _write_metrics(metrics_path, metrics)

        created = _t("project.create", lambda: ctl.ok(
            "project.create", {"root": str(project_root), "name": "LoadTest"}))
        project_id = created["project_id"]
        if not isinstance(project_id, str) or not project_id:
            raise DriverError("PROJECT_ID", "project.create ohne project_id")
        metrics["counts"]["project_id"] = project_id
        progress.phase("project.create", project_id=project_id)

        paths = [str(p) for p in sources]

        def _preview_block() -> int:
            total_items = 0
            for i in range(0, len(paths), IMPORT_CHUNK):
                chunk = paths[i:i + IMPORT_CHUNK]
                prev = ctl.ok("import.preview", {"paths": chunk,
                                                 "recurse": False})
                if prev.get("errors"):
                    raise DriverError("PREVIEW_ERRORS",
                                      f"{len(prev['errors'])} Fehler")
                total_items += len(prev.get("items", []))
            return total_items

        preview_items = _t("import.preview", _preview_block)
        if preview_items != len(paths):
            raise DriverError("PREVIEW_COUNT",
                              f"{preview_items} != {len(paths)}")
        progress.phase("import.preview", items=preview_items)

        metrics["import_chunk_s"] = []
        import_start = time.monotonic()
        imported_items: list[dict[str, Any]] = []
        chunk_errors: list[dict[str, Any]] = []
        for i in range(0, len(paths), IMPORT_CHUNK):
            chunk = paths[i:i + IMPORT_CHUNK]
            token = "imp-" + uuid.uuid4().hex
            chunk_start = time.monotonic()
            res = ctl.ok("import.commit", {
                "paths": chunk, "copy_mode": "copy", "recurse": False,
                "mutation_token": token,
            })
            chunk_seconds = round(time.monotonic() - chunk_start, 3)
            metrics["import_chunk_s"].append(chunk_seconds)
            chunk_errors.extend(res.get("errors") or [])
            imported_items.extend(res.get("items") or [])
            progress.status(
                f"import:{i + len(chunk)}",
                f"importiert {len(imported_items)}/{len(paths)} "
                f"chunk={chunk_seconds:.3f}s "
                f"seit {time.monotonic() - import_start:.1f}s",
            )
        metrics["timings_s"]["import.commit"] = round(
            time.monotonic() - import_start, 3)
        if chunk_errors:
            metrics["errors"].extend(chunk_errors[:20])
            raise DriverError("IMPORT_ERRORS",
                              f"{len(chunk_errors)} Importfehler")
        _write_metrics(metrics_path, metrics)
        metrics["counts"]["imported"] = len(imported_items)
        progress.phase("import.commit", imported=len(imported_items),
                       seconds=metrics["timings_s"]["import.commit"])

        # tracks.list: count+1 anfordern, um versehentliche Duplikate zu sehen.
        def _tracks_list() -> list[dict[str, Any]]:
            page = ctl.ok("tracks.list", {
                "limit": int(args.count) + 1,
                "offset": 0,
            })
            return list(page.get("items") or [])

        tracks_items = _t("tracks.list", _tracks_list)
        if len(tracks_items) != int(args.count):
            raise DriverError("TRACK_COUNT",
                              f"{len(tracks_items)} != {args.count}")
        metrics["counts"]["tracks"] = len(tracks_items)
        progress.phase("tracks.list", tracks=len(tracks_items))

        assignment_ids = [t["assignment_id"] for t in tracks_items]

        # Reimport-Dedup-Zeit (optional)
        if not args.skip_reimport:
            def _reimport_all() -> int:
                count_items = 0
                for i in range(0, len(paths), IMPORT_CHUNK):
                    chunk = paths[i:i + IMPORT_CHUNK]
                    res = ctl.ok("import.commit", {
                        "paths": chunk, "copy_mode": "copy", "recurse": False,
                        "mutation_token": "reimp-" + uuid.uuid4().hex,
                    })
                    if res.get("errors"):
                        raise DriverError("REIMPORT_ERRORS",
                                          f"{len(res['errors'])} Fehler")
                    count_items += len(res.get("items") or [])
                return count_items

            reitems = _t("reimport.dedup", _reimport_all)
            metrics["counts"]["reimported"] = reitems
            # Dedup-Reimport darf 0 neue Tracks melden (pending/reused) oder
            # alle vorhandenen Eintraege zurueckliefern; entscheidend ist, dass
            # tracks.list danach exakt count ohne Duplikate bleibt.
            after_tracks = ctl.ok("tracks.list", {
                "limit": int(args.count) + 1, "offset": 0,
            }).get("items") or []
            if len(after_tracks) != int(args.count):
                raise DriverError("REIMPORT_TRACK_COUNT",
                                  f"{len(after_tracks)} != {args.count}")
            progress.phase("reimport.dedup", items=reitems,
                           seconds=metrics["timings_s"]["reimport.dedup"])
            _write_metrics(metrics_path, metrics)

        if not args.import_only:
            def _batch_all() -> dict[str, Any]:
                created_batch = ctl.ok("batch.create", {
                    "assignment_ids": assignment_ids, "profile": "event",
                    "mutation_token": "bc-" + uuid.uuid4().hex,
                })
                batch_id = created_batch["batch_id"]
                ctl.ok("batch.start", {
                    "batch_id": batch_id,
                    "mutation_token": "bs-" + uuid.uuid4().hex,
                })
                poll_deadline = min(deadline,
                                    time.monotonic() + BATCH_POLL_TIMEOUT_S)
                last: dict[str, Any] = {}
                while True:
                    last = ctl.ok("batch.status", {"batch_id": batch_id})
                    state = str(last.get("state", ""))
                    progress.status(
                        f"batch:{state}:{last.get('succeeded')}/{last.get('total')}",
                        f"batch state={state} succeeded={last.get('succeeded')}/"
                        f"{last.get('total')} failed={last.get('failed')}",
                    )
                    if state in TERMINAL_BATCH_STATES:
                        return last
                    if time.monotonic() > poll_deadline:
                        raise DriverError("BATCH_TIMEOUT",
                                          f"Batch-Endzustand nicht erreicht: {state}")
                    time.sleep(BATCH_POLL_INTERVAL_S)

            final = _t("batch", _batch_all)
            state = str(final.get("state", ""))
            metrics["counts"]["batch_state"] = state
            metrics["counts"]["batch_total"] = final.get("total")
            metrics["counts"]["batch_succeeded"] = final.get("succeeded")
            metrics["counts"]["batch_failed"] = final.get("failed")
            if state not in ("completed", "completed_with_issues"):
                raise DriverError("BATCH_STATE", f"Batch endet {state}")
            if int(final.get("failed") or 0) != 0:
                raise DriverError("BATCH_FAILURES",
                                  f"{final.get('failed')} Fehlschlaege")
            if int(final.get("succeeded") or 0) != int(args.count):
                raise DriverError("BATCH_COUNT",
                                  f"{final.get('succeeded')} != {args.count}")
            expected_candidate_ids: list[str] = []
            for item in final.get("items") or []:
                if item.get("state") != "succeeded":
                    raise DriverError("BATCH_ITEM",
                                      f"Item nicht erfolgreich: {item.get('state')}")
                expected_candidate_ids.extend(
                    cid for cid in (item.get("candidate_ids") or [])
                    if isinstance(cid, str))

            cand_items: list[dict[str, Any]] = []
            def _candidates() -> list[dict[str, Any]]:
                out: list[dict[str, Any]] = []
                off = 0
                while True:
                    page = ctl.ok("candidates.list", {"limit": 100, "offset": off})
                    page_items = page.get("items") or []
                    out.extend(page_items)
                    if len(page_items) < 100:
                        break
                    off += len(page_items)
                return out

            cand_items = _t("candidates.list", _candidates)
            listed_ids = {c["candidate_id"] for c in cand_items}
            missing = [cid for cid in expected_candidate_ids if cid not in listed_ids]
            if missing:
                raise DriverError("CANDIDATE_MISSING",
                                  f"{len(missing)} Batch-Kandidaten fehlen in Liste")
            metrics["counts"]["candidates"] = len(cand_items)
            metrics["counts"]["batch_candidates"] = len(expected_candidate_ids)
            progress.phase("batch", state=state, total=final.get("total"),
                           succeeded=final.get("succeeded"),
                           candidates=len(cand_items),
                           seconds=metrics["timings_s"]["batch"])
            _write_metrics(metrics_path, metrics)

        # Schliessen + erneutes Oeffnen (Persistenz)
        _t("project.close", lambda: ctl.ok("project.close", {}))
        if ctl.ok("get_state", {}).get("project") is not None:
            raise DriverError("CLOSE_STATE", "Projekt nach Close noch offen")
        reopened = _t("project.open", lambda: ctl.ok(
            "project.open", {"root": str(project_root)}))
        if reopened.get("project_id") != project_id:
            raise DriverError("REOPEN_ID", "project_id nach Reopen abweichend")
        again_tracks = ctl.ok("tracks.list", {
            "limit": int(args.count) + 1, "offset": 0})
        again_items = again_tracks.get("items") or []
        if len(again_items) != int(args.count):
            raise DriverError("REOPEN_TRACK_COUNT",
                              f"{len(again_items)} != {args.count}")
        metrics["counts"]["reopen_tracks"] = len(again_items)
        if not args.import_only:
            def _again_candidates() -> int:
                total = 0
                off = 0
                while True:
                    page = ctl.ok("candidates.list", {"limit": 100, "offset": off})
                    page_items = page.get("items") or []
                    total += len(page_items)
                    if len(page_items) < 100:
                        break
                    off += len(page_items)
                return total

            again_count = _again_candidates()
            if again_count != metrics["counts"].get("candidates"):
                raise DriverError("REOPEN_CANDIDATE_COUNT",
                                  f"{again_count} != {metrics['counts'].get('candidates')}")
            metrics["counts"]["reopen_candidates"] = again_count
        progress.phase("reopen", tracks=len(again_items),
                       candidates=metrics["counts"].get("reopen_candidates"),
                       seconds=round(metrics["timings_s"]["project.open"], 3))

        _t("project.close_final", lambda: ctl.ok("project.close", {}))
        metrics["ok"] = True
        return 0

    except DriverError as exc:
        metrics["errors"].append({"code": exc.code, "message": exc.message})
        progress.phase("error", code=exc.code)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI-Exitcode
        metrics["errors"].append({"code": type(exc).__name__,
                                  "message": str(exc)[:500]})
        progress.phase("error", code=type(exc).__name__)
        return 1
    finally:
        # Nur den selbst gestarteten Controller beenden.
        if ctl is not None:
            try:
                ctl.close()
            except Exception:  # noqa: BLE001 - Cleanup darf nicht werfen
                pass
        if mon is not None:
            try:
                report = mon.stop()
                if isinstance(report, dict):
                    metrics["metrics"] = report
            except Exception as exc:  # noqa: BLE001 - Metriken optional
                metrics["errors"].append({"code": "METRICS_FAILED",
                                          "message": type(exc).__name__})
        if not metrics["ok"] and not metrics["errors"]:
            metrics["errors"].append({"code": "ABORTED", "message": ""})
        _write_metrics(metrics_path, metrics)
        print(f"metrics: {metrics_path}", flush=True)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="load_video.py",
        description="Windows-Ladebenchmark fuer Foley Sound Studio (stdlib).")
    p.add_argument("--count", type=int, required=True, choices=VALID_COUNTS,
                   help="Anzahl Quellen (5, 100 oder 500)")
    p.add_argument("--installed", required=True,
                   help="Installationsordner (enthält engine/ und .local/tools.json)")
    p.add_argument("--inputs", required=True,
                   help="Absoluter Ordner mit eindeutigen nichtmusikalischen *.mkv")
    p.add_argument("--root", default=None,
                   help="Produktrepo fuer .local/load-* (Default: Repo dieses Skripts)")
    p.add_argument("--import-only", action="store_true",
                   help="Batch/Analyse ueberspringen")
    p.add_argument("--skip-reimport", action="store_true",
                   help="Dedup-Reimport ueberspringen")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    args = _parser().parse_args(argv)
    return int(run(args))


if __name__ == "__main__":
    sys.exit(main())
