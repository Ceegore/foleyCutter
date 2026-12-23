"""Import-Pipeline (P1b/P2a) fuer Foley Sound Studio.

Dieses Modul kapselt:

* ``import.preview``: reine Dateisystem-/Probe-Vorschau, keine DB-Schreibvorgaenge.
* ``import.commit``: verifizierter Stream-Copy bzw. Referenz, nativem Decode
  ueber :func:`foley_engine.lib.media.decode`, Persistenz von
  ``source``, ``source_alias``, ``track``, ``artifact``, ``assignment``.
* ``tracks.list``: paginierte Liste persistierter Assignment-Tracks fuer Reopen.

Der Import ist idempotent gegenueber gleichen Bytes (Quell-SHA) innerhalb
eines Projekts. Neue Beobachtungen desselben Bytes erzeugen einen Alias, aber
keine zweite ``source``-Zeile. Fehler pro Datei (``errors[i].code``) sind
stabil und klein; private Pfade werden nie in Antworten ausgegeben. Jede Datei
laeuft in einem eigenen SAVEPOINT: schlaegt sie fehl, bleiben weder Zeilen noch
Ordner von ihr zurueck, und die uebrigen Dateien werden trotzdem gespeichert.

Der Datei-Worker ist als ``decode_one`` exportiert (ohne DB-Beruehrung);
``import_one`` ist der synchronisierende Wrapper, den P2 nutzt.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from jsonschema import ValidationError

from . import store as _store
from .lib import media as _media
from .lib.publication import regular as _regular


# ---------------------------------------------------------------------------
# Vertrags-Konstanten
# ---------------------------------------------------------------------------

SCHEMA_SECONDS_LIMIT = 60 * 60                 # laengste Quelle (Analyse streamt)
SIZE_LIMIT_BYTES = 16 * 1024 * 1024 * 1024     # 16 GiB harte Copy-/Ref-Grenze
PROBE_SIZE_LIMIT = SIZE_LIMIT_BYTES
MAX_FILES_PER_COMMIT = 500
PAGE_FILE_LIMIT_MAX = 32
PAGE_OFFSET_MAX = MAX_FILES_PER_COMMIT - 1
MAX_DEPTH = 16
NAME_MAX = 255
EXT_SUPPORTED = frozenset(_media.SUPPORTED_EXTENSIONS)  # Quelle: lib/media.FORMATS

MAX_STREAMS_REPORTED = 64
MAX_ERRORS_REPORTED = 500                      # Vertragsgrenze der Antwort

CP_MODES = frozenset(("copy", "reference"))

_ENUM_COPY_MODE = "copy"
_WINDOWS_RESERVED = re.compile(
    r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?$", re.I
)

# Statuscodes aus dem Medienmodul, die als eindeutiger Fehler weitergegeben
# werden duerfen. Nur ein kleiner Satz bleibt stabil, der Rest wird als
# ``MEDIA_ERROR`` gemappt, um versehentliche Detail-Leaks zu vermeiden.
_STABLE_MEDIA_CODES = frozenset({
    "NO_AUDIO",
    "SOURCE_MISSING",
    "SOURCE_CHANGED",
    "SOURCE_EMPTY",
    "DECODE_FAILED",
    "DECODE_LIMIT",
    "DECODE_EMPTY",
    "DECODE_CODEC_MISMATCH",
    "DECODE_FORMAT_MISMATCH",
    "DECODE_FILE_LIMIT",
    "UNSUPPORTED_SOURCE_FORMAT",
    "STREAM_UNSUPPORTED",
    "AMBIGUOUS_AUDIO_STREAM",
    "PROBE_JSON",
    "PROBE_BYTES_LIMIT",
    "REFERENCE_FILE_LIMIT",
    "REFERENCE_PCM_LIMIT",
    "REFERENCE_DURATION_OR_SIGNAL_LIMIT",
    "EXPECTED_PCM_TRACK",
    "TOOL_FAILED",
    "TOOL_STDERR_LIMIT",
    "TOOL_MISSING",
    "FFMPEG_VERSION",
    "DECODE_TIMEOUT",
    "TOOL_TIMEOUT",
    "SCHEMA_MISSING",
    "SIDECAR_INVALID",
    "SIDECAR_JSON",
})


@dataclass
class _PreparedFile:
    """Ergebnis der Pre-Checks ohne DB/Bytes-Enumerierung (Preview-Stadium)."""
    absolute: Path
    basename: str
    size_bytes: int
    suffix: str


# ---------------------------------------------------------------------------
# Hilfen
# ---------------------------------------------------------------------------

_CLOCK = lambda: datetime.now(timezone.utc).isoformat(timespec="microseconds")  # noqa: E731


def _uid() -> str:
    return str(uuid.uuid4())


def _is_windows_reserved(name: str) -> bool:
    if not name:
        return True
    if name in (".", ".."):
        return True
    base = name.split(".")[0] if "." in name else name
    return bool(_WINDOWS_RESERVED.match(name) or _WINDOWS_RESERVED.match(base))


def _check_basename(name: str) -> None:
    if not isinstance(name, str) or not name or len(name) > NAME_MAX:
        raise ValueError("BAD_BASENAME")
    if name in (".", ".."):
        raise ValueError("BAD_BASENAME")
    if any(c in name for c in "/\\:<>\"|?*"):
        raise ValueError("BAD_BASENAME")
    if name.endswith((".", " ")):
        raise ValueError("BAD_BASENAME")
    if any(ord(c) < 32 for c in name):
        raise ValueError("BAD_BASENAME")
    if _is_windows_reserved(name):
        raise ValueError("BAD_BASENAME")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _file_attributes(st: os.stat_result) -> int:
    return int(getattr(st, "st_file_attributes", 0))


def _is_reparse_stat(st: os.stat_result) -> bool:
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(_file_attributes(st) & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def _identity_key(st: os.stat_result) -> tuple[int, int, int]:
    """Stabile Identitaet einer regulaeren Datei fuer Change-Erkennung.

    ``st_mtime_ns`` ist die einzige zwischen ``os.fstat`` und ``Path.lstat``
    konsistente Zeitangabe unter Windows (``st_ctime_ns`` bedeutet je nach
    API ``ctime`` vs. ``creation_time``; auf Windows liefert
    ``os.fstat`` denselben Wert wie ``os.stat``, aber ``Path.lstat`` baut auf
    ``os.stat`` und kann bei Reparse/OPEN_REPARSE abweichen). Wir nutzen
    ``(st_dev, st_ino, st_size, st_mtime_ns)`` und pruefen die Identitaet
    ueber Handle- und Pfad-Stat hinweg, ohne dass ``st_ctime_ns`` in die
    Bedingung eingeht.
    """
    return (int(st.st_dev), int(st.st_ino), int(st.st_size), int(st.st_mtime_ns))


def _lexical_absolute(path: Any) -> str:
    """Rein lexikalische Pfadpruefung ohne Dateisystem-Zugriff.

    Lehnt relative Pfade, UNC, ADS, NUL und ``..``-Segmente ab. Gibt den
    absoluten Pfad unveraendert (ohne ``realpath``) zurueck.
    """
    if not isinstance(path, (str, os.PathLike)):
        raise ValueError("BAD_PATH")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw:
        raise ValueError("BAD_PATH")
    if "\x00" in raw:
        raise ValueError("BAD_PATH")
    if len(raw) > 4096:
        raise ValueError("BAD_PATH")
    if raw.startswith("\\\\") or raw.startswith("//"):
        raise ValueError("UNC_NOT_SUPPORTED")
    if not os.path.isabs(raw):
        raise ValueError("BAD_PATH")
    stripped = raw[2:] if os.name == "nt" and len(raw) >= 2 and raw[1] == ":" else raw
    if ":" in stripped:
        raise ValueError("ADS_NOT_SUPPORTED")
    parts = re.split(r"[\\/]+", raw)
    if any(part == ".." for part in parts):
        raise ValueError("PATH_TRAVERSAL")
    return raw


def _check_no_reparse_components(path: str) -> os.stat_result:
    """Prueft jede Komponente auf Reparse-Points/Symlinks, liefert Endstat."""
    p = Path(path)
    if not os.path.isabs(path):
        raise ValueError("BAD_PATH")
    anchor = Path(p.anchor) if p.anchor else p
    current = anchor
    st = current.stat()
    if _is_reparse_stat(st):
        raise ValueError("REPARSE_NOT_SUPPORTED")
    try:
        parts = p.relative_to(anchor).parts
    except ValueError as exc:
        raise ValueError("BAD_PATH") from exc
    for part in parts:
        current = current / part
        try:
            st = current.lstat()
        except OSError as exc:
            raise ValueError("SOURCE_MISSING") from exc
        if _is_reparse_stat(st):
            raise ValueError("REPARSE_NOT_SUPPORTED")
    return st


def _safe_directory_path(path: Any) -> Path:
    raw = _lexical_absolute(path)
    st = _check_no_reparse_components(raw)
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError("SOURCE_MISSING")
    return Path(raw)


def _safe_source_path(path: Any) -> Path:
    """Validiert absoluten Pfad ohne Reparse/UNC-/ADS-Varianten.

    Authorisierung des Pfades liegt beim Main-Prozess; hier pruefen wir nur die
    strukturellen Sicherheitsbedingungen und Existenz.
    """
    if not isinstance(path, (str, os.PathLike)):
        raise ValueError("BAD_PATH")
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw:
        raise ValueError("BAD_PATH")
    if "\x00" in raw:
        raise ValueError("BAD_PATH")
    if len(raw) > 4096:
        raise ValueError("BAD_PATH")
    if raw.startswith("\\\\") or raw.startswith("//"):
        raise ValueError("UNC_NOT_SUPPORTED")
    if not os.path.isabs(raw):
        raise ValueError("BAD_PATH")
    stripped = raw[2:] if os.name == "nt" and len(raw) >= 2 and raw[1] == ":" else raw
    if ":" in stripped:
        raise ValueError("ADS_NOT_SUPPORTED")
    p = Path(raw)
    st = _check_no_reparse_components(raw)
    if not stat.S_ISREG(st.st_mode):
        if stat.S_ISDIR(st.st_mode):
            raise ValueError("SOURCE_IS_DIR")
        raise ValueError("UNSAFE_SOURCE")
    return p.absolute()


def _enumerate_walk(dirpath: Path, rel_prefix: str, depth: int,
                    collected: list, errors: list, *, recurse: bool) -> None:
    if depth > MAX_DEPTH:
        errors.append({"basename": dirpath.name, "code": "RECURSE_DEPTH"})
        return
    try:
        with os.scandir(dirpath) as it:
            entries = sorted(it, key=lambda e: (os.path.normcase(e.name), e.name))
    except OSError:
        errors.append({"basename": dirpath.name, "code": "SOURCE_MISSING"})
        return
    for entry in entries:
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            errors.append({"basename": entry.name, "code": "SOURCE_MISSING"})
            continue
        if _is_reparse_stat(st):
            continue
        name = entry.name
        if name in (".", ".."):
            continue
        rel = f"{rel_prefix}{name}"
        if stat.S_ISDIR(st.st_mode):
            if recurse:
                _enumerate_walk(Path(entry.path), rel + "/", depth + 1,
                                collected, errors, recurse=recurse)
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        if Path(name).suffix.lower() not in EXT_SUPPORTED:
            errors.append({"basename": name, "code": "UNSUPPORTED_SOURCE_FORMAT"})
            continue
        collected.append(
            (os.path.normcase(rel), name, os.path.abspath(entry.path), Path(entry.path))
        )


def _enumerate_paths(paths: Iterable, *, recurse: bool, errors: list) -> list[Path]:
    """Enumeriert Dateien/Ordner stabil nach normalisiertem relativem Pfad.

    Recurse Points/Symlinks werden uebersprungen (kein Junction-Loop).
    Sortiert nach ``normcase(relpath)``; tie-break Originalname. Duplikate
    werden ueber den Windows-casefold-Schluessel des absoluten Pfads
    entfernt.
    """
    collected: list[tuple[str, str, str, Path]] = []  # (relkey, basename, abspath, Path)

    for candidate in paths:
        name_hint = _basename_for_error(candidate)
        try:
            raw = _lexical_absolute(candidate)
            st = _check_no_reparse_components(raw)
        except ValueError as exc:
            errors.append({"basename": name_hint, "code": str(exc)})
            continue
        p = Path(raw)
        if stat.S_ISDIR(st.st_mode):
            base = p.name or str(p)
            try:
                with os.scandir(p) as it:
                    entries = sorted(it, key=lambda e: (os.path.normcase(e.name), e.name))
            except OSError:
                errors.append({"basename": base, "code": "SOURCE_MISSING"})
                continue
            for entry in entries:
                try:
                    est = entry.stat(follow_symlinks=False)
                except OSError:
                    errors.append({"basename": entry.name, "code": "SOURCE_MISSING"})
                    continue
                if _is_reparse_stat(est):
                    continue
                if stat.S_ISDIR(est.st_mode):
                    if recurse:
                        rel = (base + "/" + entry.name + "/")
                        _enumerate_walk(Path(entry.path), rel, 1,
                                        collected, errors, recurse=True)
                    continue
                if not stat.S_ISREG(est.st_mode):
                    continue
                if Path(entry.name).suffix.lower() not in EXT_SUPPORTED:
                    errors.append({"basename": entry.name,
                                   "code": "UNSUPPORTED_SOURCE_FORMAT"})
                    continue
                relkey = os.path.normcase(base + "/" + entry.name)
                collected.append((relkey, entry.name,
                                  os.path.abspath(entry.path), Path(entry.path)))
            continue
        if not stat.S_ISREG(st.st_mode):
            errors.append({"basename": p.name, "code": "UNSAFE_SOURCE"})
            continue
        if p.suffix.lower() not in EXT_SUPPORTED:
            errors.append({"basename": p.name, "code": "UNSUPPORTED_SOURCE_FORMAT"})
            continue
        collected.append((os.path.normcase(p.name), p.name, str(p), p))

    collected.sort(key=lambda r: (r[0], r[1]))
    seen: set[str] = set()
    out: list[Path] = []
    for _relkey, _name, abspath, p in collected:
        key = os.path.abspath(abspath).casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _validate_raw_paths(raw_paths: Any, *, require_abs: bool) -> None:
    """Frueh-Validierung von ``paths`` vor jedem Dateisystem-IO.

    ``require_abs=False`` laesst relative Pfade fuer die Preview zu (dort
    werden sie spaeter als ``BAD_PATH``-Fehler pro Datei gemeldet),
    ``require_abs=True`` lehnt sie hart mit ``BAD_PATHS`` ab (Commit).
    """
    if not isinstance(raw_paths, list) or not raw_paths:
        raise ValueError("BAD_PATHS")
    if len(raw_paths) > MAX_FILES_PER_COMMIT * 4:
        raise ValueError("TOO_MANY_PATHS")
    for entry in raw_paths:
        if not isinstance(entry, (str, os.PathLike)):
            raise ValueError("BAD_PATHS")
        raw = os.fspath(entry)
        if not isinstance(raw, str) or not raw or "\x00" in raw:
            raise ValueError("BAD_PATHS")
        if require_abs and not os.path.isabs(raw):
            raise ValueError("BAD_PATHS")


def _list_empty_page_identity() -> str:
    """Listing-ID fuer eine leere Paged-Seite (keine Quellen aufgeloest)."""
    payload = {"v": 1, "entries": []}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _listing_identity(candidates: list[Path]) -> str:
    """Deterministische Listing-ID ueber alle aufgeloesten Quellen.

    Sie umfasst den normalisierten absoluten Pfad, Groesse, ``st_mtime_ns``
    sowie ``st_dev``/``st_ino`` jeder Datei (aus ``lstat``, ohne Symlink-Folgen;
    Pfad wird rein lexikalisch normalisiert, nie aufgeloest). Der
    SHA-256-Hex-Digest wird als ``listing_id`` verwendet und nie als Pfad
    ausgegeben. Jede Seite berechnet sie aus dem vollen Kandidaten-Satz neu;
    Abweichungen gegenueber ``listing_id`` aus Anfragen mit ``file_offset``
    > 0 werfen ``IMPORT_LIST_CHANGED`` vor Schreibvorgaengen.
    """
    entries: list[list[Any]] = []
    for cand in candidates:
        try:
            st = cand.lstat()
        except OSError:
            st = None
        abs_norm = os.path.normcase(os.path.abspath(str(cand)))
        size = int(st.st_size) if st is not None else -1
        mtime_ns = int(st.st_mtime_ns) if st is not None else -1
        dev = int(st.st_dev) if st is not None else -1
        ino = int(st.st_ino) if st is not None else -1
        entries.append([abs_norm, size, mtime_ns, dev, ino])
    payload = {"v": 2, "entries": entries}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _parse_paging(q: Mapping[str, Any]) -> tuple[bool, Optional[int], Optional[int],
                                                   Optional[str]]:
    """Liest die optionalen Paging-Parameter aus ``import.commit``.

    ``file_offset`` und ``file_limit`` muessen gemeinsam oder gar nicht
    vorliegen. ``listing_id`` ist bei ``file_offset`` > 0 verpflichtend und muss
    ein lowercase SHA-256-Hex-String (64 Zeichen) sein.
    """
    has_offset = "file_offset" in q and q.get("file_offset") is not None
    has_limit = "file_limit" in q and q.get("file_limit") is not None
    if has_offset != has_limit:
        raise ValueError("BAD_PAGING")
    if not has_offset:
        return False, None, None, None
    file_offset = q.get("file_offset")
    file_limit = q.get("file_limit")
    if isinstance(file_offset, bool) or not isinstance(file_offset, int):
        raise ValueError("BAD_PAGING")
    if isinstance(file_limit, bool) or not isinstance(file_limit, int):
        raise ValueError("BAD_PAGING")
    if file_offset < 0 or file_offset > PAGE_OFFSET_MAX:
        raise ValueError("BAD_PAGING")
    if file_limit < 1 or file_limit > PAGE_FILE_LIMIT_MAX:
        raise ValueError("BAD_PAGING")
    listing_id = q.get("listing_id")
    if listing_id is None:
        if file_offset > 0:
            raise ValueError("LISTING_ID_REQUIRED")
        listing_id = None
    else:
        if not isinstance(listing_id, str) or not re.fullmatch(r"[0-9a-f]{64}", listing_id):
            raise ValueError("BAD_LISTING_ID")
    return True, file_offset, file_limit, listing_id


def _reject_stray_listing_id(q: Mapping[str, Any]) -> None:
    """``listing_id`` ohne Paging-Parameter ist unzulaessig."""
    has_offset = "file_offset" in q and q.get("file_offset") is not None
    has_limit = "file_limit" in q and q.get("file_limit") is not None
    has_listing = "listing_id" in q and q.get("listing_id") is not None
    if has_listing and not (has_offset or has_limit):
        raise ValueError("LISTING_ID_REQUIRED")


def _basename_for_error(candidate: Any) -> str:
    try:
        raw = os.fspath(candidate)
    except TypeError:
        return ""
    if not isinstance(raw, str):
        return ""
    base = os.path.basename(raw)
    return base if base else ""


def _media_err_code(exc: BaseException) -> str:
    msg = str(exc)
    if msg in _STABLE_MEDIA_CODES:
        return msg
    return "MEDIA_ERROR"


_CODE_RE = re.compile(r"([A-Z][A-Z0-9_]{1,63})(?::.*)?", re.S)


def _file_error_code(exc: BaseException) -> str:
    """Stabiler Code fuer den Fehler EINER Datei; nie Pfade oder Details."""
    if isinstance(exc, subprocess.TimeoutExpired):
        return "TOOL_TIMEOUT"
    if isinstance(exc, ValidationError):
        return "SIDECAR_INVALID"
    if isinstance(exc, MemoryError):
        return "OUT_OF_MEMORY"
    if isinstance(exc, OSError):
        full = exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in (39, 112)
        return "DISK_FULL" if full else "SOURCE_IO"
    if isinstance(exc, ValueError):
        match = _CODE_RE.fullmatch(str(exc))
        return match.group(1) if match else _media_err_code(exc)
    return "IMPORT_FAILED"


def _ensure_under(root: Path, child: Path) -> None:
    """Prueft, dass ``child`` unter ``root`` liegt (case-normalisiert)."""
    r = os.path.normcase(os.path.abspath(str(root)))
    c = os.path.normcase(os.path.abspath(str(child)))
    if c == r:
        return
    if not c.startswith(r + os.sep):
        raise ValueError("PATH_OUTSIDE_PROJECT")


def _project_sources_dir(p: Any) -> Path:
    src = p.root / "sources"
    if not src.is_dir():
        raise ValueError("PROJECT_LAYOUT")
    return src


def _project_artifacts_dir(p: Any) -> Path:
    art = p.root / "artifacts"
    if not art.is_dir():
        raise ValueError("PROJECT_LAYOUT")
    return art


def _relpath(p: Any, target: Path) -> str:
    """Relative Darstellung aller Pfade in der DB (POSIX-Separatoren)."""
    rel = os.path.relpath(str(target), str(p.root))
    if rel.startswith(".." + os.sep) or rel == ".." or os.path.isabs(rel):
        raise ValueError("PATH_OUTSIDE_PROJECT")
    return rel.replace(os.sep, "/")


def _abs_from_rel(p: Any, rel: str) -> Path:
    if not isinstance(rel, str) or not rel or rel.startswith("/") or ".." in rel.split("/"):
        raise ValueError("BAD_RELPATH")
    joined = Path(p.root) / Path(rel)
    _ensure_under(Path(p.root), joined)
    return joined


# ---------------------------------------------------------------------------
# Source-Copy (Streaming, Verify, Handle-gebundener Hash)
# ---------------------------------------------------------------------------

def _copy_stream(source: Path, target: Path, *, expected_size: int,
                 max_bytes: int) -> str:
    """Kopiert ``source`` streamend nach ``target`` und verifiziert Groesse+Hash.

    ``target`` wird mit ``x`` angelegt (no-replace). Bei Fehler bleibt die
    Datei liegen, damit Recovery sie inspizieren kann; der Aufrufer raeumt
    den Staging-Ordner im Fehlerfall auf. Der SHA bezieht sich auf die
    tatsaechlich gelesenen Bytes.

    Change-Erkennung nutzt :func:`_identity_key` (dev/ino/size/mtime_ns). Die
    ``st_ctime_ns``-Werte aus ``os.fstat`` und ``Path.lstat`` unterscheiden
    sich unter Windows (fstat liefert die Zeit der letzten Metadaten-
    Aenderung, ``Path.lstat`` auf ``os.stat`` die Creation-Time je nach
    Windows-API) und werden daher nicht in die Bedingung einbezogen.
    """
    if target.exists():
        raise FileExistsError(str(target))
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    st_before = source.lstat()
    if not stat.S_ISREG(st_before.st_mode) or _is_reparse_stat(st_before):
        raise ValueError("UNSAFE_SOURCE")
    if st_before.st_size != expected_size:
        raise ValueError("SOURCE_CHANGED")
    if st_before.st_size > max_bytes:
        raise ValueError("SOURCE_SIZE_LIMIT")
    expected_id = _identity_key(st_before)
    digest = hashlib.sha256()
    total = 0
    with os.fdopen(os.open(source, flags), "rb") as src, target.open("xb") as out:
        cur = os.fstat(src.fileno())
        if _identity_key(cur) != expected_id:
            raise ValueError("SOURCE_CHANGED")
        while True:
            block = src.read(1024 * 1024)
            if not block:
                break
            total += len(block)
            if total > expected_size or total > max_bytes:
                raise ValueError("SOURCE_CHANGED")
            digest.update(block)
            out.write(block)
        out.flush()
        os.fsync(out.fileno())
        final = os.fstat(src.fileno())
        if _identity_key(final) != expected_id:
            raise ValueError("SOURCE_CHANGED")
    if total != expected_size:
        raise ValueError("SOURCE_CHANGED")
    if _sha256_file(target) != digest.hexdigest():
        raise ValueError("COPY_VERIFY_FAILED")
    return digest.hexdigest()


def _stage_and_publish(source: Path, final_target: Path, *, expected_size: int,
                       max_bytes: int) -> str:
    """Kopiert streamend nach ``.source-<token>.part`` und benennt atomar um.

    ``publish_new`` aus ``lib.publication`` wird nicht genutzt, weil dieses
    Modul einen stage-basierten Flow mit gleichzeitiger Hash-Verifikation
    wuenscht; ``os.replace`` genuegt, weil ``final_target`` vorher nicht
    existieren darf (Existenz wird erneut geprueft).
    """
    if final_target.exists():
        raise FileExistsError(str(final_target))
    stage = final_target.with_name(
        "." + final_target.name + ".part-" + uuid.uuid4().hex
    )
    try:
        sha = _copy_stream(source, stage, expected_size=expected_size, max_bytes=max_bytes)
        if final_target.exists():
            raise FileExistsError(str(final_target))
        os.replace(stage, final_target)
        return sha
    finally:
        try:
            if stage.exists():
                stage.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Reine Worker-Funktion (spaeter fuer P2b nonblocking)
# ---------------------------------------------------------------------------

def decode_one(tools: Mapping[str, str], source_path: Path, out_dir: Path,
               *, source_id: str, artifact_id: str,
               stream_index: Optional[int],
               original_basename: Optional[str] = None) -> dict:
    """Nativ-Dekodierung einer bereits verifizierten Quelle.

    Keine DB-Beruehrung; wird von ``import.commit`` sowie dem spaeteren
    Worker-Wrapper (P2b) genutzt. Eingabe ``source_path`` muss unter
    ``out_dir.parent`` als bereits gesicherte Kopie/Referenz liegen —
    diese Zusicherung prueft der Aufrufer.
    """
    ff = tools.get("ffmpeg")
    fp = tools.get("ffprobe")
    if not ff or not fp:
        raise ValueError("TOOL_MISSING")
    return _media.decode(
        Path(source_path),
        Path(out_dir),
        ff,
        fp,
        source_id=source_id,
        artifact_id=artifact_id,
        stream_index=stream_index,
        original_basename=original_basename,
        limit_seconds=SCHEMA_SECONDS_LIMIT,
    )


# ---------------------------------------------------------------------------
# Probe
# ---------------------------------------------------------------------------

def _probe_audio_streams(fp: str, source: Path, suffix: str,
                         stream_index: Optional[int]) -> dict:
    """Prueft eine Quelle mittels FFprobe und waehlt die Audiospur.

    Ohne ``stream_index`` gilt die erste Audiospur; gibt es mehrere, sagt das
    die Warnung ``FIRST_AUDIO_STREAM_USED``. Alles, was den Import spaeter
    sicher scheitern liesse (Rate, Kanalzahl, Laenge), wird hier gemeldet,
    also schon in der Vorschau und vor jedem Kopieren.
    """
    formats = _media.FORMATS.get(suffix.lstrip("."))
    if formats is None:
        raise ValueError("UNSUPPORTED_SOURCE_FORMAT")
    try:
        probed = _media.probe(fp, source, formats)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(_media_err_code(exc)) from exc
    fmt = probed["format"]
    total = len(probed["streams"])
    audio = [s for s in probed["streams"] if s.get("codec_type") == "audio"]
    if not audio:
        raise ValueError("NO_AUDIO")
    chosen = audio[0]
    if stream_index is not None:
        chosen = next((s for s in audio if int(s.get("index", -1)) == int(stream_index)), None)
        if chosen is None:
            raise ValueError("STREAM_UNSUPPORTED")
    if not chosen.get("codec_name"):
        raise ValueError("STREAM_UNSUPPORTED")
    rate = int(chosen.get("sample_rate") or 0)
    channels = int(chosen.get("channels") or 0)
    if not _media.MIN_RATE <= rate <= _media.MAX_RATE \
            or not _media.MIN_CHANNELS <= channels <= _media.MAX_CHANNELS:
        raise ValueError("REFERENCE_PCM_LIMIT")
    facts = _media.source_facts(source, chosen, fmt, formats, total)
    if facts["duration"] is not None and not facts["estimated"] \
            and facts["duration"] > SCHEMA_SECONDS_LIMIT:
        raise ValueError("DECODE_LIMIT")
    warnings = list(facts["warnings"])
    if stream_index is None and len(audio) > 1:
        warnings.insert(0, _media.WARN_FIRST_STREAM)
    return {
        "audio_count": len(audio),
        "chosen": chosen,
        "duration_seconds": facts["duration"],
        "warnings": warnings,
        "audio_streams": [
            _stream_summary(source, s, fmt, formats, total) for s in audio
        ][:MAX_STREAMS_REPORTED],
    }


def _stream_summary(source: Path, st: Mapping[str, Any], fmt: Mapping[str, Any],
                    formats: str, total: int) -> dict:
    """Angaben zu einer Audiospur fuer die Auswahl in der Oberflaeche."""
    facts = _media.source_facts(source, st, fmt, formats, total)
    layout = st.get("channel_layout")

    def _text(name: str) -> Optional[str]:
        value = _media._tag(st, name)
        return value[:200] if value and value.lower() != "und" else None

    return {
        "index": int(st.get("index", 0)),
        "codec": str(st.get("codec_name") or "unknown")[:64],
        "channels": int(st.get("channels") or 0),
        "channel_layout": str(layout)[:64] if layout and layout != "unknown" else None,
        "sample_rate": int(st.get("sample_rate") or 0),
        "duration_seconds": facts["duration"],
        "start_time_seconds": facts["start_time"],
        "language": _text("language"),
        "title": _text("title"),
    }


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------

def _parse_stream_index(q: Mapping[str, Any]) -> Optional[int]:
    value = q.get("stream_index")
    if value is not None and (isinstance(value, bool) or not isinstance(value, int)
                              or value < 0):
        raise ValueError("BAD_STREAM_INDEX")
    return value


def _preview(p: Any, tools: Mapping[str, str], q: Mapping[str, Any]) -> dict:
    raw_paths = q.get("paths")
    if not isinstance(raw_paths, list) or not raw_paths:
        raise ValueError("BAD_PATHS")
    if len(raw_paths) > MAX_FILES_PER_COMMIT * 4:
        raise ValueError("TOO_MANY_PATHS")
    for entry in raw_paths:
        if not isinstance(entry, (str, os.PathLike)):
            raise ValueError("BAD_PATHS")
        raw = os.fspath(entry)
        if not isinstance(raw, str) or not raw or "\x00" in raw:
            raise ValueError("BAD_PATHS")
    recurse = q.get("recurse", False)
    if not isinstance(recurse, bool):
        raise ValueError("BAD_RECURSE")
    stream_index = _parse_stream_index(q)
    errors: list[dict] = []
    candidates = _enumerate_paths(raw_paths, recurse=recurse, errors=errors)
    if len(candidates) > MAX_FILES_PER_COMMIT:
        raise ValueError("TOO_MANY_FILES")

    items: list[dict] = []
    fp = tools.get("ffprobe")
    if not candidates:
        return {"items": items, "errors": errors[:MAX_ERRORS_REPORTED]}

    if not fp:
        for c in candidates:
            items.append({"basename": c.name, "size_bytes": _size_of(c)})
        return {"items": items, "errors": errors + [
            {"basename": "", "code": "TOOL_MISSING"}
        ]}

    for c in candidates:
        try:
            _check_basename(c.name)
            _check_no_reparse_components(str(c))
            size = c.stat().st_size
            if size <= 0:
                raise ValueError("SOURCE_EMPTY")
            if size > SIZE_LIMIT_BYTES:
                raise ValueError("SOURCE_SIZE_LIMIT")
            probe = _probe_audio_streams(fp, c, c.suffix.lower(), stream_index)
        except OSError:
            errors.append({"basename": c.name, "code": "SOURCE_MISSING"})
            continue
        except Exception as exc:  # noqa: BLE001 - eine Datei stoppt nie die Vorschau
            errors.append({"basename": c.name, "code": _file_error_code(exc)})
            continue
        items.append({
            "basename": c.name,
            "size_bytes": size,
            "duration_seconds": probe["duration_seconds"],
            "selected_stream_index": int(probe["chosen"]["index"]),
            "audio_streams": probe["audio_streams"],
            "warnings": probe["warnings"],
        })
    return {"items": items, "errors": errors[:MAX_ERRORS_REPORTED]}


def _size_of(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


# ---------------------------------------------------------------------------
# Commit
# ---------------------------------------------------------------------------

def _import_commit(p: Any, tools: Mapping[str, str], q: Mapping[str, Any],
                   token: str) -> dict:
    """Verifizierter Import mehrerer Quellen (eigentlich: aller Dateien).

    Der uebergebene ``token`` ist die Mutation-Receipt-Token. Replay liefert
    das gespeicherte Ergebnis; gleicher Token mit anderem Payload -> Conflict.
    """
    raw_paths = q.get("paths")
    if not isinstance(raw_paths, list) or not raw_paths:
        raise ValueError("BAD_PATHS")
    if len(raw_paths) > MAX_FILES_PER_COMMIT * 4:
        raise ValueError("TOO_MANY_PATHS")
    for entry in raw_paths:
        if not isinstance(entry, (str, os.PathLike)):
            raise ValueError("BAD_PATHS")
        raw = os.fspath(entry)
        if not isinstance(raw, str) or not raw or "\x00" in raw:
            raise ValueError("BAD_PATHS")
        if not os.path.isabs(raw):
            raise ValueError("BAD_PATHS")
    recurse = q.get("recurse", False)
    if not isinstance(recurse, bool):
        raise ValueError("BAD_RECURSE")
    copy_mode = q.get("copy_mode", _ENUM_COPY_MODE)
    if copy_mode not in CP_MODES:
        raise ValueError("BAD_COPY_MODE")
    stream_index = _parse_stream_index(q)
    _reject_stray_listing_id(q)
    paged, file_offset, file_limit, listing_id = _parse_paging(q)

    ff = tools.get("ffmpeg")
    fp = tools.get("ffprobe")
    if not ff or not fp:
        raise ValueError("TOOL_MISSING")

    params: dict[str, Any] = {
        "paths": list(raw_paths),
        "recurse": recurse,
        "copy_mode": copy_mode,
        "stream_index": stream_index,
    }
    if paged:
        params["file_offset"] = file_offset
        params["file_limit"] = file_limit
        params["listing_id"] = listing_id

    created_dirs: list[Path] = []

    def _run() -> Mapping[str, Any]:
        return _import_commit_inner(p, tools, params, created_dirs)

    try:
        return dict(p.mutate("import.commit", token, params, _run))
    except BaseException:
        # Transaktion zurueckgerollt: auch die Dateien der bereits
        # verarbeiteten Quellen haben keine Zeile mehr.
        _discard_dirs(p, created_dirs)
        raise


def _import_commit_inner(p: Any, tools: Mapping[str, str],
                         params: Mapping[str, Any],
                         created_dirs: Optional[list[Path]] = None) -> Mapping[str, Any]:
    """DB-Schreibvorgaenge innerhalb einer Transaktion, ein SAVEPOINT je Datei."""
    errors: list[dict] = []
    projects_sources = _project_sources_dir(p)
    artifacts_dir = _project_artifacts_dir(p)

    paged = "file_offset" in params
    # Enumerationsfehler werden nur auf der ersten Seite gemeldet.
    own_errors: list[dict] = []
    candidates = _enumerate_paths(
        params["paths"], recurse=params["recurse"], errors=own_errors
    )
    if not candidates:
        if not paged:
            return {"items": [], "errors": own_errors[:MAX_ERRORS_REPORTED]}
        if int(params["file_offset"]) > 0:
            # Leere Liste auf Folgeseite: Referenz-Listing muss nicht leer sein.
            requested_listing_id = params.get("listing_id")
            if _list_empty_page_identity() != requested_listing_id:
                raise ValueError("IMPORT_LIST_CHANGED")
        return {
            "items": [],
            "errors": own_errors[:MAX_ERRORS_REPORTED],
            "file_total": 0,
            "listing_id": _list_empty_page_identity(),
        }
    if len(candidates) > MAX_FILES_PER_COMMIT:
        raise ValueError("TOO_MANY_FILES")

    file_total = len(candidates)
    listing_id = _listing_identity(candidates) if paged else None
    if paged:
        file_offset = int(params["file_offset"])
        file_limit = int(params["file_limit"])
        requested_listing_id = params.get("listing_id")
        # Vor Schreibvorgaengen: geaenderte Liste auf Folgeseiten ablehnen.
        if file_offset > 0 and listing_id != requested_listing_id:
            raise ValueError("IMPORT_LIST_CHANGED")
        candidates = candidates[file_offset:file_offset + file_limit]
    # Enumerationsfehler nur auf Seite 1; Item-Fehler bleiben erhalten.
    errors = own_errors if (not paged or file_offset == 0) else []

    ff = tools["ffmpeg"]
    fp = tools["ffprobe"]

    items: list[dict] = []
    probe_memo: dict[tuple[str, int, str, Optional[int]], dict] = {}
    conn = p.db

    # Import-Order global pro Commit, persistiert in source.import_order.
    row = conn.execute(
        "SELECT COALESCE(MAX(import_order),-1) FROM source WHERE project_id=?",
        (p.id,),
    ).fetchone()
    next_source_order = int(row[0]) + 1 if row and row[0] >= 0 else 0
    row = conn.execute(
        "SELECT COALESCE(MAX(import_order),-1) FROM source_alias"
    ).fetchone()
    next_alias_order = int(row[0]) + 1 if row and row[0] >= 0 else 0

    for cand in candidates:
        own_dirs: list[Path] = []
        conn.execute("SAVEPOINT import_file")
        try:
            result = _import_one_inner(
                p, tools, cand, copy_mode=params["copy_mode"],
                stream_index=params["stream_index"],
                source_order=next_source_order,
                alias_order=next_alias_order,
                projects_sources=projects_sources,
                artifacts_dir=artifacts_dir,
                probe_memo=probe_memo,
                created_dirs=own_dirs,
            )
            conn.execute("RELEASE import_file")
        except (_store.StoreError, sqlite3.Error):
            # Datenbank selbst defekt/gesperrt: kein Fehler einer Datei.
            _discard_dirs(p, own_dirs)
            raise
        except Exception as exc:  # noqa: BLE001 - Isolation pro Datei
            conn.execute("ROLLBACK TO import_file")
            conn.execute("RELEASE import_file")
            _discard_dirs(p, own_dirs)
            errors.append({"basename": cand.name, "code": _file_error_code(exc)})
            continue
        except BaseException:
            _discard_dirs(p, own_dirs)
            raise
        if created_dirs is not None:
            created_dirs.extend(own_dirs)
        created_source = bool(result.pop("_created_source", False))
        if created_source:
            next_source_order = max(next_source_order, result.pop("_source_order", next_source_order))
            next_source_order += 1
        else:
            result.pop("_source_order", None)
        next_alias_order = max(next_alias_order, result.pop("_alias_order", next_alias_order))
        next_alias_order += 1
        items.append(result)

    errors = errors[:MAX_ERRORS_REPORTED]
    if paged:
        return {
            "items": items,
            "errors": errors,
            "file_total": file_total,
            "listing_id": listing_id,
        }
    return {"items": items, "errors": errors}


def _import_one_inner(
    p: Any,
    tools: Mapping[str, str],
    source_path: Path,
    *,
    copy_mode: str,
    stream_index: Optional[int],
    source_order: int,
    alias_order: int,
    projects_sources: Path,
    artifacts_dir: Path,
    probe_memo: Optional[dict] = None,
    created_dirs: Optional[list[Path]] = None,
) -> dict:
    created_dirs = [] if created_dirs is None else created_dirs
    ff = tools["ffmpeg"]
    fp = tools["ffprobe"]

    source_path = _safe_source_path(source_path)
    basename = source_path.name
    _check_basename(basename)
    suffix = source_path.suffix.lower()
    st = source_path.stat()
    size = int(st.st_size)
    if size <= 0:
        raise ValueError("SOURCE_EMPTY")
    if size > SIZE_LIMIT_BYTES:
        raise ValueError("SOURCE_SIZE_LIMIT")

    # Hash VOR Probe (Quelle kann waehrend Probe nicht modifiziert werden
    # ohne Hash-Mismatch, weil wir danach erneut hashen).
    initial_sha = _sha256_file(source_path)

    # Probe (Strukturpruefung + Stream-Wahl) mit commit-lokaler Memo.
    memo_key = (initial_sha, size, suffix, stream_index)
    if probe_memo is not None and memo_key in probe_memo:
        probe = probe_memo[memo_key]
    else:
        probe = _probe_audio_streams(fp, source_path, suffix, stream_index)
        if probe_memo is not None:
            probe_memo[memo_key] = probe
    chosen = probe["chosen"]
    call_warnings = [w for w in probe.get("warnings", ())
                     if w == _media.WARN_FIRST_STREAM]

    source_id = _uid()
    artifact_id = _uid()
    clone_artifact_dir = artifacts_dir / artifact_id
    track_id = _uid()

    # Dedup: gleicher SHA bereits vorhanden? Wir pruefen den Bestand vor
    # Copy/Decode, damit ein bereits dekodierter Track ohne erneute Arbeit
    # wiederverwendet werden kann. Die Bytes werden dafuer nicht kopiert;
    # Ein Bestandstreffer wird nach der Pruefung der Quellbytes bestaetigt.
    existing = p.db.execute(
        "SELECT id, original_basename, local_ref, size_bytes, mode FROM source "
        "WHERE project_id=? AND sha256=?",
        (p.id, initial_sha),
    ).fetchone()

    if existing is None:
        actual_sha = initial_sha
        if copy_mode == "copy":
            working = _copy_into_project(
                projects_sources / source_id, source_path, suffix, size,
                initial_sha, created_dirs)
            source_local_ref = _relpath(p, working)
        else:
            # Referenzmodus: keine Hardlink-Kopie; Decode arbeitet auf Original.
            working = source_path
            source_local_ref = str(source_path)
        created_source = True
    else:
        source_id = existing["id"]
        created_source = False
        source_local_ref = existing["local_ref"]
        disk = _source_on_disk(p, source_local_ref)
        if disk is not None and disk.is_file() and _sha256_file(disk) == initial_sha:
            working = disk
        else:
            # Gespeicherte Kopie/Referenz ist verschoben, geaendert oder weg.
            # Die neue Datei hat nachweislich dieselben Bytes: neu verknuepfen.
            if copy_mode == "copy" or existing["mode"] == "copy":
                target_dir = projects_sources / source_id
                if target_dir.exists():
                    target_dir = projects_sources / _uid()
                working = _copy_into_project(
                    target_dir, source_path, suffix, size, initial_sha, created_dirs)
                source_local_ref, mode = _relpath(p, working), "copy"
            else:
                working = source_path
                source_local_ref, mode = str(source_path), "reference"
            p.db.execute(
                "UPDATE source SET local_ref=?, mode=?, status=? WHERE id=?",
                (source_local_ref, mode,
                 "copied" if mode == "copy" else "referenced", source_id),
            )
            call_warnings.append("SOURCE_RELINKED")

    # Persistenz fuer den Rest im Caller (transaktional).
    conn = p.db
    project_id = p.id
    now = _CLOCK()

    if created_source:
        conn.execute(
            "INSERT INTO source("
            "id,project_id,sha256,original_basename,mode,local_ref,"
            "size_bytes,import_order,status,probe_json,created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                source_id, project_id, actual_sha, basename, copy_mode,
                source_local_ref, size, source_order,
                "copied" if copy_mode == "copy" else "referenced",
                None, now,
            ),
        )
    # else: Status auf copied/referenced belassen, aber probe_json gueltig.

    alias_key = _alias_key(basename)
    existing_alias = conn.execute(
        "SELECT id FROM source_alias WHERE source_id=? AND alias_key=?",
        (source_id, alias_key),
    ).fetchone()
    if existing_alias is None:
        alias_id = _uid()
        conn.execute(
            "INSERT INTO source_alias("
            "id,source_id,observed_basename,authorized_local_ref,alias_key,"
            "import_order,created_at"
            ") VALUES(?,?,?,?,?,?,?)",
            (
                alias_id, source_id, basename,
                str(source_path) if copy_mode == "reference" else source_local_ref,
                alias_key, alias_order, now,
            ),
        )
    else:
        alias_id = existing_alias["id"]

    # Assignment pro (source, alias, stream_index) einmal; Re-Import derselben
    # Datei bleibt idempotent. Der logische Key ist source_id/stream/alias.
    logical_key = f"src:{source_id}:stream:{chosen['index']}:alias:{alias_id}"
    existing_assignment = conn.execute(
        "SELECT id FROM assignment WHERE project_id=? AND logical_key=?",
        (project_id, logical_key),
    ).fetchone()
    assignment_id = existing_assignment["id"] if existing_assignment is not None else _uid()

    # Wiederverwendung eines bereits verifizierten nativen Tracks fuer
    # (source, stream). Der Track/Artefakt kann nur uebernommen werden, wenn
    # Pfade, Datei-Hashes, Sidecar und Identitaet der Quelle belegt sind.
    reused = _verified_existing_track(
        p, source_id, int(chosen["index"]), source_path=source_path,
        expected_sha=initial_sha, expected_size=size,
    )
    if reused is not None:
        track_id = reused["track_id"]
        artifact_id = reused["artifact_id"]
        frames = reused["frames"]
        rate = reused["rate"]
        channels = reused["channels"]
        facts = reused["facts"]
    else:
        # Native Decode. ``media.decode`` legt das Zielverzeichnis selbst
        # exklusiv an (``exist_ok=False``); wir duerfen es hier nicht
        # vorab erzeugen, sonst kollidiert das mkdir.
        created_dirs.append(clone_artifact_dir)
        _retire_broken_track(p, source_id, int(chosen["index"]))
        decoded = decode_one(
            tools, working, clone_artifact_dir,
            source_id=source_id, artifact_id=artifact_id,
            stream_index=int(chosen["index"]),
            original_basename=basename,
        )
        facts = {
            "start_time_seconds": float(decoded.get("start_time_seconds", 0.0)),
            "source_channels": int(decoded.get("source_channels", decoded["channels"])),
            "warnings": list(decoded.get("warnings", ())),
        }

    if reused is None:
        # Sanity: Decode-Frames skalieren mit Rate.
        frames = int(decoded["frames"])
        rate = int(decoded["rate"])
        channels = int(decoded["channels"])
        if frames <= 0 or rate <= 0 or channels <= 0:
            raise ValueError("DECODE_EMPTY")
        if frames > rate * SCHEMA_SECONDS_LIMIT:
            raise ValueError("DECODE_LIMIT")

        # Artefakt-Sidecar liegt bereits.
        audio_path = clone_artifact_dir / "audio.wav"
        try:
            audio_size = _regular(audio_path).st_size
        except Exception as exc:  # noqa: BLE001
            raise ValueError("DECODE_EMPTY") from exc
        if audio_size <= 0:
            raise ValueError("DECODE_EMPTY")
        audio_sha = _sha256_file(audio_path)
        if audio_sha != decoded["sha256"]:
            raise ValueError("HASH_MISMATCH")

        # track + artifact in DB.
        channel_layout = "mono" if channels == 1 else "stereo"
        tech = {
            "sample_rate": rate,
            "channels": channels,
            "channel_layout": channel_layout,
            "frames": frames,
            "duration_seconds": frames / rate,
        }
        axis_mapping = {
            "proxy_rate": None,
            "native_rate": rate,
            "native_frames": frames,
            "mapping": "native_decode",
            **facts,
        }
        conn.execute(
            "INSERT INTO track("
            "id,source_id,parent_track_id,artifact_id,sample_rate,channel_count,"
            "channel_layout,frame_count,stream_index,axis_mapping_json,created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                track_id, source_id, None, None, rate, channels, channel_layout,
                frames, int(chosen["index"]),
                json.dumps(axis_mapping, sort_keys=True, separators=(",", ":")),
                now,
            ),
        )

        rel_audio = _relpath(p, audio_path).lstrip("./")
        sidecar_path = audio_path.with_name(audio_path.name + ".provenance.json")
        rel_sidecar = _relpath(p, sidecar_path).lstrip("./")
        sidecar_sha = _sha256_file(sidecar_path)
        format_fingerprint = hashlib.sha256(
            json.dumps(
                {"codec": "pcm_f32le", "rate": rate, "channels": channels, "frames": frames},
                sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        conn.execute(
            "INSERT INTO artifact("
            "id,owner_type,owner_id,artifact_role,format_fingerprint,"
            "relative_audio_path,relative_sidecar_path,audio_hash,sidecar_hash,"
            "size_bytes,tech_json,state,created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                artifact_id, "track", track_id, "pcm_master",
                format_fingerprint, rel_audio, rel_sidecar,
                audio_sha, sidecar_sha, audio_size,
                json.dumps(tech, sort_keys=True, separators=(",", ":")),
                "published", now,
            ),
        )
        # Bidirektionale Referenz track.artifact_id.
        conn.execute("UPDATE track SET artifact_id=? WHERE id=?", (artifact_id, track_id))

    # Assignment + exception_code: kein NO_EVENTS, weil Analyse spaeter folgt.
    if existing_assignment is None:
        conn.execute(
            "INSERT INTO assignment("
            "id,project_id,source_id,source_alias_id,request_id,stream_index,"
            "logical_key,override_json,order_index,state_version,exception_code,"
            "created_at"
            ") VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                assignment_id, project_id, source_id, alias_id, None,
                int(chosen["index"]), logical_key, None, int(alias_order), 0, None,
                now,
            ),
        )

    return {
        "assignment_id": assignment_id,
        "track_id": track_id,
        "artifact_id": artifact_id,
        "frames": frames,
        "rate": rate,
        "channels": channels,
        "basename": basename,
        "source_id": source_id,
        "stream_index": int(chosen["index"]),
        "start_time_seconds": facts["start_time_seconds"],
        "source_channels": facts["source_channels"],
        "warnings": [*call_warnings, *facts["warnings"]],
        "_created_source": created_source,
        "_source_order": source_order,
        "_alias_order": alias_order,
    }


def _source_on_disk(p: Any, local_ref: Any) -> Optional[Path]:
    """Gespeicherte Quelle: Projektkopie (relativ) oder Referenz (absolut)."""
    if not isinstance(local_ref, str) or not local_ref:
        return None
    if os.path.isabs(local_ref):
        return Path(local_ref)
    try:
        return _abs_from_rel(p, local_ref)
    except ValueError:
        return None


def _copy_into_project(target_dir: Path, source: Path, suffix: str, size: int,
                       expected_sha: str, created_dirs: list[Path]) -> Path:
    """Verifizierte Projektkopie in einem neuen Ordner unter ``sources/``."""
    if target_dir.exists():
        raise ValueError("SOURCE_ID_COLLISION")
    target_dir.mkdir(parents=True, exist_ok=False)
    created_dirs.append(target_dir)
    local = target_dir / f"original{suffix or '.bin'}"
    actual = _stage_and_publish(source, local, expected_size=size,
                                max_bytes=SIZE_LIMIT_BYTES)
    if actual != expected_sha:
        # Bytes haben sich waehrend des Kopierens/Verifizierens geaendert.
        raise ValueError("SOURCE_CHANGED")
    return local


def _track_facts(raw: Any, channels: int) -> dict:
    """Importangaben aus ``track.axis_mapping_json`` (Altbestand: Vorgaben)."""
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    codes = data.get("warnings")
    return {
        "start_time_seconds": float(data.get("start_time_seconds") or 0.0),
        "source_channels": int(data.get("source_channels") or channels),
        "warnings": [str(c) for c in codes] if isinstance(codes, list) else [],
    }


def _verified_existing_track(
    p: Any,
    source_id: str,
    stream_index: int,
    *,
    source_path: Path,
    expected_sha: str,
    expected_size: int,
) -> Optional[dict]:
    """Liefert einen verifizierten ``pcm_master``-Track fuer (source, stream).

    Wiederverwendung ist nur erlaubt, wenn Track- und Artefaktzeile
    vorhanden sind und die Datei-Realitaet zur DB passt: relative Pfade
    unter der Projektwurzel, regulaere Dateien ohne Reparse-Point, Groesse
    und SHA-256 des WAV sowie die Sidecar-Datei stimmen mit den
    gespeicherten Werten. Die Quelle selbst wird ueber ``source_path``
    erneut identifiziert (gleiche Bytes/Groesse).

    Fehlen oder widersprechen die Fakten, wird ``None`` zurueckgegeben; der
    Aufrufer muss dann neu dekodieren oder ablehnen.
    """
    conn = p.db
    row = conn.execute(
        "SELECT t.id AS track_id, t.frame_count, t.sample_rate, "
        "       t.channel_count, t.artifact_id AS track_artifact_id, "
        "       a.id AS artifact_id, a.relative_audio_path, "
        "       a.relative_sidecar_path, a.audio_hash, a.sidecar_hash, "
        "       a.size_bytes, a.state, t.axis_mapping_json "
        "FROM track t JOIN artifact a ON a.id=t.artifact_id "
        "WHERE t.source_id=? AND t.stream_index=? AND a.owner_type='track' "
        "AND a.artifact_role='pcm_master' AND a.state='published' "
        "ORDER BY t.created_at, t.id LIMIT 1",
        (source_id, stream_index),
    ).fetchone()
    if row is None:
        return None
    if row["track_artifact_id"] != row["artifact_id"]:
        return None
    try:
        audio_path = _abs_from_rel(p, row["relative_audio_path"])
        sidecar_path = _abs_from_rel(p, row["relative_sidecar_path"])
    except ValueError:
        return None
    try:
        if not _is_regular_no_reparse(audio_path):
            return None
        if not _is_regular_no_reparse(sidecar_path):
            return None
        if int(_regular(audio_path).st_size) != int(row["size_bytes"]):
            return None
        if _sha256_file(audio_path) != row["audio_hash"]:
            return None
        if _sha256_file(sidecar_path) != row["sidecar_hash"]:
            return None
        try:
            _safe_source_path(source_path)
        except ValueError:
            return None
        st = source_path.lstat()
        if int(st.st_size) != expected_size:
            return None
        if _sha256_file(source_path) != expected_sha:
            return None
    except (OSError, ValueError):
        return None
    return {
        "track_id": row["track_id"],
        "artifact_id": row["artifact_id"],
        "frames": int(row["frame_count"]),
        "rate": int(row["sample_rate"]),
        "channels": int(row["channel_count"]),
        "facts": _track_facts(row["axis_mapping_json"], int(row["channel_count"])),
    }


def _retire_broken_track(p: Any, source_id: str, stream_index: int) -> None:
    """Legt einen nachweislich beschaedigten Track still, bevor neu dekodiert wird.

    Sonst wuerde er den neuen Track verdecken. Eine nur voruebergehend
    unlesbare Datei (``OSError``) ist kein Beweis und bricht den Import ab.
    """
    rows = p.db.execute(
        "SELECT a.id, a.relative_audio_path, a.relative_sidecar_path, "
        "a.audio_hash, a.sidecar_hash FROM track t JOIN artifact a ON a.id=t.artifact_id "
        "WHERE t.source_id=? AND t.stream_index=? AND a.owner_type='track' "
        "AND a.artifact_role='pcm_master' AND a.state='published'",
        (source_id, stream_index),
    ).fetchall()
    for row in rows:
        intact = True
        for rel, sha in ((row["relative_audio_path"], row["audio_hash"]),
                         (row["relative_sidecar_path"], row["sidecar_hash"])):
            path = _abs_from_rel(p, rel)
            if not path.exists() or _sha256_file(path) != sha:
                intact = False
        if intact:
            # Track in Ordnung, also hat sich die Quelldatei bewegt.
            raise ValueError("SOURCE_CHANGED")
        p.db.execute("UPDATE artifact SET state='retired' WHERE id=?", (row["id"],))


def _is_regular_no_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or _is_reparse_stat(st):
        return False
    return True


def _alias_key(name: str) -> str:
    """Normalisiert beobachteten Dateinamen fuer den Alias-Unique-Key.

    Kein Bytevergleich: wir bilden nur einen stabilen Schluessel durch
    ``casefold`` + Unicode-NFKC, lassen aber die Endung intakt, damit zwei
    Dateien mit eindeutig unterschiedlicher Endung zwei Aliase bleiben.
    """
    import unicodedata
    n = unicodedata.normalize("NFKC", name).casefold()
    return n


def _discard_dirs(p: Any, dirs: Iterable[Path]) -> None:
    """Entfernt vom fehlgeschlagenen Import selbst angelegte Ordner.

    Nur direkte Unterordner von ``sources/`` und ``artifacts/`` des Projekts;
    ein gesperrter Rest (Virenscanner) darf den eigentlichen Fehler nicht
    verdecken.
    """
    allowed = {os.path.normcase(os.path.abspath(str(p.root / name)))
               for name in ("sources", "artifacts")}
    for d in dirs:
        if os.path.normcase(os.path.abspath(str(d.parent))) in allowed:
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
# Tracks-Liste
# ---------------------------------------------------------------------------

def _tracks_list(p: Any, q: Mapping[str, Any]) -> dict:
    limit = q.get("limit", 100)
    offset = q.get("offset", 0)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 1000:
        raise ValueError("BAD_LIMIT")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("BAD_OFFSET")

    # Mehrere Tracks pro (source, stream) sind Altbestand aus fruehen
    # Importen. Fuer die Anzeige zaehlt pro Assignment genau ein Track
    # (der verifizierte primaere), damit keine Duplikate entstehen.
    rows = p.db.execute(
        "SELECT a.id AS assignment_id, t.id AS track_id, ar.id AS artifact_id, "
        "       t.frame_count AS frames, t.sample_rate AS rate, "
        "       t.channel_count AS channels, "
        "       COALESCE(sa.observed_basename, s.original_basename) AS basename, "
        "       s.id AS source_id, a.stream_index AS stream_index, "
        "       t.axis_mapping_json AS facts_json, v.version AS version, "
        "       v.versions AS versions "
        "FROM assignment a "
        # Gleichnamige Quellen mit anderem Inhalt (Datei geaendert und erneut
        # importiert) werden in Importreihenfolge durchgezaehlt.
        "JOIN (SELECT a3.id AS id, "
        "       ROW_NUMBER() OVER (PARTITION BY COALESCE(sa3.alias_key, a3.id), "
        "           a3.stream_index ORDER BY a3.order_index, a3.created_at, a3.id) AS version, "
        "       COUNT(*) OVER (PARTITION BY COALESCE(sa3.alias_key, a3.id), "
        "           a3.stream_index) AS versions "
        "    FROM assignment a3 LEFT JOIN source_alias sa3 ON sa3.id=a3.source_alias_id "
        "    WHERE a3.project_id=?) v ON v.id=a.id "
        "JOIN track t ON t.id = ("
        "    SELECT t2.id FROM track t2 "
        "    JOIN artifact ar2 ON ar2.id=t2.artifact_id "
        "    WHERE t2.source_id=a.source_id AND t2.stream_index=a.stream_index "
        "    AND ar2.state='published' "
        "    ORDER BY t2.created_at, t2.id LIMIT 1"
        ") "
        "JOIN artifact ar ON ar.id=t.artifact_id "
        "JOIN source s ON s.id=a.source_id "
        "LEFT JOIN source_alias sa ON sa.id=a.source_alias_id "
        "WHERE a.project_id=? AND ar.state='published' "
        "ORDER BY a.order_index, a.created_at, a.id "
        "LIMIT ? OFFSET ?",
        (p.id, p.id, limit, offset),
    ).fetchall()
    items = [
        {
            "assignment_id": r["assignment_id"],
            "track_id": r["track_id"],
            "artifact_id": r["artifact_id"],
            "frames": int(r["frames"]),
            "rate": int(r["rate"]),
            "channels": int(r["channels"]),
            "basename": r["basename"],
            "source_id": r["source_id"],
            "stream_index": int(r["stream_index"]),
            "version": int(r["version"]),
            "versions": int(r["versions"]),
            **_track_facts(r["facts_json"], int(r["channels"])),
        }
        for r in rows
    ]
    return {"items": items, "limit": limit, "offset": offset}


# ---------------------------------------------------------------------------
# Import-Wrapper (P2 Integration)
# ---------------------------------------------------------------------------

def import_one(p: Any, tools: Mapping[str, str], path: Any, token: str) -> dict:
    """Synchroner Einzelimport; nutzt ``import.commit`` intern.

    Liefert das erste Item oder den ersten Fehler als Exception. Wird von
    P2 (Single-File-Dialog) und Tests aufgerufen.
    """
    result = _import_commit(p, tools, {"paths": [str(path)]}, token)
    errors = result.get("errors") or []
    if errors:
        raise ValueError(errors[0]["code"])
    items = result.get("items") or []
    if not items:
        raise ValueError("NO_ITEM")
    return items[0]


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

METHODS = frozenset({"import.preview", "import.commit", "tracks.list"})


def handle(p: Any, tools: Mapping[str, str], method: str,
           q: Mapping[str, Any]) -> dict:
    if method not in METHODS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")

    if method == "import.preview":
        _validate_raw_paths(q.get("paths"), require_abs=True)
        return _preview(p, tools, q)
    if method == "import.commit":
        token = q.get("mutation_token")
        if not isinstance(token, str) or not token:
            raise ValueError("MUTATION_TOKEN_REQUIRED")
        return _import_commit(p, tools, q, token)
    if method == "tracks.list":
        return _tracks_list(p, q)
    raise ValueError("UNKNOWN_METHOD")


__all__ = [
    "handle", "METHODS", "import_one", "decode_one",
    "EXT_SUPPORTED", "SCHEMA_SECONDS_LIMIT", "SIZE_LIMIT_BYTES", "MAX_FILES_PER_COMMIT",
]
