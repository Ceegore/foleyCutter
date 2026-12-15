"""Crash-Recovery-Tests (T26 dirty draft, T52 Transaktions-Crash).

Die Tests starten ausschliesslich isolierte Kindprozesse gegen frische
Temporärverzeichnisse:

* T26/T52a: der echte Controller als Subprozess ``python -m foley_engine
  controller --stdio`` spricht JSON Lines ueber stdin/stdout. Ein
  ungespeicherter Editor-Draft wird per ``editor.save_draft`` persistiert,
  danach wird der Kindprozess hart beendet (``Process.kill``), neu gestartet
  und der Draft ueber RPC wieder gelesen. Zusaetzlich wird geprueft, dass eine
  zuvor committete Revision unveraendert bleibt und ``editor.reset`` den
  Draft wieder entfernt.
* T52: ein separater Python-Kindprozess oeffnet ein echtes ``Project`` ueber
  die oeffentlichen Store-APIs, oeffnet eine Transaktion mit ``BEGIN
  IMMEDIATE``, schreibt Fremdschluessel-verletzende Daten (und gueltige
  Daten), wartet auf ein Signal und wird dann hart beendet. Der Elternprozess
  prueft anschliessend per Wiedereroeffnen, dass weder Transaktion noch
  Teilzeilen uebernommen wurden, die Datenbank konsistent ist und der
  Ein-Schreiber-Lock freigegeben wurde.

Keine Mocks, kein Patchen von Produktcode, keine globalen Prozess-Kills: es
wird ausschliesslich der jeweils gestartete Kindprozess beendet. Fehler
werden mit dem vollstaendigen RPC-Antworterahmen gemeldet.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
import wave
from pathlib import Path

import numpy as np
import pytest

# Test-Helfer aus dem Produkt-RPC-Test wiederverwenden (gleiche Aussenflaeche).
from test_rpc_product import (  # noqa: F401
    ENGINE,
    LINE_LIMIT,
    RATE,
    REPO,
    ControllerProcess,
    _load_tools,
    _make_mkv,
)

if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from foley_engine.store import DB_NAME, Project, StoreError, _scalar  # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures und Medien
# ---------------------------------------------------------------------------

def _prepare_media() -> Path:
    """Synthetisches Impuls-MKV in einem frischen Projekt-Temp-Ordner.

    Es wird absichtlich kein gemeinsamer Fixture-Ordner benutzt, damit ein
    hart beendeter Kindprozess keine Reste in spaeteren Tests hinterlaesst.
    """
    tools = _load_tools()
    base = Path(tempfile.mkdtemp(prefix="foley-crash-media-"))
    mkv = base / "impulse-crash.mkv"
    _make_mkv(tools["ffmpeg"], mkv)
    if not mkv.is_file() or mkv.stat().st_size == 0:
        raise RuntimeError("Impuls-MKV wurde nicht erzeugt")
    return mkv


def _noise_wav(dest: Path, *, rate: int = RATE, seconds: float = 1.0) -> None:
    """Nicht-musikalisches Rausch-Signal mit einem kurzen Transienten."""
    n = int(rate * seconds)
    rng = np.random.default_rng(0xC0FFEE)
    x = (rng.standard_normal(n) * 0.25).astype(np.float32)
    start = int(rate * 0.3)
    length = min(int(rate * 0.08), n - start)
    rng2 = np.random.default_rng(0xBEEF)
    env = np.exp(-np.linspace(0.0, 8.0, length)).astype(np.float32)
    x[start:start + length] += (0.8 * rng2.standard_normal(length) * env).astype(np.float32)
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.clip(x * 32767.0, -32768, 32767).astype("<i2").tobytes())


@pytest.fixture(scope="module")
def crash_media() -> Path:
    try:
        return _prepare_media()
    except RuntimeError as exc:
        pytest.fail(str(exc), pytrace=False)
    except Exception as exc:  # noqa: BLE001 - Tools fehlen -> Skip
        pytest.skip(f"Medien-Fixture nicht verfuegbar: {exc}")


class CrashControllerProcess(ControllerProcess):
    """Controller-Subprozess mit hartem Kill und Neustart in gleichem cwd."""

    def kill(self) -> None:
        proc = self._proc
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensiv
            try:
                proc.kill()
            finally:
                proc.wait(timeout=10)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            with contextlib.suppress(Exception):
                if stream and not stream.closed:
                    stream.close()

    def is_alive(self) -> bool:
        return self._proc.poll() is None


def _fresh_controller() -> CrashControllerProcess:
    return CrashControllerProcess()


def _rpc_snapshot(msg: dict) -> str:
    """Vollstaendiger Antwortrahmen fuer diagnostizierbare Assertion-Fehler."""
    return json.dumps(msg, ensure_ascii=False, sort_keys=True)[:2048]


def _current_state_version(ctl: ControllerProcess, candidate_id: str) -> int:
    """Aktuelle Kandidaten-State-Version laut Produkt-API (Quelle fuer CAS)."""
    detail = ctl.ok("candidates.detail", {"candidate_id": candidate_id})
    version = detail.get("state_version")
    assert isinstance(version, int) and not isinstance(version, bool), (
        _rpc_snapshot(detail)
    )
    return version


# ---------------------------------------------------------------------------
# T26: ungespeicherter Draft ueberlebt hartes Beenden des Controllers
# ---------------------------------------------------------------------------

def _import_track(ctl: ControllerProcess, media: Path) -> dict:
    imp = ctl.ok("import.commit", {
        "paths": [str(media)], "copy_mode": "copy", "recurse": False,
        "mutation_token": "imp-" + uuid.uuid4().hex,
    })
    assert not imp["errors"], _rpc_snapshot(imp)
    assert len(imp["items"]) == 1, _rpc_snapshot(imp)
    return imp["items"][0]


def test_t26_draft_survives_forced_controller_kill(crash_media: Path) -> None:
    tmp = Path(tempfile.mkdtemp(prefix="foley-t26-"))
    project_root = tmp / "project"
    media = crash_media

    # --- Lauf 1: Projekt anlegen, Quelle importieren, Rev 1 committen, Draft
    #     speichern und hart beenden. -------------------------------------
    ctl = _fresh_controller()
    try:
        ctl.ok("hello", {"protocol_version": 1})
        created = ctl.ok("project.create", {"root": str(project_root), "name": "T26"})
        project_id = created["project_id"]
        track = _import_track(ctl, media)

        start, end = int(RATE * 0.05), int(RATE * 0.35)
        rev1 = ctl.ok("editor.commit", {
            "assignment_id": track["assignment_id"], "track_id": track["track_id"],
            "start_frame": start, "end_frame_exclusive": end,
            "base_name": "Impuls", "mode": "new", "prefix": None,
            "mutation_token": "rev1-" + uuid.uuid4().hex,
        })
        assert rev1["candidate_id"] and rev1["revision_id"] and rev1["artifact_id"]
        rev1_state_version = rev1["state_version"]

        draft_start = int(RATE * 0.10)
        draft_end = int(RATE * 0.30)
        draft = ctl.ok("editor.save_draft", {
            "assignment_id": track["assignment_id"], "track_id": track["track_id"],
            "start_frame": draft_start, "end_frame_exclusive": draft_end,
            "expected_state_version": 0,
            "mutation_token": "dr-" + uuid.uuid4().hex,
        })
        assert draft["start_frame"] == draft_start
        assert draft["end_frame_exclusive"] == draft_end
        assert draft["state_version"] == 1
        draft_id = draft["draft_id"]
        assert isinstance(draft_id, str) and draft_id

        # Erwartung vor dem Kill bestaetigen.
        got = ctl.ok("editor.get_draft", {"assignment_id": track["assignment_id"]})
        assert got["draft"] is not None and got["draft"]["draft_id"] == draft_id

        # Harter Kill: kein shutdown, kein close, kein Flush ueber RPC.
        assert ctl.is_alive()
        ctl.kill()
    finally:
        ctl.kill()

    # --- Lauf 2: Projekt oeffnen, Draft wieder lesen, Revision pruefen,
    #     Reset testen, danach erneut hart beenden. -----------------------
    ctl = _fresh_controller()
    try:
        ctl.ok("hello", {"protocol_version": 1})
        reopened = ctl.ok("project.open", {"root": str(project_root)})
        assert reopened["project_id"] == project_id, _rpc_snapshot(reopened)

        got2 = ctl.ok("editor.get_draft", {"assignment_id": track["assignment_id"]})
        draft2 = got2["draft"]
        assert draft2 is not None, _rpc_snapshot(got2)
        assert draft2["draft_id"] == draft_id, _rpc_snapshot(got2)
        assert draft2["start_frame"] == draft_start
        assert draft2["end_frame_exclusive"] == draft_end
        assert draft2["state_version"] == 1

        # Frueher committete Revision bleibt immutabel und aktiv.
        detail = ctl.ok("candidates.detail", {"candidate_id": rev1["candidate_id"]})
        assert detail["candidate_id"] == rev1["candidate_id"]
        assert detail["revision_id"] == rev1["revision_id"]
        assert detail["artifact_id"] == rev1["artifact_id"]
        assert detail["start_frame"] == start
        assert detail["end_frame_exclusive"] == end
        assert detail["state_version"] == rev1_state_version, _rpc_snapshot(detail)

        # Reset entfernt den Draft (CAS auf state_version).
        reset = ctl.ok("editor.reset", {
            "assignment_id": track["assignment_id"],
            "expected_state_version": 1,
            "mutation_token": "rst-" + uuid.uuid4().hex,
        })
        assert reset["deleted"] is True, _rpc_snapshot(reset)
        assert reset["draft_id"] == draft_id
        after_reset = ctl.ok("editor.get_draft", {"assignment_id": track["assignment_id"]})
        assert after_reset["draft"] is None, _rpc_snapshot(after_reset)

        # Neuer Draft nach Reset: editor.reset loescht nur die Draft-Sitzung,
        # die Kandidaten-State-Version bleibt unveraendert (== rev1_state_version).
        # Die neue Draft-Sitzung startet deshalb wieder bei expected_state_version=0.
        version_after_reset = _current_state_version(ctl, rev1["candidate_id"])
        assert version_after_reset == rev1_state_version, _rpc_snapshot(detail)
        draft3 = ctl.ok("editor.save_draft", {
            "assignment_id": track["assignment_id"], "track_id": track["track_id"],
            "start_frame": start, "end_frame_exclusive": int(RATE * 0.25),
            "expected_state_version": 0,
            "mutation_token": "dr3-" + uuid.uuid4().hex,
        })
        assert draft3["draft_id"] != draft_id
        assert draft3["state_version"] == 1

        # Zweiter harter Kill, diesmal mit gueltigem neuen Draft.
        draft3_id = draft3["draft_id"]
        ctl.kill()
    finally:
        ctl.kill()

    # --- Lauf 3: neuer Draft ist persistiert, alter ist nicht wieder da. --
    ctl = _fresh_controller()
    try:
        ctl.ok("hello", {"protocol_version": 1})
        reopened3 = ctl.ok("project.open", {"root": str(project_root)})
        assert reopened3["project_id"] == project_id
        got3 = ctl.ok("editor.get_draft", {"assignment_id": track["assignment_id"]})
        assert got3["draft"] is not None, _rpc_snapshot(got3)
        assert got3["draft"]["draft_id"] == draft3_id
        assert got3["draft"]["start_frame"] == start
        assert got3["draft"]["end_frame_exclusive"] == int(RATE * 0.25)
        assert got3["draft"]["state_version"] == 1

        # Revision weiterhin unerreicht veraendert.
        detail3 = ctl.ok("candidates.detail", {"candidate_id": rev1["candidate_id"]})
        assert detail3["revision_id"] == rev1["revision_id"]
        assert detail3["artifact_id"] == rev1["artifact_id"]
        assert detail3["state_version"] == rev1_state_version
    finally:
        ctl.close()


# ---------------------------------------------------------------------------
# T52: Transaktions-Crash im separaten Kindprozess mit echtem Project
# ---------------------------------------------------------------------------

_T52_CHILD = r"""
import json, os, sys, time
sys.path.insert(0, {engine!r})
from pathlib import Path
from foley_engine.store import Project

