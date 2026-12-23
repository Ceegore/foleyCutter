"""Projekt-Store: eine SQLite-Datenbank pro Projekt, ein Schreiber.

Der Store ist die einzige Komponente, die die Projekt-Datenbank oeffnet und
schreibt. Er kapselt:

* exklusiven Projekt-Lock (OS-Handle, datei-basiert, kein Verlass auf Lockfile),
* Pfadaufloesung und -validierung (lokal, keine Reparse Points / UNC / Netz),
* SQLite-Verbindung mit ``autocommit=True`` und explizitem ``BEGIN IMMEDIATE``,
* WAL-/SQLite-Runtime-Gate,
* zentrale Transaktion mit Mutation-Receipt (Replay/Konflikt),
* konsistente Online-Backups via SQLite Backup API.

Alle Fehler im fachlichen Pfad werden als :class:`StoreError` (Subklasse von
``ValueError``) gemeldet. ``sqlite3``-Fehler bleiben roh, damit Aufrufer die
Kategorie (Busy, Disk full, Corrupt) erkennen koennen.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import sqlite3
import stat
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional

from .lib.i18n import tr

# ---------------------------------------------------------------------------
# Konstanten und Vertragswerte
# ---------------------------------------------------------------------------

SCHEMA_VERSION = 1
CLOCK = lambda: datetime.now(timezone.utc).isoformat(timespec="microseconds")  # noqa: E731
RECEIPT_LIMIT = 256 * 1024
BUSY_TIMEOUT_MS = 5000
LOCK_NAME = "project.lock"
DB_NAME = "project.sqlite3"
META_NAME = "project.json"

# SQLite-Version mit dokumentiertem WAL-Reset-Fix (>= 3.51.3) oder bekannten
# gepflegten Backports. Wir verlangen mindestens 3.51.3; auch 3.50.7+ und
# 3.44.6+ gelten als gepatcht. Die Pruefung erfolgt ueber tuple-Vergleich.
MIN_SQLITE = (3, 51, 3)

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,200}$")
_METHOD_RE = re.compile(r"^[a-z][a-z0-9_.]{1,63}$")

# Windows: FILE_ATTRIBUTE_REPARSE_POINT
_IS_WINDOWS = os.name == "nt"


# ---------------------------------------------------------------------------
# Fehlertypen
# ---------------------------------------------------------------------------

class StoreError(ValueError):
    """Fachlicher Fehler im Projekt-Store.

    ``code`` ist ein stabiler Code fuer IPC/CLI; ``details`` ist optionales,
    kleines Zusatzobjekt ohne private Pfade.
    """

    def __init__(self, code: str, message: str = "", **details: Any) -> None:
        super().__init__(message or code)
        self.code = code
        self.details = details

    def __repr__(self) -> str:
        return f"StoreError({self.code!r}, {str(self)!r})"


# ---------------------------------------------------------------------------
# Pfad-Hilfen
# ---------------------------------------------------------------------------

def _is_reparse(path: str) -> bool:
    """Prueft einen Pfad auf Reparse/Symlink ohne ihn zu oeffnen.

    Fehlende Pfade werden nicht als Reparse gewertet (Aufrufer prueft Existenz).
    """
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    if _IS_WINDOWS:
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
            return True
    return False


def _within(root: str, child: str) -> bool:
    """``child`` liegt unter ``root`` (case-insensitiv auf Windows)."""
    root_n = os.path.normcase(os.path.abspath(root))
    child_n = os.path.normcase(os.path.abspath(child))
    if child_n == root_n:
        return True
    return child_n.startswith(root_n + os.sep)


def _canonical_local_root(root: Path) -> tuple[Path, str]:
    """Validiert ein Projekt-Wurzelverzeichnis und liefert absolute Aufloesung.

    Regeln:
      * abs. Pfad, existierend, Verzeichnis,
      * kein UNC-Praefix (``\\\\server\\share``),
      * keine Reparse Points in irgendeinem Vorfahren (auch im Root selbst),
      * keine ADS-Komponente (``:`` in einer Pfadkomponente ausser Laufwerk).
    """
    if not isinstance(root, Path):
        raise StoreError("BAD_ROOT", tr("root muss ein Path sein", "root must be a Path"))
    try:
        raw = str(root)
    except Exception as exc:
        raise StoreError("BAD_ROOT", tr("root unlesbar",
                                        "The project path cannot be read")) from exc
    if not raw or "\x00" in raw:
        raise StoreError("BAD_ROOT", tr("root leer oder enthaelt NUL",
                                        "The project path is empty or contains a NUL character"))
    if raw.startswith("\\\\") or raw.startswith("//"):
        raise StoreError("UNC_NOT_SUPPORTED", tr("UNC-Pfade werden nicht unterstuetzt",
                                                 "Network (UNC) paths are not supported"))
    if not os.path.isabs(raw):
        raise StoreError("BAD_ROOT", tr("root muss absolut sein",
                                        "The project path must be absolute"))
    # ADS: zweiter ':' in einer Komponente nach dem Laufwerksbuchstaben.
    stripped = raw[2:] if _IS_WINDOWS and len(raw) >= 2 and raw[1] == ":" else raw
    if ":" in stripped:
        raise StoreError("ADS_NOT_SUPPORTED", tr("Alternate Data Streams nicht unterstuetzt",
                                                 "Alternate data streams are not supported"))
    if not os.path.isdir(raw):
        raise StoreError("ROOT_MISSING", tr("root existiert nicht oder ist kein Verzeichnis",
                                            "The project path does not exist or is not a "
                                            "folder"))
    # Alle Vorfahren inkl. Root pruefen (Reparse/Junction ablehnen).
    parts: list[str] = []
    p = Path(os.path.abspath(raw))
    for parent in reversed(p.parents):
        parts.append(str(parent))
    for cand in parts:
        if cand and _is_reparse(cand):
            raise StoreError("REPARSE_NOT_SUPPORTED", tr("Reparse Point im Pfad",
                                                         "The path contains a link or junction"))
    if _is_reparse(str(p)):
        raise StoreError("REPARSE_NOT_SUPPORTED", tr("Projektroot ist ein Reparse Point",
                                                     "The project folder is a link or junction"))
    canonical = Path(os.path.realpath(raw))
    return canonical, os.path.normcase(str(canonical))


def _ensure_subdirs(root: Path) -> None:
    for name in ("sources", "artifacts", "cache/peaks", "scratch",
                 "journals", "backups", "logs"):
        d = root / name
        if not d.exists():
            d.mkdir(parents=True)
        if _is_reparse(str(d)):
            raise StoreError("REPARSE_NOT_SUPPORTED", tr(f"Verzeichnis {name} ist Reparse",
                                                         f"Folder {name} is a link or junction"))


# ---------------------------------------------------------------------------
# SQLite-Gate
# ---------------------------------------------------------------------------

def sqlite_wal_fixed(version: str) -> bool:
    """Prueft, ob eine SQLite-Versionszeichenkette den WAL-Reset-Fix enthaelt.

    Gepatcht ab 3.51.3 sowie die Backports 3.50.7+ und 3.44.6+. Malformed
    Versionen (nicht ``x.y.z``) liefern ``False``.
    """
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return False
    parts = tuple(int(p) for p in version.split("."))
    return (
        parts >= MIN_SQLITE
        or (parts[0:2] == (3, 44) and parts[2] >= 6)
        or (parts[0:2] == (3, 50) and parts[2] >= 7)
    )


def _check_sqlite_runtime(conn: sqlite3.Connection) -> None:
    runtime = conn.execute("SELECT sqlite_version()").fetchone()[0]
    # 3.51.3+ ist gepatcht. 3.44.x>=6 und 3.50.x>=7 sind Backports.
    if not sqlite_wal_fixed(runtime):
        raise StoreError("SQLITE_TOO_OLD", tr(f"SQLite {runtime} nicht unterstuetzt",
                                              f"SQLite {runtime} is not supported"))
    # 64-bit-Integritaet pruefen; kein stiller Wechsel der Wordbreite.
    hi = conn.execute("SELECT 9223372036854775807").fetchone()[0]
    if hi != 2**63 - 1:
        raise StoreError("SQLITE_INTEGRITY", tr("SQLite verliert 64-bit-Integer",
                                                "SQLite loses 64-bit integers"))


# ---------------------------------------------------------------------------
# Lock
# ---------------------------------------------------------------------------

@dataclass
class _Lock:
    handle: Any
    path: Path

    def release(self) -> None:
        if self.handle is None:
            return
        try:
            self.handle.close()
        finally:
            self.handle = None


def _acquire_lock(root: Path) -> _Lock:
    """Exklusiver OS-Lock auf ``root/project.lock``.

    Auf Windows verwenden wir ``msvcrt.locking``, auf POSIX ``fcntl.flock``.
    Die Lockdatei wird nur beim ersten Anlegen erzeugt; Inhalt ist irrelevant
    (Lock wirkt nur bei offenem Handle). Aufrufer schliesst spaeter.
    """
    path = root / LOCK_NAME
    if _is_reparse(str(path)):
        raise StoreError("REPARSE_NOT_SUPPORTED", tr("Lockdatei ist Reparse",
                                                     "The lock file is a link"))
    flags = os.O_RDWR | os.O_CREAT
    fd = os.open(path, flags, 0o600)
    fh = os.fdopen(fd, "r+b", closefd=True)
    try:
        if _IS_WINDOWS:
            import msvcrt
            # non-blocking versuchen, damit Fehler schnell sichtbar sind.
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                fh.close()
                raise StoreError("PROJECT_LOCKED", tr("Projekt ist bereits geoeffnet",
                                                      "The project is already open")) from exc
        else:
            import fcntl
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                fh.close()
                raise StoreError("PROJECT_LOCKED", tr("Projekt ist bereits geoeffnet",
                                                      "The project is already open")) from exc
    except Exception:
        if not fh.closed:
            fh.close()
        raise
    return _Lock(handle=fh, path=path)


# ---------------------------------------------------------------------------
# Kanonisierung fuer Receipts
# ---------------------------------------------------------------------------

def _canonical(obj: Any) -> str:
    """Stabiles JSON fuer Receipt-Hashes.

    Nur JSON-taugliche Typen; ``float`` wird auf ``repr`` normalisiert und auf
    Endlichkeit geprueft. ``bool`` ist nicht ``int``. Rekursivitaet wird
    begrenzt.
    """
    stack: list[tuple[Any, int]] = [(obj, 0)]

    def _check(v: Any, depth: int) -> None:
        if depth > 128:
            raise StoreError("PAYLOAD_DEPTH", tr("Payload zu tief verschachtelt",
                                                 "The data is nested too deeply"))
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return
        if isinstance(v, int):
            if abs(v) > 2**63 - 1:
                raise StoreError("PAYLOAD_INT_RANGE", tr("Integer ausserhalb 64-bit",
                                                         "Integer outside the 64-bit range"))
            return
        if isinstance(v, float):
            if not math.isfinite(v):
                raise StoreError("PAYLOAD_NON_FINITE", tr("NaN/Inf nicht erlaubt",
                                                          "NaN/Inf not allowed"))
            return
        if isinstance(v, list):
            for item in v:
                stack.append((item, depth + 1))
            return
        if isinstance(v, dict):
            for key, value in v.items():
                if not isinstance(key, str):
                    raise StoreError("PAYLOAD_KEY", tr("Schluessel muss str sein",
                                                       "Key must be a string"))
                stack.append((value, depth + 1))
            return
        raise StoreError("PAYLOAD_TYPE", tr(f"Typ {type(v).__name__} nicht erlaubt",
                                            f"Type {type(v).__name__} not allowed"))

    while stack:
        item, d = stack.pop()
        _check(item, d)
    try:
        raw = json.dumps(
            obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise StoreError("PAYLOAD_JSON", tr("Payload nicht serialisierbar",
                                            "The data cannot be serialized")) from exc
    raw.encode("utf-8")
    return raw


def _payload_hash(method: str, project_id: str, params: Mapping[str, Any]) -> str:
    import hashlib
    canonical = _canonical({"method": method, "project": project_id, "params": dict(params)})
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Projekt
# ---------------------------------------------------------------------------

class Project:
    """Ein geoeffnetes Projekt (Wurzel + DB + Lock)."""

    def __init__(self, root: Path, db: sqlite3.Connection, lock: _Lock,
                 project_id: str, epoch: int) -> None:
        self._root = root
        self._db = db
        self._lock = lock
        self._id = project_id
        self._epoch = epoch
        self._closed = False

    # -- Properties -------------------------------------------------------

    @property
    def root(self) -> Path:
        return self._root

    @property
    def db(self) -> sqlite3.Connection:
        if self._closed:
            raise StoreError("CLOSED", tr("Projekt ist geschlossen", "The project is closed"))
        return self._db

    @property
    def id(self) -> str:
        return self._id

    @property
    def epoch(self) -> int:
        return self._epoch

    # -- Lifecycle --------------------------------------------------------

    @classmethod
    def create(cls, root: Path, *, name: str = "Projekt") -> "Project":
        canonical, _key = _canonical_local_root(root)
        _ensure_subdirs(canonical)
        db_path = canonical / DB_NAME
        if db_path.exists():
            raise StoreError("PROJECT_EXISTS", tr("Projekt existiert bereits",
                                                  "The project already exists"))
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise StoreError("BAD_NAME", tr("Projektname ungueltig", "Invalid project name"))
        lock = _acquire_lock(canonical)
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = _open_db(db_path)
            _run_migrations(conn)
            project_id = str(uuid.uuid4())
            now = CLOCK()
            _write_tx(conn, lambda c: c.execute(
                "INSERT INTO project(id,schema_version,name,created_at) VALUES(?,?,?,?)",
                (project_id, SCHEMA_VERSION, name, now),
            ))
            _write_meta(canonical, project_id, now)
            epoch = 1
            _set_epoch(conn, epoch)
            _checkpoint_and_close_prepare(conn)
            return cls(canonical, conn, lock, project_id, epoch)
        except Exception:
            if conn is not None:
                with contextlib.suppress(Exception):
                    conn.close()
            lock.release()
            # Nur Dateien entfernen, die wir selbst in dieser Aktion erzeugt
            # haben (kein rm -rf auf Nutzerverzeichnis).
            with contextlib.suppress(OSError):
                db_path.unlink()
            for suffix in ("-wal", "-shm"):
                with contextlib.suppress(OSError):
                    (canonical / (DB_NAME + suffix)).unlink()
            with contextlib.suppress(OSError):
                (canonical / META_NAME).unlink()
            raise

    @classmethod
    def open(cls, root: Path) -> "Project":
        canonical, _key = _canonical_local_root(root)
        db_path = canonical / DB_NAME
        meta_path = canonical / META_NAME
        if not db_path.is_file():
            raise StoreError("PROJECT_MISSING", tr("project.sqlite3 fehlt",
                                                   "project.sqlite3 is missing"))
        if not meta_path.is_file():
            raise StoreError("PROJECT_MISSING", tr("project.json fehlt", "project.json is missing"))
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StoreError("PROJECT_META_INVALID", tr("project.json unlesbar",
                                                        "project.json cannot be read")) from exc
        if not isinstance(meta, dict):
            raise StoreError("PROJECT_META_INVALID", tr("project.json kein Objekt",
                                                        "project.json is not an object"))
        project_id = meta.get("id")
        if not isinstance(project_id, str) or not _UUID_RE.match(project_id):
            raise StoreError("PROJECT_META_INVALID", tr("Projekt-ID ungueltig",
                                                        "Invalid project ID"))
        if _is_reparse(str(db_path)):
            raise StoreError("REPARSE_NOT_SUPPORTED", tr("DB-Datei ist Reparse",
                                                         "The database file is a link"))
        if _is_reparse(str(meta_path)):
            raise StoreError("REPARSE_NOT_SUPPORTED", tr("Metadatei ist Reparse",
                                                         "The metadata file is a link"))
        lock = _acquire_lock(canonical)
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = _open_db(db_path)
            _run_migrations(conn)
            row = conn.execute("SELECT id,name FROM project").fetchone()
            if row is None or row["id"] != project_id:
                raise StoreError("PROJECT_META_MISMATCH", tr("Meta und DB widersprechen sich",
                                                             "The metadata and the database do "
                                                             "not match"))
            if _scalar(conn, "PRAGMA user_version") != SCHEMA_VERSION:
                raise StoreError("SCHEMA_MISMATCH", tr("Schema-Version passt nicht",
                                                       "The schema version does not match"))
            epoch = _bump_epoch(conn)
            _checkpoint_and_close_prepare(conn)
            return cls(canonical, conn, lock, project_id, epoch)
        except Exception:
            if conn is not None:
                with contextlib.suppress(Exception):
                    conn.close()
            lock.release()
            raise

    def backup(self, dest: Path) -> Path:
        """Konsistente Online-Backup-Kopie in einen neuen Ordner.

        Nutzt die SQLite Backup-API; Ziel muss nicht existieren. Kein
        Ueberschreiben bestehender Verzeichnisse. Die erzeugte Backup-DB ist
        im Rollback-Journal-Modus (``DELETE``) und ohne offene Handles, damit
        sie sofort portable/loeschbar ist.
        """
        if self._closed:
            raise StoreError("CLOSED", tr("Projekt ist geschlossen", "The project is closed"))
        dest = Path(dest)
        if dest.exists():
            raise StoreError("BACKUP_EXISTS", tr("Ziel existiert bereits",
                                                 "The target already exists"))
        if not dest.is_absolute():
            raise StoreError("BAD_BACKUP_PATH", tr("Backup-Ziel muss absolut sein",
                                                   "The backup path must be absolute"))
        parent_real = os.path.realpath(str(dest.parent))
        if _within(str(self._root), parent_real):
            raise StoreError("BACKUP_INSIDE_PROJECT", tr("Backup nicht im Projekt",
                                                         "The backup must not be inside the "
                                                         "project"))
        dest.mkdir(parents=True)
        if _is_reparse(str(dest)):
            raise StoreError("REPARSE_NOT_SUPPORTED", tr("Backup-Ziel ist Reparse",
                                                         "The backup target is a link or "
                                                         "junction"))
        target_db = dest / DB_NAME
        dconn = sqlite3.connect(str(target_db), isolation_level=None)
        try:
            self._db.backup(dconn)
            dconn.execute("PRAGMA journal_mode=DELETE")
            dconn.execute("PRAGMA synchronous=FULL")
            ok = dconn.execute("PRAGMA integrity_check").fetchone()
            if not ok or ok[0] != "ok":
                raise StoreError("BACKUP_CORRUPT", tr("Backup-Integritaet fehlgeschlagen",
                                                      "The backup failed its integrity check"))
            fk = dconn.execute("PRAGMA foreign_key_check").fetchall()
            if fk:
                raise StoreError("BACKUP_FK", tr("Backup verletzt Fremdschluessel",
                                                 "The backup violates foreign keys"))
        finally:
            # Handle schliessen noch bevor der Aufrufer die Datei kopiert,
            # verschiebt oder loescht (Windows haelt sonst eine Sperre).
            with contextlib.suppress(Exception):
                dconn.close()
        with contextlib.suppress(OSError):
            (dest / "project.json").write_bytes(
                (self._root / META_NAME).read_bytes()
            )
        return dest

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        conn = self._db
        try:
            with contextlib.suppress(Exception):
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            with contextlib.suppress(Exception):
                conn.close()
            self._lock.release()

    # -- Transaktionen ----------------------------------------------------

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Explizite Transaktion (BEGIN IMMEDIATE / COMMIT / ROLLBACK).

        Nur DB-Operationen; kein IO/FFmpeg im Block. Verschachtelte Aufrufe
        werden abgelehnt (klare Fehlermeldung statt Datenverlust).
        """
        if self._closed:
            raise StoreError("CLOSED", tr("Projekt ist geschlossen", "The project is closed"))
        conn = self._db
        if conn.in_transaction:
            raise StoreError("NESTED_TRANSACTION", tr("Transaktion bereits aktiv",
                                                      "A transaction is already active"))
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            raise

    def mutate(self, method: str, token: str, params: Mapping[str, Any],
               fn: Callable[[], Mapping[str, Any]]) -> dict[str, Any]:
        """Genau-einmal-Mutation mit persistiertem Receipt.

        ``fn`` fuehrt DB-Schreibvorgaenge im selben ``self.db`` aus und
        liefert ein JSON-taugliches Ergebnis. Receipt (Hash + Ergebnis) wird
        in derselben Transaktion wie die Wirkung persistiert. Replay mit
        identischem Token/Hash liefert das gespeicherte Ergebnis; gleicher
        Token mit anderem Payload -> ``RECEIPT_CONFLICT``.

        ``fn`` wird nicht aufgerufen, wenn ein Receipt existiert. Der Aufruf
        erfolgt innerhalb ``BEGIN IMMEDIATE``; in ``fn`` darf keine eigene
        Transaktion gestartet werden.
        """
        if self._closed:
            raise StoreError("CLOSED", tr("Projekt ist geschlossen", "The project is closed"))
        if not isinstance(method, str) or not _METHOD_RE.match(method):
            raise StoreError("BAD_METHOD", tr("method ungueltig", "method is invalid"))
        if not isinstance(token, str) or not _TOKEN_RE.match(token):
            raise StoreError("BAD_TOKEN", tr("mutation_token ungueltig",
                                             "mutation_token is invalid"))
        if not isinstance(params, Mapping):
            raise StoreError("BAD_PARAMS", tr("params muss Mapping sein",
                                              "params must be a mapping"))
        if not callable(fn):
            raise StoreError("BAD_CALLBACK", tr("fn nicht aufrufbar", "fn is not callable"))
        payload_params = dict(params)
        digest = _payload_hash(method, self._id, payload_params)

        with self.transaction() as conn:
            row = conn.execute(
                "SELECT method,payload_hash,response_json FROM mutation_receipt "
                "WHERE project_id=? AND token=?",
                (self._id, token),
            ).fetchone()
            if row is not None:
                if row["method"] != method or row["payload_hash"] != digest:
                    raise StoreError("RECEIPT_CONFLICT",
                                     tr("Token bereits mit anderem Payload verwendet",
                                        "Token was already used with different data"))
                try:
                    return json.loads(row["response_json"])
                except ValueError as exc:
                    raise StoreError("RECEIPT_CORRUPT", tr("Receipt unlesbar",
                                                           "Receipt cannot be read")) from exc
            result = fn()
            if not isinstance(result, Mapping):
                raise StoreError("BAD_RECEIPT", tr("fn lieferte kein Mapping",
                                                   "fn did not return a mapping"))
            # Rekursiv JSON-tauglich machen und Groesse begrenzen.
            try:
                raw = json.dumps(dict(result), ensure_ascii=False,
                                 allow_nan=False, separators=(",", ":"))
            except (TypeError, ValueError) as exc:
                raise StoreError("BAD_RECEIPT", tr("Ergebnis nicht JSON-tauglich",
                                                   "The result cannot be written as JSON")) from exc
            if len(raw.encode("utf-8")) > RECEIPT_LIMIT:
                raise StoreError("RECEIPT_LIMIT", tr("Ergebnis zu gross fuer Receipt",
                                                     "The result is too large for a receipt"))
            conn.execute(
                "INSERT INTO mutation_receipt(project_id,token,method,payload_hash,"
                "response_json,created_at) VALUES(?,?,?,?,?,?)",
                (self._id, token, method, digest, raw, CLOCK()),
            )
            return json.loads(raw)


