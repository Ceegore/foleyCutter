"""Recovery und Publish-Journal (P4).

Ein Artefakt-Journal pro Stageschritt macht einen Rename+DB-Commit
crash-sicher. Der Journalpfad ist ``journals/<journal_id>.json`` unter dem
Projektbaum. Der Controller schreibt ein ``prepared``-Journal **vor** dem
Rename, ergaenzt ``staged_verified`` nach Hash-Pruefung, ruft
``os.replace``/Publish durch ``rendering.persist_render_artifact`` selbst
aus (dieses Modul schreibt nur Journal und Buchfuehrung), dann
``published``, dann ``db_committed``, zuletzt ``cleaned``.

Bei Crash zwischen Rename und DB-Commit:

* Journal lesen,
* Bytes/Hashes/Attempt/Owner/Recipe pruefen,
* wurde der Attempt bereits storniert/abgeloest, wird die Pending-Directory
  NICHT adoptiert (weder geloescht noch umgeschrieben; nur quarantaeniert),
* ansonsten bleibt der Job ``interrupted`` und die naechste Analyse-/Render-
  Stufe laeuft als frischer Versuch mit neuer ``attempt_uuid``.

``classify_pending`` klassifiziert laufende Jobs nach ``Project.epoch``-
Bump: ``running`` -> ``interrupted``; ``attempts`` werden auf ``interrupted``
gesetzt. Nichts wird automatisch "erfolgreich" gemeldet, nur weil ein
Exitcode 0 war.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from . import store as _store

try:  # optional packaging
    from .lib.contracts import sha256_file as _sha256_file  # type: ignore
except Exception:  # pragma: no cover - fallback
    def _sha256_file(path: Path) -> str:  # type: ignore
        h = hashlib.sha256()
        with Path(path).open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

JOURNAL_LIMIT = 512 * 1024
_JOURNAL_DIR = "journals"

PHASE_PREPARED = "prepared"
PHASE_STAGED = "staged_verified"
PHASE_PUBLISHED = "published"
PHASE_DB = "db_committed"
PHASE_CLEANED = "cleaned"

_VALID_PHASES = {PHASE_PREPARED, PHASE_STAGED, PHASE_PUBLISHED,
                 PHASE_DB, PHASE_CLEANED}
_TOKEN_RE = __import__("re").compile(r"^[0-9a-f]{32}$")


def _clock() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _journal_root(project_root: Path) -> Path:
    root = Path(project_root) / _JOURNAL_DIR
    if not root.is_dir():
        root.mkdir(parents=True, exist_ok=False)
    return root


def _journal_path(project_root: Path, journal_id: str) -> Path:
    if not _TOKEN_RE.match(journal_id):
        raise ValueError("BAD_JOURNAL_ID")
    return _journal_root(project_root) / (journal_id + ".json")


def new_journal_id() -> str:
    return uuid.uuid4().hex


def _atomic_write(path: Path, payload: Mapping[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(data) > JOURNAL_LIMIT:
        raise ValueError("JOURNAL_TOO_LARGE")
    tmp = path.with_name("." + path.name + ".tmp-" + uuid.uuid4().hex)
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _read_json(path: Path) -> dict[str, Any]:
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("JOURNAL_INVALID")
    if st.st_size > JOURNAL_LIMIT or st.st_size == 0:
        raise ValueError("JOURNAL_INVALID")
    raw = path.read_bytes()
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("JOURNAL_INVALID") from exc
    if not isinstance(obj, dict):
        raise ValueError("JOURNAL_INVALID")
    return obj


@dataclass
class JournalEntry:
    journal_id: str
    attempt_uuid: str
    job_id: str
    owner_type: str
    owner_id: str
    recipe_hash: str
    audio_sha: str
    sidecar_sha: str
    staging_dir: str
    final_dir: str
    phase: str
    path: Path

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "journal_id": self.journal_id,
            "attempt_uuid": self.attempt_uuid,
            "job_id": self.job_id,
            "owner_type": self.owner_type,
            "owner_id": self.owner_id,
            "recipe_hash": self.recipe_hash,
            "audio_sha": self.audio_sha,
            "sidecar_sha": self.sidecar_sha,
            "staging_dir": self.staging_dir,
            "final_dir": self.final_dir,
            "phase": self.phase,
            "updated_at": _clock(),
        }


def _new_journal(root: Path, *, attempt_uuid: str, job_id: str,
                 owner_type: str, owner_id: str, recipe_hash: str,
                 staging_dir: str, final_dir: str) -> tuple[str, Path, dict[str, Any]]:
    jid = new_journal_id()
    path = _journal_path(root, jid)
    payload = {
        "schema_version": 1,
        "journal_id": jid,
        "attempt_uuid": attempt_uuid,
        "job_id": job_id,
        "owner_type": owner_type,
        "owner_id": owner_id,
        "recipe_hash": recipe_hash,
        "audio_sha": "",
        "sidecar_sha": "",
        "staging_dir": staging_dir,
        "final_dir": final_dir,
        "phase": PHASE_PREPARED,
        "created_at": _clock(),
        "updated_at": _clock(),
    }
    _atomic_write(path, payload)
    return jid, path, payload


def prepare_publish(root: Path, *, attempt_uuid: str, job_id: str,
                    owner_type: str, owner_id: str, recipe_hash: str,
                    staging_dir: str, final_dir: str) -> tuple[str, Path]:
    """Schreibt das ``prepared``-Journal durable vor dem Rename."""
    jid, path, _ = _new_journal(
        root, attempt_uuid=attempt_uuid, job_id=job_id,
        owner_type=owner_type, owner_id=owner_id, recipe_hash=recipe_hash,
        staging_dir=staging_dir, final_dir=final_dir,
    )
    return jid, path


def mark_staged_verified(path: Path, *, audio_sha: str, sidecar_sha: str) -> None:
    payload = _read_json(path)
    if payload.get("phase") != PHASE_PREPARED:
        raise ValueError("JOURNAL_PHASE")
    for value in (audio_sha, sidecar_sha):
        if not isinstance(value, str) or len(value) != 64:
            raise ValueError("JOURNAL_HASH")
    payload["audio_sha"] = audio_sha
    payload["sidecar_sha"] = sidecar_sha
    payload["phase"] = PHASE_STAGED
    payload["updated_at"] = _clock()
    _atomic_write(path, payload)


def mark_published(path: Path) -> None:
    payload = _read_json(path)
    if payload.get("phase") not in (PHASE_STAGED,):
        raise ValueError("JOURNAL_PHASE")
    payload["phase"] = PHASE_PUBLISHED
    payload["updated_at"] = _clock()
    _atomic_write(path, payload)


def mark_db_committed(path: Path) -> None:
    payload = _read_json(path)
    if payload.get("phase") != PHASE_PUBLISHED:
        raise ValueError("JOURNAL_PHASE")
    payload["phase"] = PHASE_DB
    payload["updated_at"] = _clock()
    _atomic_write(path, payload)


def mark_cleaned(path: Path) -> None:
    payload = _read_json(path)
    if payload.get("phase") not in (PHASE_DB, PHASE_PUBLISHED):
        raise ValueError("JOURNAL_PHASE")
    payload["phase"] = PHASE_CLEANED
    payload["updated_at"] = _clock()
    # Statt Loeschen: Phase bleibt durable; Datei bleibt fuer Audit.
    _atomic_write(path, payload)


def _journal_entries(root: Path) -> Iterable[tuple[Path, dict[str, Any]]]:
    jroot = _journal_root(root)
    try:
        names = sorted(jroot.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    out: list[tuple[Path, dict[str, Any]]] = []
    for path in names:
        if not path.name.endswith(".json"):
            continue
        try:
            payload = _read_json(path)
        except ValueError:
            continue
        if payload.get("phase") not in _VALID_PHASES:
            continue
        if not _TOKEN_RE.match(str(payload.get("journal_id", ""))):
            continue
        out.append((path, payload))
    return out


def _row_attempt(conn: Any, attempt_uuid: str) -> Any:
    return conn.execute(
        "SELECT id, job_id, attempt_no, attempt_uuid, controller_epoch, state, "
        "result_json FROM job_attempt WHERE attempt_uuid=?",
        (attempt_uuid,),
    ).fetchone()


def _row_job(conn: Any, job_id: str) -> Any:
    return conn.execute(
        "SELECT id, stage, state, attempt_no, role, checkpoint_json "
        "FROM job WHERE id=?",
        (job_id,),
    ).fetchone()


def classify_pending(p: Any) -> dict[str, Any]:
    """Klassifiziert Pending-Zustaende und reconciled Journale.

    Idempotent: wiederholter Aufruf liefert identische Ergebnisse, solange
    der Controller-Lauf nicht neue Daten erzeugt. Der Aufrufer ruft diese
    Funktion **nach** dem Projekt-Lock aus ``Project.open`` (also im
    Controller-Thread) auf, bevor Dispatch startet. Die Funktion betrifft
    ausschliesslich Batch-Jobs (``stage='analyze'``) und deren Items;
    fremde Jobs (Render, Export, etc.) bleiben unberuehrt.
    """
    if getattr(p, "_closed", False):
        raise ValueError("STORE_CLOSED")
    conn = p.db
    epoch = int(p.epoch)
    # 1) laufende Jobs/Attempts -> interrupted, sofern sie aus einem
    #    frueheren Lauf stammen. Neue Attempts aus dem aktuellen Lauf haben
    #    ``controller_epoch == epoch``; die Existenz eines Running-Attempts
    #    aus dem aktuellen Lauf ist nur waehrend Dispatch zu beobachten.
    #    Nur Batches dieser Art (Analyse) werden klassifiziert; Render-Jobs
    #    werden von ``batch`` eigenstaendig verwaltet.
    stale_jobs = conn.execute(
        "SELECT id, attempt_no FROM job WHERE state='running' "
        "AND batch_item_id IS NOT NULL AND stage='analyze' "
        "AND project_id=?", (p.id,)
    ).fetchall()
    stale_jobs_list = [{"job_id": r["id"], "attempt_no": int(r["attempt_no"])}
                       for r in stale_jobs]
    stale_attempts = conn.execute(
        "SELECT id FROM job_attempt WHERE state='running' AND controller_epoch<? "
        "AND job_id IN (SELECT id FROM job WHERE project_id=? "
        "AND batch_item_id IS NOT NULL AND stage='analyze')",
        (epoch, p.id),
    ).fetchall()
    stale_attempts_list = [r["id"] for r in stale_attempts]

    interrupted_jobs = 0
    interrupted_attempts = 0

    with p.transaction() as tx:
        if stale_attempts_list:
            tx.execute(
                "UPDATE job_attempt SET state='interrupted', ended_at=? "
                "WHERE state='running' AND controller_epoch<? "
                "AND job_id IN (SELECT id FROM job WHERE project_id=? "
                "AND batch_item_id IS NOT NULL AND stage='analyze')",
                (_clock(), epoch, p.id),
            )
            interrupted_attempts = len(stale_attempts_list)
        if stale_jobs_list:
            tx.execute(
                "UPDATE job SET state='interrupted' WHERE state='running' "
                "AND batch_item_id IS NOT NULL AND stage='analyze' "
                "AND project_id=?", (p.id,)
            )
            interrupted_jobs = len(stale_jobs_list)
        # Batch-Items aus laufendem Batch ebenfalls interrupted markieren,
        # damit UIs nicht dauerhaft "running" zeigen. Neue Dispatch-Runden
        # requeuen sie bei Resume.
        # Nach einem Neustart laeuft kein Worker mehr: jedes Item, das noch
        # "running" traegt, ist unterbrochen, egal in welchem Zustand sein
        # Stapel ist. Frueher wurden nur Items laufender Stapel zurueckgesetzt;
        # ein pausierter Stapel behielt nach Schliessen/Absturz "running"-Items
        # ohne Job dahinter und liess sich dann weder fortsetzen noch
        # abbrechen noch wiederholen.
        tx.execute(
            "UPDATE batch_item SET state='interrupted', error_code='INTERRUPTED' "
            "WHERE state='running' AND batch_id IN "
            "(SELECT id FROM batch WHERE project_id=?)",
            (p.id,),
        )
        # Ein Abbruch, dessen Wartezeit der Absturz ueberholt hat, ist
        # abgeschlossen: es gibt nichts mehr, worauf "cancelling" warten
        # koennte. Ohne dies blieb der Stapel fuer immer in "cancelling".
        tx.execute(
            "UPDATE batch_item SET state='cancelled', error_code='CANCELLED' "
            "WHERE state IN ('queued','running','interrupted') AND batch_id IN "
            "(SELECT id FROM batch WHERE project_id=? AND state='cancelling')",
            (p.id,),
        )
        tx.execute(
            "UPDATE batch SET state='cancelled', finished_at=? "
            "WHERE project_id=? AND state='cancelling'",
            (_clock(), p.id),
        )
        # Batches, die nach einem Crash noch laufen/queued sind, auf
        # ``interrupted`` setzen, damit Resume sie neu plant statt sie als
        # aktiv mit stale Jobs zu belassen.
        tx.execute(
            "UPDATE batch SET state='interrupted' WHERE project_id=? "
            "AND state IN ('running','queued','pausing')",
            (p.id,),
        )

    # 2) Journal-Reconcile.
    adopted: list[str] = []
    quarantined: list[dict[str, Any]] = []
    missing: list[str] = []
    for path, payload in _journal_entries(Path(p.root)):
        phase = payload.get("phase")
        if phase in (PHASE_DB, PHASE_CLEANED):
            # Abgeschlossen; nichts zu tun.
            continue
        attempt_uuid = str(payload.get("attempt_uuid", ""))
        job_id = str(payload.get("job_id", ""))
        try:
            attempt = _row_attempt(conn, attempt_uuid)
        except Exception:
            continue
        if attempt is None:
            # Journal ohne DB-Attempt: selten, aber wir adoptieren nichts.
            quarantined.append({"journal": payload.get("journal_id"),
                                "reason": "ATTEMPT_MISSING"})
            continue
        if attempt["state"] not in ("running", "interrupted"):
            # Bereits storniert/abgeloest: keine Adoption, kein Cleanup.
            quarantined.append({"journal": payload.get("journal_id"),
                                "reason": "ATTEMPT_NOT_ACTIVE",
                                "attempt_state": attempt["state"]})
            continue
        # Hashes: staging_dir wurde ggf. bereits zu final_dir verschoben.
        final_dir = Path(str(payload.get("final_dir", "")))
        staging_dir = Path(str(payload.get("staging_dir", "")))
        audio_sha = path_present = None
        if final_dir.is_dir():
            audio_sha, path_present = _scan_final_dir(final_dir)
        elif staging_dir.is_dir():
            audio_sha, path_present = _scan_final_dir(staging_dir)
        if path_present is None:
            missing.append(str(payload.get("journal_id")))
            continue
        expected_audio = str(payload.get("audio_sha") or "")
        if phase in (PHASE_PREPARED, PHASE_STAGED) and not expected_audio:
            # Rename nie passiert -> nichts zu adoptieren.
            continue
        if audio_sha == expected_audio:
            adopted.append(str(payload.get("journal_id")))
        else:
            quarantined.append({"journal": payload.get("journal_id"),
                                "reason": "HASH_MISMATCH"})

    return {
        "epoch": epoch,
        "interrupted_jobs": interrupted_jobs,
        "interrupted_attempts": interrupted_attempts,
        "adopted_journals": adopted,
        "quarantined": quarantined,
        "missing_artifacts": missing,
    }


def _scan_final_dir(dirpath: Path) -> tuple[Optional[str], Optional[str]]:
    """Liefert (audio_sha, sidecar_present) fuer ``audio.wav``-Paar."""
    candidates = []
    try:
        for child in dirpath.iterdir():
            name = child.name
            if name.lower().endswith(".wav"):
                candidates.append(child)
    except OSError:
        return None, None
    if len(candidates) != 1:
        return None, None
    audio = candidates[0]
    sidecar = audio.with_name(audio.name + ".provenance.json")
    if not sidecar.is_file():
        return _sha256_file(audio), None
    try:
        return _sha256_file(audio), "present"
    except OSError:
        return None, None


def reconcile_after_crash(p: Any) -> dict[str, Any]:
    """Idempotenter Recovery-Einstieg (Project.epoch aus ``p.epoch``)."""
    return classify_pending(p)


def publish_lease_check(conn: Any, attempt_uuid: str, *, stage: str) -> dict[str, Any]:
    """Prueft, ob eine Lease noch aktiv ist (Attempt running + Epoch passt).

    Wird vor jedem Publish-Commit aufgerufen; ein ``stale``-Attempt darf
    keine Daten in die DB schreiben.
    """
    row = conn.execute(
        "SELECT id, job_id, attempt_no, attempt_uuid, controller_epoch, state "
        "FROM job_attempt WHERE attempt_uuid=?",
        (attempt_uuid,),
    ).fetchone()
    if row is None:
        return {"valid": False, "reason": "ATTEMPT_MISSING"}
    if row["state"] != "running":
        return {"valid": False, "reason": "ATTEMPT_NOT_RUNNING",
                "state": row["state"]}
    job = conn.execute(
        "SELECT id, stage, state FROM job WHERE id=?",
        (row["job_id"],),
    ).fetchone()
    if job is None:
        return {"valid": False, "reason": "JOB_MISSING"}
    if job["stage"] != stage:
        return {"valid": False, "reason": "STAGE_MISMATCH"}
    if job["state"] != "running":
        return {"valid": False, "reason": "JOB_NOT_RUNNING"}
    return {"valid": True}


def quarantine_dir(root: Path, path: Path) -> Optional[Path]:
    """Verschiebt ein Verzeichnis in ``scratch/quarantine`` (nicht loeschen)."""
    if not path.exists():
        return None
    target_root = Path(root) / "scratch" / "quarantine"
    target_root.mkdir(parents=True, exist_ok=True)
    target = target_root / (path.name + "-" + uuid.uuid4().hex[:8])
    try:
        os.replace(path, target)
        return target
    except OSError:
        return None


__all__ = [
    "prepare_publish", "mark_staged_verified", "mark_published",
    "mark_db_committed", "mark_cleaned", "classify_pending",
    "reconcile_after_crash", "publish_lease_check", "quarantine_dir",
    "new_journal_id",
    "PHASE_PREPARED", "PHASE_STAGED", "PHASE_PUBLISHED", "PHASE_DB",
    "PHASE_CLEANED",
]
