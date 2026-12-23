"""Vertikale Integrationstests fuer die Batch-Runtime (foley_engine.batch).

Reale Pipeline: echte WAV-Quellen, echter Import via ``ingest``, echte
``batch.*``-Methoden ueber ``handle``, periodisches ``tick`` und ein real
gekillter Controller-Subprozess fuer die Resume-Pruefung.

Abgedeckt:

* Schema-Validierung aller ``batch.*``-Antworten gegen
  ``engine/contracts/batch.json`` (jsonschema Draft 2020-12).
* Idempotenz: gleicher ``mutation_token`` mit gleichem Payload liefert das
  identische Ergebnis; gleicher Token mit anderem Payload -> Receipt-Konflikt.
* Job-Leases: genau ein Worker darf einen Job zur Zeit ausfuehren.
* Resume nach echtem Prozess-Kill: Kindprozess startet Batch, tickt bis ein
  Job ``running`` ist, schreibt Marker und wartet; Elternprozess killt,
  oeffnet das Projekt neu und tickt zum Abschluss.
* Stille Quelle scheitert als einzelnes Item ohne den Rest zu stoppen;
  ``batch.retry`` setzt das Item erneut in die Queue.
* ``pause`` / ``cancel`` liefern die erwarteten Zustaende.

Keine Mocks, keine Skips, bounded Timeouts.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

P = Path(__file__).resolve()
REPO = P.parents[2]
ENGINE = REPO / "engine"
SRC = ENGINE / "foley_engine"
for _p in (str(ENGINE), str(SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import jsonschema  # noqa: E402

from foley_engine.store import Project, StoreError  # noqa: E402
from foley_engine import ingest  # noqa: E402
from foley_engine import batch  # noqa: E402
from foley_engine import scheduler  # noqa: E402


RATE = 48000
CONTRACT_PATH = ENGINE / "contracts" / "batch.json"
TICK_LIMIT = 2000
TICK_INTERVAL = 0.02


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _load_tools() -> dict[str, str]:
    path = REPO / ".local" / "tools.json"
    if not path.is_file():
        pytest.fail(f"tools.json fehlt: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("tools", data) if isinstance(data, dict) else {}
    tools: dict[str, str] = {}
    for name in ("ffmpeg", "ffprobe", "python", "node", "electron"):
        entry = raw.get(name) if isinstance(raw, dict) else None
        if isinstance(entry, dict):
            entry = entry.get("path")
        if isinstance(entry, str) and entry:
            tools[name] = entry
    for req in ("ffmpeg", "ffprobe"):
        if req not in tools or not Path(tools[req]).is_file():
            pytest.fail(f"Pflicht-Tool fehlt: {req}")
    return tools


def _transient_wav(rate: int = RATE, burst_s: float = 0.05) -> np.ndarray:
    """Kurzer Rausch-Transient ~0.3 s in eine 1.0 s leere 1k-WAV."""
    n = int(rate * 1.0)
    x = np.zeros(n, dtype=np.float32)
    start = int(rate * 0.30)
    length = int(rate * burst_s)
    rng = np.random.default_rng(0x5EED)
    noise = rng.standard_normal(length).astype(np.float32)
    env = np.exp(-np.linspace(0.0, 8.0, length, dtype=np.float64)).astype(np.float32)
    x[start:start + length] = (0.8 * noise * env)
    return x


def _write_wav(dst: Path, audio: np.ndarray, rate: int) -> None:
    if audio.ndim == 1:
        audio = audio[:, None]
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(int(audio.shape[1]))
        w.setsampwidth(2)
        w.setframerate(rate)
        q = np.clip(audio * 32767.0, -32768, 32767).astype("<i2")
        w.writeframes(q.tobytes())


def _job_snapshot(p: Project) -> list[dict]:
    rows = p.db.execute(
        "SELECT state, COUNT(*) AS n FROM job GROUP BY state ORDER BY state"
    ).fetchall()
    return [{"state": row["state"], "n": int(row["n"])} for row in rows]


def _tick_until(p: Project, tools, done, limit: int = TICK_LIMIT) -> None:
    deadline = time.monotonic() + TICK_INTERVAL * limit
    iterations = 0
    while time.monotonic() < deadline:
        batch.tick(p, tools)
        iterations += 1
        if done():
            return
        time.sleep(TICK_INTERVAL)
    raise AssertionError(
        "Batch hat sich nicht innerhalb der Tick-Grenze stabilisiert "
        f"({iterations} ticks, jobs={_job_snapshot(p)})"
    )


def _wait_for_terminal(p: Project, tools, batch_id: str,
                       limit: int = TICK_LIMIT) -> dict:
    terminal = {"completed", "completed_with_issues", "cancelled", "interrupted"}
    state_box: dict[str, dict] = {}

    def _done() -> bool:
        s = batch.handle(p, tools, "batch.status", {"batch_id": batch_id})
        state_box["s"] = s
        return s["state"] in terminal

    deadline = time.monotonic() + TICK_INTERVAL * limit
    iterations = 0
    while time.monotonic() < deadline:
        batch.tick(p, tools)
        iterations += 1
        if _done():
            return state_box["s"]
        time.sleep(TICK_INTERVAL)
    last = state_box.get("s")
    items = last["items"] if last else None
    raise AssertionError(
        "Batch erreichte keinen Endzustand "
        f"({iterations} ticks, status={last!r}, items={items!r}, "
        f"jobs={_job_snapshot(p)})"
    )


def _load_schemas() -> dict[str, jsonschema.protocols.Validator]:
    spec = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    out: dict[str, jsonschema.protocols.Validator] = {}
    for method, entry in spec.items():
        out[method] = jsonschema.Draft202012Validator(entry["result"])
    return out


@pytest.fixture(scope="module")
def tools() -> dict[str, str]:
    return _load_tools()


@pytest.fixture(scope="module")
def schemas() -> dict[str, jsonschema.protocols.Validator]:
    return _load_schemas()


@pytest.fixture(scope="module")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("batch-media")
    transient = base / "transient.wav"
    silence = base / "silence.wav"
    _write_wav(transient, _transient_wav(), RATE)
    _write_wav(silence, np.zeros(RATE, dtype=np.float32), RATE)
    return {"transient": transient, "silence": silence}


@pytest.fixture()
def project(tmp_path: Path) -> Project:
    root = tmp_path / f"proj-{uuid.uuid4().hex[:10]}"
    root.mkdir()
    p = Project.create(root, name="Batch")
    try:
        yield p
    finally:
        if not getattr(p, "_closed", False):
            try:
                batch.shutdown(p)
            finally:
                p.close()


def _import_all(p: Project, tools, media: dict[str, Path]) -> dict[str, str]:
    paths = [str(media["transient"]), str(media["silence"])]
    result = ingest.handle(p, tools, "import.commit", {
        "paths": paths,
        "copy_mode": "copy",
        "recurse": False,
        "mutation_token": "imp-" + uuid.uuid4().hex,
    })
    assert result["errors"] == []
    tracks = ingest.handle(p, tools, "tracks.list", {"limit": 100, "offset": 0})
    by_base = {t["basename"]: t["assignment_id"] for t in tracks["items"]}
    assert media["transient"].name in by_base
    assert media["silence"].name in by_base
    return by_base


def _assert_schema(schemas, method: str, payload: dict) -> None:
    schema = schemas[method]
    errs = sorted(schema.iter_errors(payload), key=lambda e: list(e.absolute_path))
    assert not errs, "; ".join(f"{list(e.absolute_path)}: {e.message}" for e in errs)


# ---------------------------------------------------------------------------
# Schema + Idempotenz
# ---------------------------------------------------------------------------

def test_create_validates_and_is_idempotent(project, tools, media, schemas) -> None:
    ids = _import_all(project, tools, media)
    token = "batch-" + uuid.uuid4().hex
    params = {"assignment_ids": [ids[media["transient"].name]],
              "profile": "event", "mutation_token": token}
    first = batch.handle(project, tools, "batch.create", params)
    _assert_schema(schemas, "batch.create", first)
    second = batch.handle(project, tools, "batch.create", params)
    assert first == second
    conflicting = dict(params, profile="impulse")
    with pytest.raises(StoreError) as ctx:
        batch.handle(project, tools, "batch.create", conflicting)
    assert ctx.value.code == "RECEIPT_CONFLICT"

    start_params = {"batch_id": first["batch_id"], "mutation_token": "st-" + uuid.uuid4().hex}
    start_a = batch.handle(project, tools, "batch.start", start_params)
    start_b = batch.handle(project, tools, "batch.start", start_params)
    assert start_a == start_b
    _assert_schema(schemas, "batch.start", start_a)
    _wait_for_terminal(project, tools, first["batch_id"])


# ---------------------------------------------------------------------------
# Job-Lease: genau ein Worker pro Job
# ---------------------------------------------------------------------------

def test_single_tick_holds_job_lease(project, tools, media) -> None:
    ids = _import_all(project, tools, media)
    created = batch.handle(project, tools, "batch.create", {
        "assignment_ids": list(ids.values()),
        "mutation_token": "c-" + uuid.uuid4().hex,
    })
    batch.handle(project, tools, "batch.start", {
        "batch_id": created["batch_id"],
        "mutation_token": "s-" + uuid.uuid4().hex,
    })
    # Ein einzelner Tick darf hoechstens zwei Jobs gleichzeitig laufen lassen
    # (MAX_ACTIVE_WORKERS = 2); pro Job genau ein Lease. Der Lease ist per
    # Unique-Index ``job_attempt_running`` auf ``job_attempt`` abgebildet
    # (es gibt keine separate ``job_lease``-Tabelle); wir pruefen daher
    # direkt ``job_attempt(state='running')``.
    batch.tick(project, tools)
    rows = project.db.execute(
        "SELECT id FROM job WHERE state='running'"
    ).fetchall()
    assert len(rows) <= 2, (
        f"mehr als zwei Jobs gleichzeitig 'running': {len(rows)}"
    )
    active = project.db.execute(
        "SELECT job_id, COUNT(*) AS n FROM job_attempt WHERE state='running' "
        "GROUP BY job_id"
    ).fetchall()
    for lease in active:
        assert int(lease["n"]) == 1, (
            f"mehr als ein Lease fuer Job {lease['job_id']}: {int(lease['n'])}"
        )
    assert len(active) <= len(rows)
    _wait_for_terminal(project, tools, created["batch_id"])


# ---------------------------------------------------------------------------
# Resume nach echtem Prozess-Kill
# ---------------------------------------------------------------------------

_CHILD = r"""
import json, sys, time
sys.path.insert(0, {src!r}); sys.path.insert(0, {eng!r})
from pathlib import Path
from foley_engine.store import Project
from foley_engine import batch
tools = json.loads({tools_json!r})
p = Project.open(Path({root!r}))
batch_id = {batch_id!r}
batch.handle(p, tools, "batch.start", {{"batch_id": batch_id,
    "mutation_token": "child-start"}})