root = Path({root!r})
marker = Path({marker!r})
hold = float({hold!r})

p = Project.open(root)
conn = p.db
# Eine echte Transaktion mit Schreibsperre oeffnen und Daten schreiben,
# die spaeter hart verworfen werden muessen.
conn.execute("BEGIN IMMEDIATE")
conn.execute(
    "INSERT INTO settings(scope,key,value_json,updated_at) "
    "VALUES('t52','uncommitted','\\\"leak\\\"','2024-01-01T00:00:00Z')"
)
# Fremdschluessel-Verletzung: muss beim COMMIT scheitern, hier nur
# vorbereitet, damit der Rollback-Pfad bei Crash nicht erreicht wird.
try:
    conn.execute(
        "INSERT INTO source(id,project_id,sha256,original_basename,mode,"
        "size_bytes,import_order,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        ("fk-bad", "missing-project", "a" * 64, "x.mov", "copy", 0, 0,
         "imported", "2024-01-01T00:00:00Z")
    )
    fk_raised = False
except Exception as exc:
    fk_raised = True
payload = json.dumps({{
    "in_transaction": bool(conn.in_transaction),
    "fk_raised": fk_raised,
}}, ensure_ascii=False, sort_keys=True)
tmp_marker = marker.with_name(marker.name + ".tmp")
tmp_marker.write_text(payload, encoding="utf-8")
os.replace(tmp_marker, marker)
# Offene Transaktion halten, bis der Elternprozess hart beendet.
deadline = time.monotonic() + hold
while time.monotonic() < deadline:
    time.sleep(0.05)
