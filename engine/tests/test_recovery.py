"""Tests fuer ``foley_engine.recovery`` (Journal, Crash-Klassifikation, Lease).

Die Tests arbeiten mit dem echten Modul und einer schlanken SQLite-Datenbank
mit denselben relevanten Tabellen/Spalten wie das Projekt. So bleiben die
SQL-Abfragen und Transaktionen echt, ohne einen vollstaendigen Audio-Import
aufbauen zu muessen.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

from foley_engine import recovery as rec


class FakeProject:
    def __init__(self, root):
        self.root = Path(root)
        self.id = "proj-1"
        self.epoch = 5
        self._closed = False
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """
            CREATE TABLE job (
                id TEXT PRIMARY KEY, project_id TEXT, stage TEXT, state TEXT,
                attempt_no INTEGER, role TEXT, checkpoint_json TEXT,
                batch_item_id TEXT
            );
            CREATE TABLE job_attempt (
                id TEXT PRIMARY KEY, job_id TEXT, attempt_no INTEGER,
                attempt_uuid TEXT, controller_epoch INTEGER, state TEXT,
                result_json TEXT, ended_at TEXT
            );
            CREATE TABLE batch (id TEXT PRIMARY KEY, project_id TEXT, state TEXT,
                                finished_at TEXT);
            CREATE TABLE batch_item (
                id TEXT PRIMARY KEY, batch_id TEXT, assignment_id TEXT,
                state TEXT, error_code TEXT
            );
            """
        )

    @contextmanager
    def transaction(self):
        try:
            yield self.db
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def close(self):
        self.db.close()


def _add_job(p, job_id="job-1", *, project_id=None, stage="analyze",
             state="running", attempt_no=1, batch_item_id=None):
    p.db.execute(
        "INSERT INTO job(id,project_id,stage,state,attempt_no,role,"
        "checkpoint_json,batch_item_id) VALUES(?,?,?,?,?,?,?,?)",
        (job_id, project_id or p.id, stage, state, attempt_no, "worker", None,
         batch_item_id),
    )
    p.db.commit()


def _add_attempt(p, attempt_uuid="att-1", job_id="job-1", *,
                 attempt_id=None, attempt_no=1, epoch=0, state="running"):
    p.db.execute(
        "INSERT INTO job_attempt(id,job_id,attempt_no,attempt_uuid,"
        "controller_epoch,state,result_json) VALUES(?,?,?,?,?,?,?)",
        (attempt_id or uuid.uuid4().hex, job_id, attempt_no, attempt_uuid,
         epoch, state, None),
    )
    p.db.commit()


def _add_batch(p, batch_id="batch-1", state="running"):
    p.db.execute("INSERT INTO batch(id,project_id,state) VALUES(?,?,?)",
                 (batch_id, p.id, state))
    p.db.commit()


def _add_batch_item(p, item_id="item-1", batch_id="batch-1", state="running"):
    p.db.execute(
        "INSERT INTO batch_item(id,batch_id,assignment_id,state,error_code) "
        "VALUES(?,?,?,?,?)", (item_id, batch_id, "as-1", state, None))
    p.db.commit()


def _journal_dirs(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "journals").mkdir(exist_ok=True)


def _make_final(dirpath, *, sidecar=True, content=b"audio-data",
                name="audio.wav"):
    dirpath = Path(dirpath)
    dirpath.mkdir(parents=True, exist_ok=True)
    audio = dirpath / name
    audio.write_bytes(content)
    if sidecar:
        (dirpath / (name + ".provenance.json")).write_text("{}", encoding="utf-8")
    return hashlib.sha256(content).hexdigest()


def _write_journal(root, *, journal_id=None, attempt_uuid="att-1",
                   job_id="job-1", phase="published", audio_sha="",
                   final_dir=None, staging_dir=None):
    _journal_dirs(Path(root))
    jid = journal_id or uuid.uuid4().hex
    payload = {
        "schema_version": 1,
        "journal_id": jid,
        "attempt_uuid": attempt_uuid,
        "job_id": job_id,
        "owner_type": "batch",
        "owner_id": "owner-1",
        "recipe_hash": "r" * 64,
        "audio_sha": audio_sha,
        "sidecar_sha": "s" * 64,
        "staging_dir": str(staging_dir or (Path(root) / "staging")),
        "final_dir": str(final_dir or (Path(root) / "final")),
        "phase": phase,
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    path = Path(root) / "journals" / (jid + ".json")
    path.write_text(json.dumps(payload), encoding="utf-8")
    return jid, path


class _BadDir:
    def iterdir(self):
        raise OSError("kein Zugriff")


# ---------------------------------------------------------------------------
# Journal-Pfade, ID, atomare Writes und Reads
# ---------------------------------------------------------------------------

def test_journal_id_and_path(tmp_path):
    jid = rec.new_journal_id()
    assert len(jid) == 32 and all(c in "0123456789abcdef" for c in jid)
    root = tmp_path / "project"
    path = rec._journal_path(root, jid)
    assert path == root / "journals" / (jid + ".json")
    assert path.parent.is_dir()
    with pytest.raises(ValueError, match="BAD_JOURNAL_ID"):
        rec._journal_path(root, "ungueltig")


def test_atomic_write_roundtrip_and_size_limit(tmp_path):
    target = tmp_path / "journal.json"
    payload = {"a": 1, "text": "äöü"}
    rec._atomic_write(target, payload)
    assert json.loads(target.read_text(encoding="utf-8")) == payload
    assert not list(tmp_path.glob(".journal.json.tmp-*"))

    with pytest.raises(ValueError, match="JOURNAL_TOO_LARGE"):
        rec._atomic_write(tmp_path / "too-big.json",
                          {"blob": "x" * (rec.JOURNAL_LIMIT + 1)})


def test_atomic_write_removes_temp_file_on_replace_error(tmp_path, monkeypatch):
    target = tmp_path / "journal.json"

    def fail(_src, _dst):
        raise OSError("replace kaputt")

    monkeypatch.setattr(rec.os, "replace", fail)
    with pytest.raises(OSError):
        rec._atomic_write(target, {"phase": "prepared"})
    assert not target.exists()
    assert not list(tmp_path.glob(".journal.json.tmp-*"))


def test_atomic_write_ignores_cleanup_oserror(tmp_path, monkeypatch):
    target = tmp_path / "journal.json"
    original_exists = Path.exists

    def fake_exists(self):
        return True if ".tmp-" in self.name else original_exists(self)

    monkeypatch.setattr(Path, "exists", fake_exists)
    rec._atomic_write(target, {"phase": "prepared"})
    assert target.is_file()


def test_read_json_validation(tmp_path):
    valid = tmp_path / "valid.json"
    valid.write_text(json.dumps({"phase": "prepared"}), encoding="utf-8")
    assert rec._read_json(valid) == {"phase": "prepared"}

    empty = tmp_path / "empty.json"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="JOURNAL_INVALID"):
        rec._read_json(empty)

    invalid_utf8 = tmp_path / "utf8.json"
    invalid_utf8.write_bytes(b"\xff")
    with pytest.raises(ValueError, match="JOURNAL_INVALID"):
        rec._read_json(invalid_utf8)

    invalid_json = tmp_path / "json.json"
    invalid_json.write_bytes(b"{")
    with pytest.raises(ValueError, match="JOURNAL_INVALID"):
        rec._read_json(invalid_json)

    not_object = tmp_path / "list.json"
    not_object.write_bytes(b"[]")
    with pytest.raises(ValueError, match="JOURNAL_INVALID"):
        rec._read_json(not_object)

    oversized = tmp_path / "big.json"
    oversized.write_bytes(b"{" + b"x" * (rec.JOURNAL_LIMIT + 1))
    with pytest.raises(ValueError, match="JOURNAL_INVALID"):
        rec._read_json(oversized)

    directory = tmp_path / "dir.json"
    directory.mkdir()
    with pytest.raises(ValueError, match="JOURNAL_INVALID"):
        rec._read_json(directory)


# ---------------------------------------------------------------------------
# JournalEntry und Publish-Lebenszyklus
# ---------------------------------------------------------------------------

def test_journal_entry_as_dict():
    entry = rec.JournalEntry(
        journal_id="j" * 32, attempt_uuid="a", job_id="job", owner_type="batch",
        owner_id="owner", recipe_hash="r", audio_sha="a" * 64,
        sidecar_sha="s" * 64, staging_dir="stage", final_dir="final",
        phase=rec.PHASE_PREPARED, path=Path("x.json"),
    )
    data = entry.as_dict()
    assert data["schema_version"] == 1
    assert data["journal_id"] == "j" * 32
    assert data["phase"] == rec.PHASE_PREPARED
    assert "path" not in data and isinstance(data["updated_at"], str)


def test_prepare_publish_writes_prepared_journal(tmp_path):
    root = tmp_path / "project"
    jid, path = rec.prepare_publish(
        root, attempt_uuid="att", job_id="job", owner_type="batch",
        owner_id="owner", recipe_hash="r" * 64, staging_dir="stage",
        final_dir="final",
    )
    assert path == root / "journals" / (jid + ".json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["phase"] == rec.PHASE_PREPARED
    assert payload["journal_id"] == jid
    assert payload["audio_sha"] == "" and payload["sidecar_sha"] == ""


def test_mark_staged_verified_phase_and_hash_validation(tmp_path):
    _, path = rec.prepare_publish(
        tmp_path, attempt_uuid="att", job_id="job", owner_type="batch",
        owner_id="owner", recipe_hash="r" * 64, staging_dir="stage",
        final_dir="final",
    )
    with pytest.raises(ValueError, match="JOURNAL_HASH"):
        rec.mark_staged_verified(path, audio_sha="x" * 63, sidecar_sha="s" * 64)
    with pytest.raises(ValueError, match="JOURNAL_HASH"):
        rec.mark_staged_verified(path, audio_sha="a" * 64, sidecar_sha=12)
    rec.mark_staged_verified(path, audio_sha="a" * 64, sidecar_sha="s" * 64)
    payload = rec._read_json(path)
    assert payload["phase"] == rec.PHASE_STAGED
    assert payload["audio_sha"] == "a" * 64
    with pytest.raises(ValueError, match="JOURNAL_PHASE"):
        rec.mark_staged_verified(path, audio_sha="b" * 64, sidecar_sha="s" * 64)


def test_journal_phase_transitions_and_errors(tmp_path):
    def prepared(name):
        return rec.prepare_publish(
            tmp_path / name, attempt_uuid="att", job_id="job",
            owner_type="batch", owner_id="owner", recipe_hash="r",
            staging_dir="stage", final_dir="final")[1]

    path = prepared("published")
    with pytest.raises(ValueError, match="JOURNAL_PHASE"):
        rec.mark_published(path)
    with pytest.raises(ValueError, match="JOURNAL_PHASE"):
        rec.mark_db_committed(path)
    with pytest.raises(ValueError, match="JOURNAL_PHASE"):
        rec.mark_cleaned(path)
    rec.mark_staged_verified(path, audio_sha="a" * 64, sidecar_sha="s" * 64)
    with pytest.raises(ValueError, match="JOURNAL_PHASE"):
        rec.mark_db_committed(path)
    rec.mark_published(path)
    with pytest.raises(ValueError, match="JOURNAL_PHASE"):
        rec.mark_published(path)
    rec.mark_db_committed(path)
    with pytest.raises(ValueError, match="JOURNAL_PHASE"):
        rec.mark_db_committed(path)
    rec.mark_cleaned(path)
    assert rec._read_json(path)["phase"] == rec.PHASE_CLEANED

    # cleaned ist auch direkt aus published erlaubt.
    path2 = prepared("cleaned-from-published")
    rec.mark_staged_verified(path2, audio_sha="a" * 64, sidecar_sha="s" * 64)
    rec.mark_published(path2)
    rec.mark_cleaned(path2)
    assert rec._read_json(path2)["phase"] == rec.PHASE_CLEANED


# ---------------------------------------------------------------------------
# Journal-Liste, Scan, Quarantaene
# ---------------------------------------------------------------------------

def test_journal_entries_returns_empty_on_iterdir_oserror(monkeypatch, tmp_path):
    monkeypatch.setattr(rec, "_journal_root", lambda _root: _BadDir())
    assert list(rec._journal_entries(tmp_path)) == []


def test_journal_entries_filters_invalid_files(tmp_path):
    root = tmp_path / "project"
    jid, path = _write_journal(root, phase=rec.PHASE_PREPARED)
    _journal_dirs(root)
    (root / "journals" / "readme.txt").write_text("kein journal", encoding="utf-8")
    (root / "journals" / "kaputt.json").write_text("{", encoding="utf-8")
    _write_journal(root, phase="unbekannt")
    _write_journal(root, journal_id="kein-token", phase=rec.PHASE_PREPARED)
    (root / "journals" / "ordner.json").mkdir()
    entries = list(rec._journal_entries(root))
    assert [p for p, _ in entries] == [path]
    assert entries[0][1]["journal_id"] == jid


def test_scan_final_dir_variants(tmp_path, monkeypatch):
    assert rec._scan_final_dir(tmp_path / "fehlt") == (None, None)
    assert rec._scan_final_dir(_BadDir()) == (None, None)

    empty = tmp_path / "empty"
    empty.mkdir()
    assert rec._scan_final_dir(empty) == (None, None)

    two = tmp_path / "two"
    _make_final(two, name="a.wav")
    _make_final(two, name="b.wav")
    assert rec._scan_final_dir(two) == (None, None)

    no_sidecar = tmp_path / "no-sidecar"
    sha = _make_final(no_sidecar, sidecar=False)
    assert rec._scan_final_dir(no_sidecar) == (sha, None)

    with_sidecar = tmp_path / "with-sidecar"
    sha2 = _make_final(with_sidecar, name="UP.WAV")
    assert rec._scan_final_dir(with_sidecar) == (sha2, "present")

    def fail_hash(_path):
        raise OSError("hash kaputt")

    monkeypatch.setattr(rec, "_sha256_file", fail_hash)
    with_sidecar2 = tmp_path / "with-sidecar2"
    _make_final(with_sidecar2)
    assert rec._scan_final_dir(with_sidecar2) == (None, None)


def test_quarantine_dir_moves_and_handles_errors(tmp_path, monkeypatch):
    root = tmp_path / "project"
    path = tmp_path / "pending"
    path.mkdir()
    (path / "x").write_text("x", encoding="utf-8")
    assert rec.quarantine_dir(root, tmp_path / "fehlt") is None
    target = rec.quarantine_dir(root, path)
    assert target is not None and target.is_dir()
    assert target.parent == root / "scratch" / "quarantine"
    assert target.name.startswith("pending-") and len(target.name) == len("pending-") + 8
    assert not path.exists()

    path2 = tmp_path / "pending2"
    path2.mkdir()
    monkeypatch.setattr(rec.os, "replace",
                        lambda *_a: (_ for _ in ()).throw(OSError("voll")))
    assert rec.quarantine_dir(root, path2) is None
    assert path2.exists()


# ---------------------------------------------------------------------------
# classify_pending: Stale-Jobs und Batch-Zustaende
# ---------------------------------------------------------------------------

def test_classify_pending_closed_project_rejected(tmp_path):
    p = FakeProject(tmp_path)
    p._closed = True
    with pytest.raises(ValueError, match="STORE_CLOSED"):
        rec.classify_pending(p)
    p.close()


def test_classify_pending_interrupts_stale_analysis_jobs(tmp_path):
    p = FakeProject(tmp_path)
    _add_batch(p, state="running")
    _add_batch_item(p, state="running")
    _add_job(p, batch_item_id="item-1", state="running", stage="analyze")
    _add_attempt(p, state="running", epoch=p.epoch - 1)
    result = rec.classify_pending(p)
    assert result["epoch"] == p.epoch
    assert result["interrupted_jobs"] == 1
    assert result["interrupted_attempts"] == 1
    assert p.db.execute("SELECT state FROM job WHERE id='job-1'").fetchone()[0] == "interrupted"
    assert p.db.execute("SELECT state FROM job_attempt").fetchone()[0] == "interrupted"
    assert p.db.execute("SELECT state,error_code FROM batch_item").fetchone()[0:2] == ("interrupted", "INTERRUPTED")
    assert p.db.execute("SELECT state FROM batch").fetchone()[0] == "interrupted"
    p.close()


def test_classify_pending_interrupts_queued_batches_without_jobs(tmp_path):
    p = FakeProject(tmp_path)
    _add_batch(p, state="queued")
    _add_batch_item(p, state="running")
    result = rec.classify_pending(p)
    assert result["interrupted_jobs"] == 0
    assert result["interrupted_attempts"] == 0
    assert p.db.execute("SELECT state FROM batch").fetchone()[0] == "interrupted"
    assert p.db.execute("SELECT state FROM batch_item").fetchone()[0] == "interrupted"
    p.close()


# ---------------------------------------------------------------------------
# classify_pending: Journal-Reconcile
# ---------------------------------------------------------------------------

def test_classify_pending_journal_adoption_final_and_staging(tmp_path):
    root = tmp_path / "project"
    p = FakeProject(root)
    final = root / "final"
    sha = _make_final(final)
    _add_attempt(p, "att-final")
    jid_final, _ = _write_journal(root, attempt_uuid="att-final",
                                  phase=rec.PHASE_STAGED, audio_sha=sha,
                                  final_dir=final)

    staging = root / "staging"
    sha_stage = _make_final(staging, content=b"staging-audio")
    _add_attempt(p, "att-stage", state="interrupted")
    jid_stage, _ = _write_journal(root, attempt_uuid="att-stage",
                                  phase=rec.PHASE_PUBLISHED,
                                  audio_sha=sha_stage, staging_dir=staging,
                                  final_dir=root / "no-final")
    result = rec.classify_pending(p)
    assert set(result["adopted_journals"]) == {jid_final, jid_stage}
    assert result["quarantined"] == [] and result["missing_artifacts"] == []
    p.close()


def test_classify_pending_journal_completed_phases_are_skipped(tmp_path):
    root = tmp_path / "project"
    p = FakeProject(root)
    _write_journal(root, attempt_uuid="missing-1", phase=rec.PHASE_DB)
    _write_journal(root, attempt_uuid="missing-2", phase=rec.PHASE_CLEANED)
    result = rec.classify_pending(p)
    assert result["adopted_journals"] == []
    assert result["quarantined"] == [] and result["missing_artifacts"] == []
    p.close()


def test_classify_pending_journal_quarantine_reasons(tmp_path):
    root = tmp_path / "project"
    p = FakeProject(root)
    # ATTEMPT_MISSING
    jid_missing, _ = _write_journal(root, attempt_uuid="att-missing",
                                    phase=rec.PHASE_PUBLISHED)
    # ATTEMPT_NOT_ACTIVE
    _add_attempt(p, "att-done", job_id="job-done", state="completed")
    jid_inactive, _ = _write_journal(root, attempt_uuid="att-done",
                                     job_id="job-done", phase=rec.PHASE_PUBLISHED)
    # HASH_MISMATCH
    final = root / "final"
    _make_final(final)
    _add_attempt(p, "att-mismatch")
    jid_hash, _ = _write_journal(root, attempt_uuid="att-mismatch",
                                 phase=rec.PHASE_PUBLISHED, audio_sha="0" * 64,
                                 final_dir=final)
    result = rec.classify_pending(p)
    reasons = {q["journal"]: q["reason"] for q in result["quarantined"]}
    assert reasons[jid_missing] == "ATTEMPT_MISSING"
    assert reasons[jid_inactive] == "ATTEMPT_NOT_ACTIVE"
    assert reasons[jid_hash] == "HASH_MISMATCH"
    assert result["adopted_journals"] == [] and result["missing_artifacts"] == []
    assert next(q for q in result["quarantined"] if q["journal"] == jid_inactive)["attempt_state"] == "completed"
    p.close()


def test_classify_pending_missing_artifacts_and_prepared_without_audio(tmp_path):
    root = tmp_path / "project"
    p = FakeProject(root)
    _add_attempt(p, "att-no-artifact")
    jid_missing, _ = _write_journal(root, attempt_uuid="att-no-artifact",
                                    phase=rec.PHASE_PUBLISHED, audio_sha="a" * 64)
    _add_attempt(p, "att-prepared")
    prepared_final = root / "prepared-final"
    _make_final(prepared_final)
    jid_prepared, _ = _write_journal(root, attempt_uuid="att-prepared",
                                     phase=rec.PHASE_PREPARED,
                                     final_dir=prepared_final)
    result = rec.classify_pending(p)
    assert result["missing_artifacts"] == [jid_missing]
    assert result["adopted_journals"] == [] and result["quarantined"] == []
    p.close()


def test_classify_pending_row_lookup_error_is_ignored(tmp_path, monkeypatch):
    root = tmp_path / "project"
    p = FakeProject(root)
    _add_attempt(p, "att-error")
    _write_journal(root, attempt_uuid="att-error", phase=rec.PHASE_PUBLISHED)
    monkeypatch.setattr(rec, "_row_attempt",
                        lambda *_a: (_ for _ in ()).throw(RuntimeError("db weg")))
    result = rec.classify_pending(p)
    assert result["adopted_journals"] == [] and result["quarantined"] == []
    p.close()


def test_classify_pending_reconcile_entry(tmp_path):
    p = FakeProject(tmp_path)
    result = rec.reconcile_after_crash(p)
    assert result["epoch"] == p.epoch
    assert result["interrupted_jobs"] == 0 and result["interrupted_attempts"] == 0
    p.close()


# ---------------------------------------------------------------------------
# Row-Helfer und Lease-Pruefung
# ---------------------------------------------------------------------------

def test_row_attempt_and_row_job(tmp_path):
    p = FakeProject(tmp_path)
    _add_job(p, stage="analyze", state="running", batch_item_id="item-1")
    _add_attempt(p, attempt_uuid="att-row", state="running", epoch=3)
    attempt = rec._row_attempt(p.db, "att-row")
    job = rec._row_job(p.db, "job-1")
    assert attempt["attempt_uuid"] == "att-row" and attempt["state"] == "running"
    assert attempt["controller_epoch"] == 3
    assert job["stage"] == "analyze" and job["state"] == "running"
    assert rec._row_attempt(p.db, "fehlt") is None
    assert rec._row_job(p.db, "fehlt") is None
    p.close()


def test_publish_lease_check_matrix(tmp_path):
    p = FakeProject(tmp_path)

    def lease(attempt_uuid, stage="analyze"):
        return rec.publish_lease_check(p.db, attempt_uuid, stage=stage)

    assert lease("missing") == {"valid": False, "reason": "ATTEMPT_MISSING"}

    _add_attempt(p, "att-idle", job_id="job-none", state="completed")
    assert lease("att-idle") == {"valid": False, "reason": "ATTEMPT_NOT_RUNNING",
                                 "state": "completed"}

    _add_attempt(p, "att-nojob", job_id="job-absent", state="running")
    assert lease("att-nojob") == {"valid": False, "reason": "JOB_MISSING"}

    _add_job(p, "job-stage", stage="render", state="running")
    _add_attempt(p, "att-stage", job_id="job-stage", state="running")
    assert lease("att-stage") == {"valid": False, "reason": "STAGE_MISMATCH"}

    _add_job(p, "job-failed", stage="analyze", state="failed")
    _add_attempt(p, "att-failed", job_id="job-failed", state="running")
    assert lease("att-failed") == {"valid": False, "reason": "JOB_NOT_RUNNING"}

    _add_job(p, "job-valid", stage="analyze", state="running")
    _add_attempt(p, "att-valid", job_id="job-valid", state="running")
    assert lease("att-valid") == {"valid": True}
    p.close()


def test_restart_makes_paused_and_cancelling_batches_recoverable(tmp_path):
    """After a close or crash no worker runs any more. A paused batch must not
    keep 'running' items with no job behind them (it could then be neither
    resumed, cancelled nor retried), and a cancel that the crash overtook is
    finished, not 'cancelling' for ever."""
    p = FakeProject(tmp_path)
    p.db.executescript(
        """
        INSERT INTO batch(id, project_id, state) VALUES
            ('b-paused', 'proj-1', 'paused'), ('b-cancel', 'proj-1', 'cancelling'),
            ('b-run', 'proj-1', 'running'), ('b-done', 'proj-1', 'completed');
        INSERT INTO batch_item(id, batch_id, assignment_id, state, error_code) VALUES
            ('i1', 'b-paused', 'a1', 'running', NULL),
            ('i2', 'b-paused', 'a2', 'queued', NULL),
            ('i3', 'b-cancel', 'a3', 'running', NULL),
            ('i4', 'b-cancel', 'a4', 'queued', NULL),
            ('i5', 'b-cancel', 'a5', 'succeeded', NULL),
            ('i6', 'b-run', 'a6', 'running', NULL),
            ('i7', 'b-done', 'a7', 'succeeded', NULL);
        """
    )
    rec.reconcile_after_crash(p)
    batches = dict(p.db.execute("SELECT id, state FROM batch").fetchall())
    items = {row[0]: (row[1], row[2]) for row in
             p.db.execute("SELECT id, state, error_code FROM batch_item")}
    assert batches == {"b-paused": "paused", "b-cancel": "cancelled",
                       "b-run": "interrupted", "b-done": "completed"}
    assert items["i1"] == ("interrupted", "INTERRUPTED")     # resumable
    assert items["i2"] == ("queued", None)
    assert items["i3"] == ("cancelled", "CANCELLED")
    assert items["i4"] == ("cancelled", "CANCELLED")
    assert items["i5"] == ("succeeded", None)
    assert items["i6"] == ("interrupted", "INTERRUPTED")
    assert items["i7"] == ("succeeded", None)
    finished = p.db.execute("SELECT finished_at FROM batch WHERE id='b-cancel'").fetchone()[0]
    assert finished