marker = Path({marker!r})
deadline = time.monotonic() + 20.0
ready = False
while time.monotonic() < deadline:
    s = batch.handle(p, tools, "batch.status", {{"batch_id": batch_id}})
    if any(i["state"] == "running" for i in s["items"]):
        if not ready:
            marker.write_text("ready", encoding="utf-8")
            ready = True
        break
    batch.tick(p, tools)
    time.sleep(0.02)
if not ready:
    raise SystemExit("child: keine laufende Analyse")
# Projekt-Lock und Worker offen halten, bis der Elternprozess killt.
while True:
    time.sleep(0.05)
"""


def test_resume_after_controller_kill(project, tools, media, schemas, tmp_path) -> None:
    ids = _import_all(project, tools, media)
    created = batch.handle(project, tools, "batch.create", {
        "assignment_ids": list(ids.values()),
        "mutation_token": "c-" + uuid.uuid4().hex,
    })
    batch_id = created["batch_id"]
    # Kind bekommt das Projekt NICHT geoeffnet, solange wir es hier halten.
    # Lock freigeben, damit Kind uebernehmen kann; dannach neu oeffnen.
    root = project.root
    batch.shutdown(project)
    project.close()

    marker = tmp_path / "ready.marker"
    child_code = _CHILD.format(
        src=str(SRC), eng=str(ENGINE),
        tools_json=json.dumps(tools), root=str(root),
        batch_id=batch_id, marker=str(marker),
    )
    # Windows-Venv-Launcher (sys.executable) startet den echten Interpreter
    # als Kindprozess; ein Kill des Launchers laesst das Kind am Leben und
    # haelt den Projekt-Lock. Deshalb direkt den Basis-Interpreter starten
    # und die Pfade ueber PYTHONPATH an den Kindprozess transportieren.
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
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                err = proc.stderr.read().decode("utf-8", "replace")
                raise AssertionError(f"Kindprozess endete frueh: {err}")
            if marker.is_file():
                break
            time.sleep(0.05)
        assert marker.is_file(), "Kind schrieb keinen running-Marker"
    finally:
        proc.kill()
        try:
            proc.wait(timeout=10)
        finally:
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()

    # Neu oeffnen; nach dem Kill muss der Zustand interrupted sein, erst
    # Resume() startet die eigentliche Fortsetzung.
    reopened = Project.open(root)
    try:
        before = batch.handle(reopened, tools, "batch.status",
                              {"batch_id": batch_id})
        _assert_schema(schemas, "batch.status", before)
        assert before["state"] == "interrupted", (
            f"Batch nicht interrupted nach Kill: {before['state']!r}"
        )
        run_rows = reopened.db.execute(
            "SELECT COUNT(*) FROM job WHERE state='running'"
        ).fetchone()[0]
        assert run_rows == 0, "laufender Job vor Resume"

        resumed = batch.handle(reopened, tools, "batch.resume", {
            "batch_id": batch_id,
            "mutation_token": "resume-" + uuid.uuid4().hex,
        })
        _assert_schema(schemas, "batch.resume", resumed)
        assert resumed["state"] == "running"

        state = _wait_for_terminal(reopened, tools, batch_id)
        _assert_schema(schemas, "batch.status", state)
        assert state["state"] == "completed_with_issues", (
            f"unerwarteter Endzustand: {state['state']!r}"
        )
        assert state["total"] == 2
        assert state["succeeded"] == 1
        assert state["failed"] == 1
        by_id = {item["assignment_id"]: item for item in state["items"]}
        assert by_id[ids[media["silence"].name]]["state"] == "failed"
        assert by_id[ids[media["transient"].name]]["state"] == "succeeded"

        run_rows = reopened.db.execute(
            "SELECT COUNT(*) FROM job WHERE state='running'"
        ).fetchone()[0]
        assert run_rows == 0, "laufender Job nach Resume"
    finally:
        batch.shutdown(reopened)
        reopened.close()
    # Projekt-Handle der Fixture ist bereits geschlossen; .close() ist idempotent.
    project.close()


# ---------------------------------------------------------------------------
# Stille scheitert pro Item, Rest laeuft, Retry funktioniert
# ---------------------------------------------------------------------------

def test_silence_fails_item_without_stopping_rest(project, tools, media, schemas) -> None:
    ids = _import_all(project, tools, media)
    transient_id = ids[media["transient"].name]
    silence_id = ids[media["silence"].name]
    created = batch.handle(project, tools, "batch.create", {
        "assignment_ids": [transient_id, silence_id],
        "mutation_token": "c-" + uuid.uuid4().hex,
    })
    batch.handle(project, tools, "batch.start", {
        "batch_id": created["batch_id"],
        "mutation_token": "s-" + uuid.uuid4().hex,
    })
    status = _wait_for_terminal(project, tools, created["batch_id"])
    _assert_schema(schemas, "batch.status", status)
    assert status["total"] == 2
    assert status["failed"] == 1
    assert status["succeeded"] == 1
    assert status["state"] == "completed_with_issues"
    by_id = {item["assignment_id"]: item for item in status["items"]}
    assert by_id[silence_id]["state"] == "failed"
    assert by_id[silence_id]["error_code"]
    assert by_id[transient_id]["state"] == "succeeded"
    assert len(by_id[transient_id]["candidate_ids"]) >= 1

    retry = batch.handle(project, tools, "batch.retry", {
        "batch_id": created["batch_id"],
        "mutation_token": "r-" + uuid.uuid4().hex,
    })
    _assert_schema(schemas, "batch.retry", retry)
    assert retry["state"] in {"queued", "running"}
    # Retry bringt nur das gescheiterte Item zurueck in die Queue.
    final = _wait_for_terminal(project, tools, created["batch_id"])
    assert final["state"] == "completed_with_issues"
    assert final["failed"] == 1


# ---------------------------------------------------------------------------
# Pause / Cancel
# ---------------------------------------------------------------------------

def test_pause_and_cancel_transitions(project, tools, media, schemas) -> None:
    ids = _import_all(project, tools, media)
    created = batch.handle(project, tools, "batch.create", {
        "assignment_ids": [ids[media["transient"].name], ids[media["silence"].name]],
        "mutation_token": "c-" + uuid.uuid4().hex,
    })
    batch.handle(project, tools, "batch.start", {
        "batch_id": created["batch_id"],
        "mutation_token": "s-" + uuid.uuid4().hex,
    })
    batch.tick(project, tools)
    paused = batch.handle(project, tools, "batch.pause", {
        "batch_id": created["batch_id"],
        "mutation_token": "p-" + uuid.uuid4().hex,
    })
    _assert_schema(schemas, "batch.pause", paused)
    assert paused["state"] in {"paused", "pausing"}
    resumed = batch.handle(project, tools, "batch.resume", {
        "batch_id": created["batch_id"],
        "mutation_token": "rr-" + uuid.uuid4().hex,
    })
    _assert_schema(schemas, "batch.resume", resumed)
    assert resumed["state"] == "running"
    cancelled = batch.handle(project, tools, "batch.cancel", {
        "batch_id": created["batch_id"],
        "mutation_token": "x-" + uuid.uuid4().hex,
    })
    _assert_schema(schemas, "batch.cancel", cancelled)
    assert cancelled["state"] in {"cancelling", "cancelled"}
    status = _wait_for_terminal(project, tools, created["batch_id"])
    assert status["state"] == "cancelled"
    listing = batch.handle(project, tools, "batch.list", {})
    _assert_schema(schemas, "batch.list", listing)
    ids_present = {b["batch_id"] for b in listing["batches"]}
    assert created["batch_id"] in ids_present
    # Ein abgebrochener Stapel ist endgueltig; ein Retry waere kein Wiederholen
    # fehlgeschlagener Quellen, sondern ein Neustart eines stornierten Laufs.
    with pytest.raises((ValueError, StoreError)) as retry_err:
        batch.handle(project, tools, "batch.retry", {
            "batch_id": created["batch_id"],
            "mutation_token": "xr-" + uuid.uuid4().hex,
        })
    assert "BATCH_STATE" in str(retry_err.value)


# ---------------------------------------------------------------------------
# Vertragsgrenzen und Ressourcen-Admission
# ---------------------------------------------------------------------------

def test_batch_waits_for_analysis_admission(project, tools, media) -> None:
    """While one of our own jobs holds the memory budget the item waits; it is
    started as soon as the budget is free again."""
    ids = _import_all(project, tools, media)
    created = batch.handle(project, tools, "batch.create", {
        "assignment_ids": [ids[media["transient"].name]],
        "mutation_token": "admit-c-" + uuid.uuid4().hex,
    })
    batch.handle(project, tools, "batch.start", {
        "batch_id": created["batch_id"],
        "mutation_token": "admit-s-" + uuid.uuid4().hex,
    })
    scheduler.reset_for_tests()
    scheduler._STATE.reservations.append(scheduler.Reservation(
        ram_bytes=scheduler.WORKER_RAM_BUDGET, disk_bytes=1,
        volume=str(project.root), kind="analysis"))
    try:
        result = batch.tick(project, tools)
        assert result["started"] == 0
        status = batch.handle(project, tools, "batch.status", {
            "batch_id": created["batch_id"]})
        assert status["items"][0]["state"] == "queued"
        running = project.db.execute(
            "SELECT COUNT(*) FROM job WHERE state='running'").fetchone()[0]
        assert running == 0
    finally:
        scheduler.reset_for_tests()
    final = _wait_for_terminal(project, tools, created["batch_id"])
    assert final["state"] == "completed"


def test_item_that_can_never_be_admitted_fails_instead_of_waiting(project, tools, media) -> None:
    """A source whose analysis does not fit the memory budget at all used to
    stay 'queued' for ever with the batch 'running'. It now ends with the
    reason, the batch reaches a terminal state, and a retry works once the
    budget allows it."""
    ids = _import_all(project, tools, media)
    created = batch.handle(project, tools, "batch.create", {
        "assignment_ids": [ids[media["transient"].name]],
        "mutation_token": "never-c-" + uuid.uuid4().hex,
    })
    batch.handle(project, tools, "batch.start", {
        "batch_id": created["batch_id"],
        "mutation_token": "never-s-" + uuid.uuid4().hex,
    })
    scheduler.reset_for_tests()
    scheduler.set_ram_ceiling_for_tests(1)
    try:
        final = _wait_for_terminal(project, tools, created["batch_id"])
    finally:
        scheduler.reset_for_tests()
    assert final["state"] == "completed_with_issues"
    assert final["items"][0]["state"] == "failed"
    assert final["items"][0]["error_code"] == "RAM_BUDGET_EXCEEDED"
    batch.handle(project, tools, "batch.retry", {
        "batch_id": created["batch_id"],
        "mutation_token": "never-r-" + uuid.uuid4().hex,
    })
    again = _wait_for_terminal(project, tools, created["batch_id"])
    assert again["state"] == "completed"
    assert again["items"][0]["candidate_count"] >= 1


def test_batch_render_estimates_with_actual_channel_count(project, tools, monkeypatch) -> None:
    stereo = Path(project.root).parent / "stereo-impulse.wav"
    _write_wav(stereo, np.column_stack([_transient_wav(), _transient_wav()]), RATE)
    imp = ingest.handle(project, tools, "import.commit", {
        "paths": [str(stereo)], "copy_mode": "copy", "recurse": False,
        "mutation_token": "stereo-" + uuid.uuid4().hex,
    })
    assert imp["errors"] == []
    tracks = ingest.handle(project, tools, "tracks.list", {
        "limit": 100, "offset": 0})["items"]
    track = next(t for t in tracks if t["basename"] == stereo.name)
    assert int(track["channels"]) == 2
    created = batch.handle(project, tools, "batch.create", {
        "assignment_ids": [track["assignment_id"]],
        "profile": "event",
        "mutation_token": "stereo-c-" + uuid.uuid4().hex,
    })
    batch.handle(project, tools, "batch.start", {
        "batch_id": created["batch_id"],
        "mutation_token": "stereo-s-" + uuid.uuid4().hex,
    })
    ram_channels: list[int] = []
    disk_channels: list[int] = []
    real_ram = scheduler.estimate_render_ram
    real_disk = scheduler.estimate_render_disk

    def capture_ram(frame_count: int, channels: int, rate: int) -> int:
        ram_channels.append(channels)
        return real_ram(frame_count, channels, rate)

    def capture_disk(rate: int, channels: int, seconds: float) -> int:
        disk_channels.append(channels)
        return real_disk(rate, channels, seconds)

    monkeypatch.setattr(scheduler, "estimate_render_ram", capture_ram)
    monkeypatch.setattr(scheduler, "estimate_render_disk", capture_disk)
    final = _wait_for_terminal(project, tools, created["batch_id"])
    assert final["state"] == "completed"
    assert ram_channels and all(value == 2 for value in ram_channels)
    assert disk_channels and all(value == 2 for value in disk_channels)


def test_status_limits_ids_but_keeps_exact_candidate_count(schemas) -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE batch(id, project_id, snapshot_json, snapshot_hash,
                           policy, state, created_at, finished_at);
        CREATE TABLE batch_item(id, batch_id, assignment_id, state,
                                error_code, item_order);
        CREATE TABLE job(batch_item_id, checkpoint_json);
        CREATE TABLE candidate(id);
    """)
    uid = lambda: str(uuid.uuid4())  # noqa: E731
    project = SimpleNamespace(db=conn, id=uid())
    batch_id = None
    batch_item_id = None
    for i in range(1, 258):
        batch_id = uid()
        batch_item_id = uid()
        conn.execute(
            "INSERT INTO batch VALUES(?,?,?,?,?,?,?,?)",
            (batch_id, project.id, "{}", "0" * 64, "batch_v1",
             "completed", str(i), None))
        conn.execute(
            "INSERT INTO batch_item VALUES(?,?,?,?,?,?)",
            (batch_item_id, batch_id, uid(), "succeeded", None, 0))
    assert batch_id is not None and batch_item_id is not None
    ids = [uid() for _ in range(65)]
    conn.executemany("INSERT INTO candidate VALUES(?)", [(value,) for value in ids])
    conn.execute("DELETE FROM job")
    conn.execute(
        "INSERT INTO job VALUES(?,?)",
        (batch_item_id, json.dumps({"rendered": [
            {"candidate_id": value} for value in ids]})))
    status = batch._read_status(project, {"batch_id": batch_id})  # noqa: SLF001
    _assert_schema(schemas, "batch.status", status)
    assert status["items"][0]["candidate_count"] == 65
    assert len(status["items"][0]["candidate_ids"]) == 64

    listing = batch._read_list(project, {})  # noqa: SLF001
    _assert_schema(schemas, "batch.list", listing)
    assert listing["total"] == 257
    assert len(listing["batches"]) == 256
    page2 = batch._read_list(project, {"limit": 256, "offset": 256})  # noqa: SLF001
    _assert_schema(schemas, "batch.list", page2)
    assert page2["total"] == 257
    assert len(page2["batches"]) == 1