# ---------------------------------------------------------------------------
# DB-Aufbau
# ---------------------------------------------------------------------------

class _ConnProxy:
    """Duenne Huelle um ``sqlite3.Connection``, damit Tests die Runtime-Version
    faken koennen (das C-Objekt erlaubt kein Attribut-Patching).

    Produktionspfad nutzt immer die echte Connection.
    """

    def __init__(self, real: sqlite3.Connection) -> None:
        self._real = real

    def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
        return self._real.execute(sql, *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


def _open_db(path: Path) -> sqlite3.Connection:
    uri = path.as_uri() + "?mode=rwc"
    conn = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000)
    conn.row_factory = sqlite3.Row
    try:
        _check_sqlite_runtime(conn)
        # PRAGMAs ausserhalb einer Transaktion (autocommit-Modus).
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA trusted_schema=OFF")
    except BaseException:
        with contextlib.suppress(Exception):
            conn.close()
        raise
    return conn


def _run_migrations(conn: sqlite3.Connection) -> None:
    current = _scalar(conn, "PRAGMA user_version") or 0
    if current == 0:
        _write_tx(conn, lambda c: _apply_script(c, "001.sql"))
        _write_tx(conn, lambda c: c.execute(f"PRAGMA user_version={SCHEMA_VERSION}"))
    elif current != SCHEMA_VERSION:
        raise StoreError("SCHEMA_MISMATCH", tr(f"DB-Version {current} != {SCHEMA_VERSION}",
                                               f"Database version {current} != {SCHEMA_VERSION}"))
    # Additive Requests-Spalten ausserhalb der user_version-Achse, idempotent
    # und in eigener Transaktion. Bestandsdaten bleiben unveraendert; neue
    # DBs erhalten die Spalten direkt nach 001.
    _apply_requests_additive(conn)


