"""Reale Tests fuer warme Analyse-Worker (foley_engine.workers).

Diese Tests starten echte spawn-Worker-Prozesse (``spawn_warm_worker``) und
nutzen real importiertes PCM-Material aus einem echten Projekt (``ingest``).
Es werden keine Produktfunktionen gemockt oder ersetzt; geprueft wird die
Worker-Seite der Pipe direkt ueber ``send_task``/``read_message``/
``read_result``.

Abgedeckt:

* Zwei Aufgaben auf demselben warmen Worker: derselbe Prozess (PID), zwei
  echte, unterschiedliche Attempt-UUIDs, deterministische Event-Listen.
* ``max_jobs=2``: der Worker beendet sich nach zwei Aufgaben von selbst;
  der Controller kann das ueber ``proc.join`` beobachten.
* Beendet man den eigenen Kindprozess waehrend einer laufenden Aufgabe,
  liefert ``read_result`` einen Fehler (kein Haenger), und ein frisch
  gespawnter Worker fuehrt eine neue Aufgabe erfolgreich aus.
* Strikte Aufraeumung auch bei Assertionsfehlern (``finally``).

Keine Mocks, keine Skips, keine echten Benutzerdaten; alles laeuft in
temporaeren Verzeichnissen und bleibt unter 90 s.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
import wave
from pathlib import Path

import numpy as np
import pytest

P = Path(__file__).resolve()
REPO = P.parents[2]
ENGINE = REPO / "engine"
SRC = ENGINE / "foley_engine"
for _p in (str(ENGINE), str(SRC)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from foley_engine.store import Project  # noqa: E402
from foley_engine import ingest  # noqa: E402
from foley_engine import workers as _workers  # noqa: E402

RATE = 48000
REPLY_BUDGET = 30.0
EXIT_BUDGET = 10.0


# ---------------------------------------------------------------------------
# Fixtures / Hilfen
# ---------------------------------------------------------------------------

def _load_tools() -> dict[str, str]:
    path = REPO / ".local" / "tools.json"
    if not path.is_file():
        pytest.fail(f"tools.json fehlt: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("tools", data) if isinstance(data, dict) else {}
    tools: dict[str, str] = {}
    for name in ("ffmpeg", "ffprobe"):
        entry = raw.get(name) if isinstance(raw, dict) else None
        if isinstance(entry, dict):
            entry = entry.get("path")
        if isinstance(entry, str) and entry:
            tools[name] = entry
    for req in ("ffmpeg", "ffprobe"):
        if req not in tools or not Path(tools[req]).is_file():
            pytest.fail(f"Pflicht-Tool fehlt: {req}")
    return tools


def _transient_wav(rate: int = RATE) -> np.ndarray:
    """Kurzer Rausch-Transient (~0.05 s) in 1.0 s Stille."""
    n = int(rate * 1.0)
    x = np.zeros(n, dtype=np.float32)
    start = int(rate * 0.30)
    length = int(rate * 0.05)
    rng = np.random.default_rng(0x5EED)
    noise = rng.standard_normal(length).astype(np.float32)
    env = np.exp(-np.linspace(0.0, 8.0, length, dtype=np.float64)).astype(np.float32)
    x[start:start + length] = (0.8 * noise * env)
    return x


def _write_wav(dst: Path, audio: np.ndarray, rate: int) -> None:
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        q = np.clip(audio * 32767.0, -32768, 32767).astype("<i2")
        w.writeframes(q.tobytes())


@pytest.fixture(scope="module")
def tools() -> dict[str, str]:
    return _load_tools()


@pytest.fixture(scope="module")
def source_wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("worker-reuse-media")
    dst = base / "transient.wav"
    _write_wav(dst, _transient_wav(), RATE)
    return dst


def _cleanup_proc(proc) -> None:
    if proc is None:
        return
    try:
        if proc.is_alive():
            try:
                proc.terminate()
            except (OSError, ValueError):
                pass
            proc.join(timeout=5.0)
        if proc.is_alive():
            try:
                proc.kill()
            except (OSError, ValueError):
                pass
            proc.join(timeout=5.0)
    except (OSError, ValueError):
        pass


def _send_and_read(conn, payload: dict) -> dict:
    assert _workers.send_task(conn, payload), "send_task lehnte Payload ab"
    msg = _workers.read_message(conn, REPLY_BUDGET)
    assert msg.get("kind") != "timeout", "Worker antwortete nicht im Budget"
    return msg


def _payload_for(project: Project, tools: dict[str, str], profile: str) -> dict:
    """Baut den echten Analyse-Payload aus der importierten transient.wav."""
    row = project.db.execute(
        "SELECT t.id, t.sample_rate, t.channel_count, t.frame_count, "
        "       ar.audio_hash, ar.relative_audio_path, ar.relative_sidecar_path "
        "FROM track t JOIN artifact ar ON ar.id=t.artifact_id "
        "JOIN assignment a ON a.source_id=t.source_id AND a.stream_index=t.stream_index "
        "WHERE ar.state='published' AND ar.artifact_role='pcm_master' "
        "ORDER BY t.created_at LIMIT 1"
    ).fetchone()
    assert row is not None, "Track transient.wav wurde nicht importiert"
    root = Path(project.root).resolve()
    audio_path = (root / row["relative_audio_path"]).resolve()
    sidecar_path = (root / row["relative_sidecar_path"]).resolve()
    assert audio_path.is_file(), f"Audio fehlt: {audio_path}"
    assert sidecar_path.is_file(), f"Sidecar fehlt: {sidecar_path}"
    return {
        "audio_path": str(audio_path),
        "sidecar_path": str(sidecar_path),
        "ffmpeg": tools["ffmpeg"],
        "ffprobe": tools["ffprobe"],
        "audio_sha": row["audio_hash"],
        "frame_count": int(row["frame_count"]),
        "sample_rate": int(row["sample_rate"]),
        "channel_count": int(row["channel_count"]),
        "profile": profile,
        "attempt_uuid": str(uuid.uuid4()),
    }


def _event_signature(events: list[dict]) -> list[tuple[int, int]]:
    return [(int(e["start_frame"]), int(e["end_frame"])) for e in events]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_warm_worker_reuse_and_self_exit(tmp_path: Path, tools, source_wav) -> None:
    """Zwei echte Aufgaben auf einem Worker, deterministische Events,
    derselbe Prozess, danach Selbstaustritt nach ``max_jobs=2``."""
    root = tmp_path / f"proj-{uuid.uuid4().hex[:10]}"
    root.mkdir()
    project = Project.create(root, name="WorkerReuse")
    proc = None
    conn = None
    try:
        imp = ingest.handle(project, tools, "import.commit", {
            "paths": [str(source_wav)], "copy_mode": "copy", "recurse": False,
            "mutation_token": "imp-" + uuid.uuid4().hex,
        })
        assert imp["errors"] == [], imp

        profile = "general"
        payload_a = _payload_for(project, tools, profile)
        payload_b = _payload_for(project, tools, profile)
        assert payload_a["attempt_uuid"] != payload_b["attempt_uuid"]

        proc, conn = _workers.spawn_warm_worker(str(project.root), max_jobs=2,
                                                idle_timeout=60.0)
        pid_first = proc.pid
        assert pid_first and proc.is_alive(), "Worker lief nicht an"

        msg_a = _send_and_read(conn, payload_a)
        assert msg_a.get("kind") == "ok", f"Aufgabe A fehlgeschlagen: {msg_a!r}"
        assert msg_a.get("attempt_uuid") == payload_a["attempt_uuid"]
        assert isinstance(msg_a.get("events"), list) and msg_a["events"], \
            f"keine Events: {msg_a!r}"
        assert msg_a.get("sample_rate") == RATE
        assert msg_a.get("event_count") == len(msg_a["events"])

        msg_b = _send_and_read(conn, payload_b)
        assert msg_b.get("kind") == "ok", f"Aufgabe B fehlgeschlagen: {msg_b!r}"
        assert msg_b.get("attempt_uuid") == payload_b["attempt_uuid"]
        assert msg_b["attempt_uuid"] != msg_a["attempt_uuid"], \
            "Attempt-UUID wurde nicht unterscheidbar weitergereicht"
        assert _event_signature(msg_b["events"]) == _event_signature(msg_a["events"]), \
            "Events sind nicht deterministisch"
        # derselbe Prozess hat beide Aufgaben ausgefuehrt
        assert proc.pid == pid_first
        # Worker beendet sich nach max_jobs=2 von selbst
        proc.join(timeout=EXIT_BUDGET)
        assert not proc.is_alive(), "Worker endete nicht nach max_jobs=2"
        assert proc.exitcode == 0, f"unerwarteter Exitcode {proc.exitcode}"
    finally:
        if conn is not None:
            try:
                _workers.send_bye(conn)
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
        _cleanup_proc(proc)
        try:
            project.close()
        except Exception:
            pass


def test_kill_during_task_errors_then_fresh_worker_succeeds(tmp_path: Path, tools,
                                                             source_wav) -> None:
    """Stirbt der Worker waehrend einer gelaufenen Aufgabe, liefert die Pipe
    einen Fehler statt zu haengen; ein frisch gespawnter Worker arbeitet den
    naechsten Payload erfolgreich ab."""
    root = tmp_path / f"proj-{uuid.uuid4().hex[:10]}"
    root.mkdir()
    project = Project.create(root, name="WorkerKill")
    proc_one = None
    conn_one = None
    proc_two = None
    conn_two = None
    try:
        imp = ingest.handle(project, tools, "import.commit", {
            "paths": [str(source_wav)], "copy_mode": "copy", "recurse": False,
            "mutation_token": "imp-" + uuid.uuid4().hex,
        })
        assert imp["errors"] == [], imp

        payload_first = _payload_for(project, tools, "general")
        proc_one, conn_one = _workers.spawn_warm_worker(
            str(project.root), max_jobs=4, idle_timeout=60.0)
        assert proc_one.is_alive()

        assert _workers.send_task(conn_one, payload_first), "Task nicht zugestellt"
        # Eigenen Kindprozess gezielt beenden, waehrend die Aufgabe laeuft.
        if proc_one.is_alive():
            proc_one.kill()
            proc_one.join(timeout=5.0)
        assert not proc_one.is_alive()

        # Das Lesen darf nicht blockieren und muss einen Fehler melden.
        started = time.monotonic()
        result = _workers.read_result(conn_one, REPLY_BUDGET, proc=proc_one)
        elapsed = time.monotonic() - started
        assert elapsed < REPLY_BUDGET, "read_result blockierte"
        assert elapsed < 2.0, f"toter Worker wurde zu spaet gemeldet: {elapsed:.2f}s"
        assert result.get("kind") == "error", \
            f"toten Worker nicht als Fehler gemeldet: {result!r}"

        try:
            conn_one.close()
        except Exception:
            pass
        conn_one = None

        # Ein frischer Worker arbeitet einen neuen Payload erfolgreich ab.
        payload_second = _payload_for(project, tools, "general")
        proc_two, conn_two = _workers.spawn_warm_worker(
            str(project.root), max_jobs=1, idle_timeout=60.0)
        assert proc_two.is_alive()
        msg = _send_and_read(conn_two, payload_second)
        assert msg.get("kind") == "ok", f"frischer Worker scheiterte: {msg!r}"
        assert msg.get("attempt_uuid") == payload_second["attempt_uuid"]
        assert msg["events"], "keine Events vom frischen Worker"
        proc_two.join(timeout=EXIT_BUDGET)
        assert not proc_two.is_alive(), "frischer Worker endete nicht"
    finally:
        for conn in (conn_one, conn_two):
            if conn is not None:
                try:
                    _workers.send_bye(conn)
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
        _cleanup_proc(proc_one)
        _cleanup_proc(proc_two)
        try:
            project.close()
        except Exception:
            pass