"""


def _wait_for_file(path: Path, proc: subprocess.Popen, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err = b""
            with contextlib.suppress(Exception):
                if proc.stderr is not None:
                    err = proc.stderr.read() or b""
            raise AssertionError(
                f"T52-Kindprozess endete frueh rc={proc.returncode}: "
                f"{err.decode('utf-8', 'replace')[:2048]}"
            )
        if path.is_file():
            return
        time.sleep(0.02)
    raise AssertionError("T52-Kindprozess schrieb keinen Marker")


def test_t52_transaction_crash_rolls_back_and_reopens_clean() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="foley-t52-"))
    root = tmp / "project"
    root.mkdir()

    # Projekt ueber den oeffentlichen Store anlegen und wieder schliessen.
    proj = Project.create(root, name="T52")
    project_id = proj.id
    # Bestandsdaten, die ein Crash nicht veraendern darf.
    proj.mutate("t52.baseline", "base-" + uuid.uuid4().hex, {"k": 1},
                lambda: {"ok": True})
    with proj.transaction() as conn:
        conn.execute(
            "INSERT INTO settings(scope,key,value_json,updated_at) "
            "VALUES('t52','committed',?,'2024-01-01T00:00:00Z')",
            (json.dumps("keep"),),
        )
    baseline_settings = _scalar(proj.db, "SELECT COUNT(*) FROM settings WHERE scope='t52'")
    baseline_receipts = _scalar(
        proj.db, "SELECT COUNT(*) FROM mutation_receipt"
    )
    proj.close()

    marker = tmp / "tx.marker"
    child_code = _T52_CHILD.format(
        engine=str(ENGINE), root=str(root), marker=str(marker), hold=30.0,
    )
    base_python = getattr(sys, "_base_executable", None) or sys.executable
    child_env = dict(os.environ)
    child_env["PYTHONPATH"] = os.pathsep.join(
        [p for p in sys.path if isinstance(p, str) and p]
    )
    proc = subprocess.Popen(
        [base_python, "-c", child_code],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=child_env,
    )
    try:
        _wait_for_file(marker, proc)
        # Der Marker wird zuerst atomar ersetzt (os.replace); zusaetzlich
        # gegen kurzzeitige Lesefehler absichern und die Markergroesse pruefen.
        info = None
        raw_marker = ""
        last_exc: Exception | None = None
        for _attempt in range(50):
            try:
                raw_marker = marker.read_text(encoding="utf-8")
                parsed = json.loads(raw_marker)
                if isinstance(parsed, dict) and "in_transaction" in parsed:
                    info = parsed
                    break
            except (OSError, ValueError) as exc:
                last_exc = exc
            time.sleep(0.02)
        assert info is not None, (
            f"Marker unlesbar: {raw_marker!r} (letzter Fehler: {last_exc!r})"
        )
        assert info["in_transaction"] is True, f"Transaktion nicht aktiv: {info}"
        # FK-Verletzung wird entweder sofort (sofern aktiviert) oder beim
        # COMMIT scheitern; hier zaehlt, dass die Transaktion offen ist.
        assert proc.poll() is None, "Kindprozess hat die Transaktion nicht offen gehalten"

        # Ein-Schreiber-Lock muss waehrend des Kindprozesses greifen.
        with pytest.raises(StoreError) as lock_ctx:
            Project.open(root)
        assert lock_ctx.value.code == "PROJECT_LOCKED", (
            f"unerwarteter Fehler beim zweiten Oeffnen: {lock_ctx.value.code}"
        )
    finally:
        # Nur genau diesen isolierten Kindprozess hart beenden.
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensiv
            proc.kill()
            proc.wait(timeout=10)
        for stream in (proc.stdout, proc.stderr):
            with contextlib.suppress(Exception):
                if stream is not None and not stream.closed:
                    stream.close()

    # --- Wiedereroeffnen: offene Transaktion wurde verworfen. -------------
    reopened = Project.open(root)
    try:
        assert reopened.id == project_id
        conn = reopened.db
        # Die uncommittete Zeile darf NICHT sichtbar sein.
        leaked = conn.execute(
            "SELECT COUNT(*) FROM settings WHERE scope='t52' AND key='uncommitted'"
        ).fetchone()[0]
        assert leaked == 0, "uncommittete Transaktion wurde nach Crash uebernommen"
        kept = conn.execute(
            "SELECT value_json FROM settings WHERE scope='t52' AND key='committed'"
        ).fetchone()
        assert kept is not None and json.loads(kept["value_json"]) == "keep"
        assert _scalar(conn, "SELECT COUNT(*) FROM settings WHERE scope='t52'") == \
            baseline_settings
        assert _scalar(conn, "SELECT COUNT(*) FROM mutation_receipt") == \
            baseline_receipts

        # PRAGMAs und Integritaet nach Crash unveraendert.
        assert _scalar(conn, "PRAGMA user_version") == 1
        assert _scalar(conn, "PRAGMA foreign_keys") == 1
        assert str(_scalar(conn, "PRAGMA journal_mode")).lower() == "wal"
        assert _scalar(conn, "PRAGMA synchronous") == 2
        assert _scalar(conn, "PRAGMA integrity_check") == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.in_transaction is False
    finally:
        reopened.close()

    # Zweites Wiedereroeffnen: Lock wurde sauber freigegeben, DB bleibt intakt.
    with contextlib.closing(sqlite3.connect(str(root / DB_NAME))) as raw:
        assert raw.execute(
            "SELECT COUNT(*) FROM settings WHERE scope='t52' AND key='uncommitted'"
        ).fetchone()[0] == 0

    again = Project.open(root)
    try:
        assert again.id == project_id
        assert _scalar(again.db, "PRAGMA integrity_check") == "ok"
        # Schreibfaehigkeit nach Recovery bestaetigen.
        out = again.mutate("t52.after", "after-" + uuid.uuid4().hex, {"k": 2},
                           lambda: {"ok": True, "after": 2})
        assert out == {"ok": True, "after": 2}
    finally:
        again.close()


# ---------------------------------------------------------------------------
# T52b: FK-Fehler in einer echten Transaktion fuehrt zu Rollback, nicht
#       zu implizitem Commit beim Wiedereroeffnen.
# ---------------------------------------------------------------------------

def test_t52_fk_failure_rolls_back_without_implicit_commit() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="foley-t52-fk-"))
    root = tmp / "project"
    root.mkdir()
    proj = Project.create(root, name="T52FK")
    project_id = proj.id
    try:
        before_settings = _scalar(proj.db, "SELECT COUNT(*) FROM settings")
        before_sources = _scalar(proj.db, "SELECT COUNT(*) FROM source")

        def bad_tx():
            with proj.transaction() as conn:
                conn.execute(
                    "INSERT INTO settings(scope,key,value_json,updated_at) "
                    "VALUES('t52fk','pending','1','2024-01-01T00:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO source(id,project_id,sha256,original_basename,mode,"
                    "size_bytes,import_order,status,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,?)",
                    ("s1", "missing-project", "a" * 64, "x.mov", "copy", 0, 0,
                     "imported", "2024-01-01T00:00:00Z"),
                )

        with pytest.raises(sqlite3.IntegrityError):
            bad_tx()

        assert _scalar(proj.db, "SELECT COUNT(*) FROM settings") == before_settings
        assert _scalar(proj.db, "SELECT COUNT(*) FROM source") == before_sources
        assert proj.db.in_transaction is False
    finally:
        proj.close()

    # Wiedereroeffnen: kein impliziter Commit der verworfenen Zeilen.
    reopened = Project.open(root)
    try:
        assert reopened.id == project_id
        assert _scalar(reopened.db, "PRAGMA integrity_check") == "ok"
        assert reopened.db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert _scalar(
            reopened.db,
            "SELECT COUNT(*) FROM settings WHERE scope='t52fk'",
        ) == 0
        assert _scalar(reopened.db, "SELECT COUNT(*) FROM source") == 0
    finally:
        reopened.close()


# ---------------------------------------------------------------------------
# Zusaetzliche Absicherung: bestehende Projekte bleiben bei Crash unberuehrt
# ---------------------------------------------------------------------------

def test_crash_isolation_does_not_touch_existing_project(tmp_path: Path) -> None:
    existing_root = tmp_path / "existing"
    existing_root.mkdir()
    existing = Project.create(existing_root, name="Bestand")
    try:
        existing.mutate("keep.token", "keep-" + uuid.uuid4().hex, {"v": 7},
                        lambda: {"ok": True, "v": 7})
        with existing.transaction() as conn:
            conn.execute(
                "INSERT INTO settings(scope,key,value_json,updated_at) "
                "VALUES('keep','k',?,'2024-01-01T00:00:00Z')",
                (json.dumps("v"),),
            )
        before_settings = _scalar(existing.db, "SELECT COUNT(*) FROM settings")
        before_receipts = _scalar(existing.db, "SELECT COUNT(*) FROM mutation_receipt")
    finally:
        existing.close()

    # Isoliertes Crash-Projekt daneben betreiben (echter Controller-Kill).
    crash_root = tmp_path / "crash"
    ctl = _fresh_controller()
    try:
        ctl.ok("project.create", {"root": str(crash_root), "name": "Crash"})
        ctl.kill()
    finally:
        ctl.kill()

    # Bestandsprojekt muss unveraendert und lesbar sein.
    reopened = Project.open(existing_root)
    try:
        assert _scalar(reopened.db, "PRAGMA integrity_check") == "ok"
        assert _scalar(reopened.db, "SELECT COUNT(*) FROM settings") == before_settings
        assert _scalar(reopened.db, "SELECT COUNT(*) FROM mutation_receipt") == before_receipts
    finally:
        reopened.close()


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