def _apply_requests_additive(conn: sqlite3.Connection) -> None:
    """Idempotente additive Migration ``requests.sql`` (keine user_version)."""
    pending: list[str] = []
    specs = (
        ("request", "mapping_rule", "TEXT"),
        ("request", "input_json", "TEXT"),
        ("request", "input_hash", "TEXT"),
        ("request", "source_names_json", "TEXT"),
        ("request", "scope", "TEXT"),
        ("assignment", "request_generation", "INTEGER"),
        # Von requests.py genutzt (automatische Zuordnung, Auftrag eines Clips).
        ("assignment", "mapping_rule", "TEXT"),
        ("candidate", "request_key", "TEXT"),
    )
    for table, column, sqltype in specs:
        if not _has_column(conn, table, column):
            pending.append(f"ALTER TABLE {table} ADD COLUMN {column} {sqltype}")
    if not pending:
        return

    def _apply(c: sqlite3.Connection) -> None:
        for stmt in pending:
            c.execute(stmt)

    _write_tx(conn, _apply)


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    for row in conn.execute(f"PRAGMA table_info({table})").fetchall():
        name = row[1] if not hasattr(row, "keys") else row["name"]
        if name == column:
            return True
    return False


def _apply_script(conn: sqlite3.Connection, name: str) -> None:
    here = Path(__file__).resolve().parent / "migrations" / name
    script = here.read_text(encoding="utf-8")
    # executescript wuerde eine implizite Transaktion eroeffnen. Stattdessen
    # Anweisungen einzeln ausfuehren, damit unsere BEGIN IMMEDIATE gilt.
    for stmt in _split_sql(script):
        conn.execute(stmt)


def _split_sql(script: str) -> list[str]:
    # Minimaler Trenner; Migrationsdateien enthalten keine ``;`` in Strings.
    out: list[str] = []
    buf: list[str] = []
    for line in script.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip()
            stmt = stmt.removesuffix(";")
            if stmt:
                out.append(stmt)
            buf = []
    if any(l.strip() for l in buf):
        raise StoreError("MIGRATION_SYNTAX", tr("Unvollstaendiges SQL in der Migration",
                                                "Unterminated SQL in migration"))
    return out


def _scalar(conn: sqlite3.Connection, sql: str) -> Any:
    row = conn.execute(sql).fetchone()
    return row[0] if row is not None else None


def _write_tx(conn: sqlite3.Connection, fn: Callable[[sqlite3.Connection], Any]) -> None:
    if conn.in_transaction:
        raise StoreError("NESTED_TRANSACTION", tr("Transaktion bereits aktiv",
                                                  "A transaction is already active"))
    conn.execute("BEGIN IMMEDIATE")
    try:
        fn(conn)
        conn.execute("COMMIT")
    except BaseException:
        with contextlib.suppress(sqlite3.Error):
            if conn.in_transaction:
                conn.execute("ROLLBACK")
        raise


def _write_meta(root: Path, project_id: str, created_at: str) -> None:
    meta = {
        "schema_version": SCHEMA_VERSION,
        "id": project_id,
        "created_at": created_at,
    }
    target = root / META_NAME
    fd, tmp = tempfile.mkstemp(prefix=".project-json-", dir=str(root))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _set_epoch(conn: sqlite3.Connection, epoch: int) -> None:
    _write_tx(conn, lambda c: c.execute(
        "INSERT INTO project_state(key,value) VALUES('epoch',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(epoch),),
    ))


def _bump_epoch(conn: sqlite3.Connection) -> int:
    out: dict[str, int] = {}

    def _apply(c: sqlite3.Connection) -> None:
        row = c.execute("SELECT value FROM project_state WHERE key='epoch'").fetchone()
        try:
            current = int(row["value"]) if row else 0
        except (TypeError, ValueError) as exc:
            raise StoreError("EPOCH_CORRUPT", tr("epoch unlesbar", "epoch cannot be read")) from exc
        if current < 0 or current >= 2**63 - 1:
            raise StoreError("EPOCH_RANGE", tr("epoch ausserhalb Bereich", "epoch is out of range"))
        new_value = current + 1
        c.execute("INSERT INTO project_state(key,value) VALUES('epoch',?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (str(new_value),))
        out["epoch"] = new_value

    _write_tx(conn, _apply)
    return out["epoch"]


def _checkpoint_and_close_prepare(conn: sqlite3.Connection) -> None:
    with contextlib.suppress(sqlite3.Error):
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")


# ---------------------------------------------------------------------------
# Test-Hilfen (kein Produktionspfad)
# ---------------------------------------------------------------------------

def _create_in_temp(base: Path, name: str = "proj") -> Project:
    root = base / name
    root.mkdir()
    return Project.create(root, name=name)


__all__ = [
    "Project", "StoreError", "SCHEMA_VERSION", "DB_NAME", "META_NAME",
    "LOCK_NAME", "RECEIPT_LIMIT", "sqlite_wal_fixed",
]
