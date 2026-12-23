"""Product export pipeline: preview, start, verify and recovery.

This module is the single authoritative export driver for the product. It
uses the real project database (see ``store.Project``), the actual rendering
verification (:func:`foley_engine.rendering.verify_artifact`) and the shared
manifest/ledger modules in this package. No kit code, no fake approvals, no
placeholder paths.

Contract highlights (see master V3.2 §12 / §29 / §31 / §32):

* ``export.preview`` is read-only and freezes scope, revision, format,
  current QC/accepted decision, output names and target. Missing artifacts,
  non-``accepted`` reviews and mismatching fingerprints yield ``blocked``
  entries; nothing is written.
* ``export.start`` revalidates the frozen preview under ``p.mutate`` (short
  guard transaction) and emits a *new* immutable run folder (or single ZIP)
  under the chosen target, by building every pair in a private staging
  directory on the same volume, writing the manifest, verifying exact
  members, and only then publishing via ``os.rename`` (no-replace on
  Windows).
* ``verify_export`` performs an independent, DB-free verification of any
  published folder or ZIP, returning a JSON report. A changed audio or
  sidecar hash is always a failure.
* A crash between publication and ledger commit is resolved by comparing the
  actual member hashes with the saved intent; a fully matching published
  run may be adopted as historical fact, never resurrecting a revoked
  acceptance.

Managed-directory mode (stable flat target with paired backups, §32) is
implemented in ``foley_engine.export_managed`` and reached lazily via
``kind="managed"`` so that this module stays importable without the managed
extension.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import time
import uuid
import zipfile
import zlib
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Mapping

from . import ledger, manifest as mf
from .lib.i18n import tr
from .store import Project, StoreError


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class ExportError(StoreError):
    """Export failure with a stable ``code`` and an optional message.

    It is a ``StoreError`` so that the controller forwards ``code`` and
    message separately. As a bare ``ValueError`` the message text itself ended
    up as the error code in the UI.
    """


# Windows: access denied, sharing violation, lock violation.
_WIN_LOCKED = (5, 32, 33)
# Windows: handle disk full, disk full.
_WIN_DISK_FULL = (39, 112)
_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4, 0.8)
_CODE_RE = re.compile(r"^([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*)(?::.*)?$", re.S)


def _is_locked(exc: OSError) -> bool:
    winerror = getattr(exc, "winerror", None)
    if winerror is not None:
        return winerror in _WIN_LOCKED
    return exc.errno in (errno.EACCES, errno.EPERM, errno.EBUSY)


def _io_error(exc: OSError, fallback: str = "EXPORT_IO_FAILED",
              **details: Any) -> ExportError:
    """Map an operating system failure to a code the user can act on."""
    if exc.errno in (errno.ENOSPC, errno.EDQUOT) or \
            getattr(exc, "winerror", None) in _WIN_DISK_FULL:
        return ExportError("DISK_FULL",
                           tr("Auf dem Ziellaufwerk ist nicht genug Speicherplatz frei.",
                              "There is not enough free space on the target drive."),
                           **details)
    if _is_locked(exc):
        return ExportError(
            "TARGET_LOCKED",
            tr((f"\u201e{details['name']}\u201c" if details.get("name")
                else "Eine Datei oder ein Ordner im Ziel")
               + " ist gesperrt oder schreibgeschuetzt. "
               "Programme schliessen, die darauf zugreifen, und erneut versuchen.",
               (f"\u201c{details['name']}\u201d" if details.get("name")
                else "A file or folder in the target")
               + " is locked or write-protected. "
               "Close any programs that are using it and try again."),
            **details)
    return ExportError(fallback, tr(f"Dateizugriff fehlgeschlagen: {exc.strerror or exc}",
                                    f"File access failed: {exc.strerror or exc}")[:200],
                       **details)


def _retry_locked(action: Callable[[], Any]) -> Any:
    """Run a rename; wait briefly while a scanner or indexer holds a handle."""
    for delay in _RETRY_DELAYS:
        try:
            return action()
        except OSError as exc:
            if getattr(exc, "winerror", None) not in _WIN_LOCKED:
                raise
        time.sleep(delay)
    return action()


def _error_code(exc: BaseException, fallback: str) -> str:
    """Stable code of an engine error; most engine errors carry it as text."""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return code
    if isinstance(exc, subprocess.TimeoutExpired):
        return "VERIFY_TIMEOUT"
    if isinstance(exc, (OSError, subprocess.SubprocessError)):
        return "VERIFY_TOOL_FAILED"
    match = _CODE_RE.match(str(exc))
    return match.group(1) if match else fallback


def _artifact_error(exc: BaseException) -> ExportError:
    return ExportError(_error_code(exc, "VERIFY_FAILED"), str(exc)[:200])


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_KIND = ("folder", "zip", "managed")
_MODE = ("full", "delta")
_HEX64 = re.compile(r"^[a-f0-9]{64}$")
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_ZIP_MEMBER_LIMIT = 100_000
_ZIP_TOTAL_LIMIT = 20 * 1024**3
_ZIP_MEMBER_LIMIT_BYTES = 2 * 1024**3
_PREVIEW_LIMIT = 50_000
_PAIR_NAME_RE = re.compile(r"^[a-z0-9_][a-z0-9_.\-]{0,99}_v\d{3,}\.(wav|flac)$")
# ``export.preview`` answers in windows: one JSON line may hold 1 MiB.
_PAGE_LIMIT = 250
_REPORT_LIMIT = 200
_STAGING_PREFIX = ".foley-staging-"
_NAME_LIMIT = 255
_IS_WINDOWS = os.name == "nt"
_ZIP_NAME_RE = re.compile(r"^[^\\/:*?\"<>|\x00-\x1f]{1,251}\.zip$", re.IGNORECASE)
_RESERVED_RE = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\s*(?:\.|$)", re.IGNORECASE)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_reparse(path: str) -> bool:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    if _IS_WINDOWS:
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & 0x400:
            return True
    return False


def _ensure_regular(path: Path) -> None:
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ExportError("FILE_MISSING", tr(f"Datei fehlt: {path.name}",
                                             f"File missing: {path.name}")) from exc
    if not stat.S_ISREG(st.st_mode):
        raise ExportError("NOT_REGULAR", tr(f"Kein regulaere Datei: {path.name}",
                                            f"Not a regular file: {path.name}"))
    if _IS_WINDOWS and getattr(st, "st_file_attributes", 0) & 0x400:
        raise ExportError("REPARSE_NOT_SUPPORTED", tr(f"Reparse Point: {path.name}",
                                                      "Link or junction not allowed: "
                                                      f"{path.name}"))


def _ensure_directory(path: Path) -> None:
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ExportError("DIR_MISSING", tr(f"Verzeichnis fehlt: {path}",
                                            f"Folder missing: {path}")) from exc
    if not stat.S_ISDIR(st.st_mode):
        raise ExportError("NOT_DIRECTORY", tr(f"Kein Verzeichnis: {path}", f"Not a folder: {path}"))
    if _IS_WINDOWS and getattr(st, "st_file_attributes", 0) & 0x400:
        raise ExportError("REPARSE_NOT_SUPPORTED", tr(f"Reparse Point: {path}",
                                                      f"Link or junction not allowed: {path}"))


def _validate_target_directory(target: Path) -> Path:
    if not isinstance(target, Path):
        raise ExportError("BAD_TARGET")
    raw = str(target)
    if not os.path.isabs(raw):
        raise ExportError("BAD_TARGET", tr("Ziel muss absolut sein",
                                           "The target path must be absolute"))
    if raw.startswith("\\\\") or raw.startswith("//"):
        raise ExportError("UNC_NOT_SUPPORTED", tr("UNC-Pfade werden nicht unterstuetzt",
                                                  "Network (UNC) paths are not supported"))
    stripped = raw[2:] if _IS_WINDOWS and len(raw) >= 2 and raw[1] == ":" else raw
    if ":" in stripped:
        raise ExportError("ADS_NOT_SUPPORTED", tr("Alternate Data Streams nicht unterstuetzt",
                                                  "Alternate data streams are not supported"))
    _ensure_directory(target)
    return Path(os.path.realpath(raw))


def _target_token(target: Path) -> str:
    """Stable project-relative handle for the target; never leaks an absolute
    filesystem path into the database or the manifest."""
    canonical = os.path.normcase(os.path.realpath(str(target)))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _logical_target_id(target: Path, kind: str) -> str:
    token = _target_token(target)[:24]
    return f"tgt-{token}-{kind}"


# ---------------------------------------------------------------------------
# Candidate/revision resolution via library
# ---------------------------------------------------------------------------

def _library_detail(p: Project, candidate_id: str) -> dict:
    from .library import detail
    if not isinstance(candidate_id, str) or not _UUID_RE.match(candidate_id):
        raise ExportError("BAD_CANDIDATE_ID")
    try:
        dto = detail(p, candidate_id)
    except StoreError:
        raise
    except ValueError as exc:
        raise ExportError(str(exc) or "CANDIDATE_ERROR") from exc
    if not isinstance(dto, dict):
        raise ExportError("LIBRARY_BAD_DTO")
    return dto


def _warning_ids_of(dto: dict) -> list[str]:
    value = dto.get("warnings")
    if value is None:
        return []
    if not isinstance(value, list):
        raise ExportError("BAD_WARNINGS")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ExportError("BAD_WARNINGS")
        out.append(item)
    return sorted(out)


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _current_revision_row(p: Project, candidate_id: str) -> sqlite3.Row | None:
    return p.db.execute(
        "SELECT c.id AS candidate_id, c.current_revision_id AS revision_id, "
        "c.state_version AS state_version, c.assignment_id AS assignment_id, "
        "c.lifecycle AS lifecycle, r.track_id AS track_id, r.start_frame, "
        "r.end_frame_exclusive, r.recipe_hash, r.revision_no "
        "FROM candidate c LEFT JOIN revision r ON r.id=c.current_revision_id "
        "WHERE c.id=?",
        (candidate_id,),
    ).fetchone()


def _latest_review(p: Project, candidate_id: str, revision_id: str) -> dict | None:
    row = p.db.execute(
        "SELECT decision_no, decision, acknowledged_warning_ids_json, created_at "
        "FROM review_decision WHERE candidate_id=? AND revision_id=? "
        "ORDER BY decision_no DESC LIMIT 1",
        (candidate_id, revision_id),
    ).fetchone()
    if row is None:
        return None
    try:
        ack = json.loads(row["acknowledged_warning_ids_json"])
    except ValueError as exc:
        raise ExportError("BAD_REVIEW_JSON") from exc
    if not isinstance(ack, list) or not all(isinstance(a, str) for a in ack):
        raise ExportError("BAD_REVIEW_JSON")
    return {
        "decision_no": int(row["decision_no"]),
        "decision": row["decision"],
        "ack": ack,
        "created_at": row["created_at"],
    }


def _current_qc_warnings(p: Project, revision_id: str) -> list[dict]:
    """Latest QC row per (code) for the current revision, restricted to
    review-relevant severities. Hard issues block; review/info/info-only
    are exposed for ack comparison."""
    rows = p.db.execute(
        "SELECT code, severity, checked_at FROM qc_result WHERE revision_id=? "
        "ORDER BY checked_at DESC, code",
        (revision_id,),
    ).fetchall()
    seen: dict[str, dict] = {}
    for row in rows:
        code = row["code"]
        if code in seen:
            continue
        seen[code] = {"code": code, "severity": row["severity"], "checked_at": row["checked_at"]}
    return list(seen.values())


def _artifact_for_revision(p: Project, revision_id: str) -> sqlite3.Row | None:
    return p.db.execute(
        "SELECT id, owner_id, relative_audio_path, relative_sidecar_path, "
        "audio_hash, sidecar_hash, size_bytes, format_fingerprint, state "
        "FROM artifact WHERE owner_type='revision' AND owner_id=? "
        "AND artifact_role='pcm_master' AND state='published' "
        "ORDER BY created_at DESC LIMIT 1",
        (revision_id,),
    ).fetchone()


def _qc_severities(p: Project, revision_id: str) -> dict[str, str]:
    rows = p.db.execute(
        "SELECT code, severity FROM qc_result WHERE revision_id=? "
        "ORDER BY checked_at DESC",
        (revision_id,),
    ).fetchall()
    out: dict[str, str] = {}
    for row in rows:
        out.setdefault(row["code"], row["severity"])
    return out


# ---------------------------------------------------------------------------
# Format profile (derived from the verified sidecar output metadata; WAV24 /
# 48 kHz / native channels stays the reference policy for unchanged items)
# ---------------------------------------------------------------------------

def _format_policy() -> dict:
    """Reference default format for product export. Every element is included
    in the format hash; item-level exports derive the actual policy from the
    verified sidecar output metadata (container/codec/rate/channels)."""
    return {
        "schema": "export-format-v1",
        "container": "wav",
        "codec": "pcm_s24le",
        "sample_rate": 48000,
        "channels": "native",
    }


def _format_hash(policy: dict) -> str:
    raw = json.dumps(policy, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _policy_from_sidecar(data: dict) -> tuple[dict, dict]:
    """Derive the item format policy from the *verified* sidecar output.

    Supported: WAV/FLAC, 16/24 bit (codec ``pcm_s16le``/``pcm_s24le``/``flac``),
    any positive sample rate, 1..32 channels. The channel hint keeps the
    historical ``"native"`` label unless the sidecar names ``"mono"``.
    Returns ``(policy, output)``; raises :class:`ExportError` on unsupported
    or missing values instead of assuming a default.
    """
    output = data.get("output")
    if not isinstance(output, dict):
        raise ExportError("SIDECAR_OUTPUT")
    container = output.get("container")
    codec = output.get("codec")
    if container not in ("wav", "flac") or not isinstance(codec, str):
        raise ExportError("SIDECAR_FORMAT")
    bits = output.get("bits")
    if not isinstance(bits, int) or isinstance(bits, bool) or bits not in (16, 24):
        raise ExportError("SIDECAR_FORMAT")
    if container == "wav":
        if codec != f"pcm_s{bits}le":
            raise ExportError("SIDECAR_FORMAT")
    elif codec != "flac":
        raise ExportError("SIDECAR_FORMAT")
    sample_rate = output.get("sample_rate")
    if not isinstance(sample_rate, int) or isinstance(sample_rate, bool) or sample_rate <= 0:
        sample_rate = None
    if sample_rate is None:
        raise ExportError("SIDECAR_FORMAT")
    channels = output.get("channels")
    if not isinstance(channels, int) or isinstance(channels, bool) or not 1 <= channels <= 32:
        raise ExportError("SIDECAR_CHANNELS")
    hint = "mono" if channels == 1 else "native"
    policy = {
        "schema": "export-format-v1",
        "container": container,
        "codec": codec,
        "bits": bits,
        "sample_rate": sample_rate,
        "channels": hint,
    }
    return policy, output


def _stable_fingerprint(entry: dict) -> str:
    """Deterministic name+audio+sidecar+format+revision technical identity.

    Excludes export time and run id. Includes the actual audio SHA so
    changed bytes are visible in delta classification even with the same
    recipe."""
    payload = {
        "schema": "export-fingerprint-v1",
        "candidate_id": entry["candidate_id"],
        "revision_id": entry["revision_id"],
        "artifact_id": entry["artifact_id"],
        "format_hash": entry["format_hash"],
        "name": entry["name"],
        "audio_sha256": entry["audio_sha256"],
        "sidecar_sha256": entry["sidecar_sha256"],
        "size_bytes": entry["size_bytes"],
        "sidecar_size_bytes": entry["sidecar_size_bytes"],
        "sample_rate": entry["sample_rate"],
        "channels": entry["channels"],
        "frames": entry["frames"],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# Preview payload normalization
# ---------------------------------------------------------------------------

def _validate_zip_name(raw: Any) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or not _ZIP_NAME_RE.fullmatch(raw):
        raise ExportError("BAD_ZIP_NAME")
    if raw.startswith(".") or _RESERVED_RE.match(raw):
        raise ExportError("BAD_ZIP_NAME")
    if len(raw.encode("utf-16-le")) // 2 > _NAME_LIMIT:
        raise ExportError("BAD_ZIP_NAME")
    return raw


def _validate_preview_args(candidate_ids: Any, target: Any, kind: Any, mode: Any,
                           zip_name: Any = None) -> dict:
    if not isinstance(candidate_ids, list) or not candidate_ids:
        raise ExportError("BAD_SELECTION")
    if len(candidate_ids) > _PREVIEW_LIMIT:
        raise ExportError("SELECTION_LIMIT")
    clean_ids: list[str] = []
    seen: set[str] = set()
    for cid in candidate_ids:
        if not isinstance(cid, str) or not _UUID_RE.match(cid):
            raise ExportError("BAD_CANDIDATE_ID")
        if cid in seen:
            raise ExportError("DUPLICATE_CANDIDATE")
        seen.add(cid)
        clean_ids.append(cid)
    if kind not in _KIND:
        raise ExportError("BAD_KIND")
    if mode not in _MODE:
        raise ExportError("BAD_MODE")
    if not isinstance(target, (str, os.PathLike)):
        raise ExportError("BAD_TARGET")
    clean_zip = _validate_zip_name(zip_name)
    if clean_zip is not None and kind != "zip":
        raise ExportError("BAD_ZIP_NAME")
    target_path = Path(target)
    return {"candidate_ids": clean_ids, "target": target_path, "kind": kind,
            "mode": mode, "zip_name": clean_zip}


# ---------------------------------------------------------------------------
# Item resolution (read-only)
# ---------------------------------------------------------------------------

def _blocked_for(dto: dict, *, required_artifact: sqlite3.Row | None,
                 review: dict | None, warnings: dict[str, str],
                 revision_row: sqlite3.Row | None) -> list[dict]:
    blocked: list[dict] = []
    if revision_row is None or revision_row["revision_id"] is None:
        blocked.append({"code": "no_current_revision"})
        return blocked
    if dto.get("decision") != "accepted":
        blocked.append({"code": "not_accepted"})
    if review is None:
        blocked.append({"code": "no_review"})
    elif review["decision"] != "accepted":
        blocked.append({"code": "review_" + str(review["decision"])})
    if required_artifact is None:
        blocked.append({"code": "no_artifact"})
    else:
        if required_artifact["state"] != "published":
            blocked.append({"code": "artifact_" + str(required_artifact["state"])})
        for h in ("audio_hash", "sidecar_hash"):
            if not isinstance(required_artifact[h], str) or not _HEX64.match(required_artifact[h]):
                blocked.append({"code": "artifact_hash"})
                break
    if revision_row is not None and revision_row["lifecycle"] is not None:
        if revision_row["lifecycle"] != "active":
            blocked.append({"code": "retired"})
    # Hard QC blocks unconditionally.
    for code, severity in warnings.items():
        if severity == "hard":
            blocked.append({"code": "hard_qc", "warning_id": code})
            break
    # All review-severity warnings must be acknowledged.
    if review is not None:
        ack = set(review["ack"])
        missing = sorted(code for code, sev in warnings.items()
                         if sev == "review" and code not in ack)
        if missing:
            blocked.append({"code": "unacknowledged_warnings", "warning_ids": missing})
    return blocked


def _file_relative(p: Project, rel: str) -> Path:
    if not isinstance(rel, str) or not rel:
        raise ExportError("BAD_RELATIVE_PATH")
    if os.path.isabs(rel) or rel.startswith("/") or rel.startswith("\\"):
        raise ExportError("ABSOLUTE_RELATIVE_PATH")
    token_parts = rel.replace("\\", "/").split("/")
    if any(part in ("", ".", "..") for part in token_parts):
        raise ExportError("PATH_TRAVERSAL")
    return p.root / Path(*token_parts)


def _verify_artifact_pair(p: Project, tools: dict, artifact_id: str) -> dict:
    """Verify an artifact through the rendering layer.

    ``rendering.verify_artifact`` performs a full recipe replay through
    ``render_media.verify_render`` and therefore needs the parent track to be
    present and byte-intact. That is the authoritative check for
    candidates produced by the real pipeline. If the replay surface is not
    available (e.g. the source track PCM is not resolvable) the helper
    raises ``ValueError``; callers must treat that as a blocked artifact.
    """
    from .rendering import verify_artifact
    key = _verification_key(p, tools, artifact_id)
    if key is not None:
        with _VERIFIED_LOCK:
            hit = _VERIFIED.get(key)
            if hit is not None:
                _VERIFIED.move_to_end(key)
                return dict(hit)
    verified = verify_artifact(p, tools, artifact_id)
    if key is not None and _verification_key(p, tools, artifact_id) == key:
        with _VERIFIED_LOCK:
            _VERIFIED[key] = dict(verified)
            while len(_VERIFIED) > _VERIFIED_MAX:
                _VERIFIED.popitem(last=False)
    return verified


_VERIFIED_MAX = 20_000
_VERIFIED: OrderedDict[tuple, dict] = OrderedDict()
_VERIFIED_LOCK = Lock()


def _verification_key(p: Any, tools: Mapping[str, Any], artifact_id: str) -> tuple | None:
    """Everything a successful verification depended on, or ``None``.

    A preview verifies each clip with FFprobe and FFmpeg. The start that follows
    sees the same files and must not launch them again. The key holds the
    recorded hashes plus the file identities (inode, size, times) of the clip,
    its sidecar and the parent track. The bytes that are really copied are
    still hashed against the database on every export.
    """
    try:
        def stamp(relative: str) -> tuple:
            st = os.stat(p.root / relative)
            return (relative, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)

        query = ("SELECT relative_audio_path, relative_sidecar_path, audio_hash, "
                 "sidecar_hash, size_bytes, state, tech_json FROM artifact WHERE id=?")
        art = p.db.execute(query, (artifact_id,)).fetchone()
        track = p.db.execute("SELECT artifact_id FROM track WHERE id=?",
                             (json.loads(art["tech_json"])["track_id"],)).fetchone()
        parent = p.db.execute(query, (track["artifact_id"],)).fetchone()
        parts: list[Any] = [str(p.root), artifact_id, str(tools["ffmpeg"]), str(tools["ffprobe"])]
        for row in (art, parent):
            parts += [row["audio_hash"], row["sidecar_hash"], row["size_bytes"], row["state"],
                      stamp(row["relative_audio_path"]), stamp(row["relative_sidecar_path"])]
        return tuple(parts)
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError, sqlite3.Error):
        return None


def _export_name(p: Project, candidate_id: str) -> str:
    """Current name of the clip (its reservation), not the rendered file's.

    The artifact folder keeps the name used at render time; a later rename only
    changes the reservation and takes effect here.
    """
    from .cuts import _candidate_name
    return _candidate_name(p.db, candidate_id)


def _resolve_pair(p: Project, tools: dict, dto: dict, artifact: sqlite3.Row,
                  revision_row: sqlite3.Row) -> dict:
    verified = _verify_artifact_pair(p, tools, artifact["id"])
    audio_path = Path(verified["audio"])
    sidecar_path = Path(verified["sidecar"])
    _ensure_regular(audio_path)
    _ensure_regular(sidecar_path)
    audio_sha = verified.get("sha256") or _sha256_file(audio_path)
    sidecar_sha = verified.get("sidecar_sha256") or _sha256_file(sidecar_path)
    if audio_sha != artifact["audio_hash"]:
        raise ExportError("AUDIO_HASH_MISMATCH")
    if sidecar_sha != artifact["sidecar_hash"]:
        raise ExportError("SIDECAR_HASH_MISMATCH")
    if audio_path.parent != sidecar_path.parent:
        raise ExportError("PAIR_DIRECTORY_MISMATCH")
    if sidecar_path.name != audio_path.name + ".provenance.json":
        raise ExportError("SIDECAR_NAME_BINDING")
    name = _export_name(p, dto["candidate_id"])
    if not _PAIR_NAME_RE.match(name.lower()):
        raise ExportError("BAD_AUDIO_NAME")
    mf.check_pair_names(name)
    format_policy, output = _policy_from_sidecar(_read_sidecar(sidecar_path))
    expected_ext = "." + format_policy["container"]
    if not name.lower().endswith(expected_ext):
        raise ExportError("BAD_AUDIO_NAME")
    sample_rate = int(output["sample_rate"])
    channels = int(output["channels"])
    return {
        "candidate_id": dto["candidate_id"],
        "revision_id": revision_row["revision_id"],
        "artifact_id": artifact["id"],
        "format_hash": _format_hash(format_policy),
        "sample_rate": sample_rate,
        "channels": channels,
        "frames": int(output["frames"]),
        "name": name,
        "path": name,
        "audio_sha256": audio_sha,
        "sidecar_sha256": sidecar_sha,
        "size_bytes": audio_path.stat().st_size,
        "sidecar_size_bytes": sidecar_path.stat().st_size,
        "stable_fingerprint": "",
        "action": "new",
        "recipe_replay": (verified.get("verification") or {}).get("recipe_replay"),
    }


def _read_sidecar(sidecar_path: Path) -> dict:
    """Read the immutable sidecar bound to the audio as a strict JSON object."""
    try:
        raw = sidecar_path.read_bytes()
    except OSError as exc:
        raise ExportError("SIDECAR_UNREADABLE") from exc
    if len(raw) > 2 * 1024 * 1024:
        raise ExportError("SIDECAR_LIMIT")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise ExportError("SIDECAR_JSON") from exc
    if not isinstance(data, dict):
        raise ExportError("SIDECAR_JSON")
    return data


def _channels_from_sidecar(sidecar_path: Path) -> int:
    """Extract channel count from the immutable sidecar bound to the audio.

    The product sidecar written by ``rendering``/``render_media`` carries the
    actual output format under ``output``; any missing or implausible value
    blocks the pair instead of silently assuming stereo.
    """
    data = _read_sidecar(sidecar_path)
    channels: Any = None
    output = data.get("output")
    if isinstance(output, dict):
        channels = output.get("channels")
    if channels is None:
        track = data.get("track")
        if isinstance(track, dict):
            channels = track.get("channels")
    if channels is None and isinstance(data.get("channels"), int):
        channels = data["channels"]
    if not isinstance(channels, int) or not 1 <= channels <= 32:
        raise ExportError("SIDECAR_CHANNELS")
    return channels


# ---------------------------------------------------------------------------
# Delta classification
# ---------------------------------------------------------------------------

def _classify(current: dict[str, dict], baseline: dict[str, dict],
              *, actual: dict[str, str]) -> list[dict]:
    """Return action rows for every new candidate in ``current``.

    ``baseline`` maps candidate_id -> {path_key, logical_path, format_hash,
    stable_fingerprint}. Files present in ``current`` labels:
      * no baseline entry                  -> new
      * baseline is current bytes          -> unchanged (skip write)
      * baseline has drifted bytes         -> changed (rewrite)
      * baseline path differs from current -> renamed (write new)
      * baseline file externally changed   -> conflict (block)
    """
    actions: list[dict] = []
    for cid, new in current.items():
        old = baseline.get(cid)
        if old is None:
            actions.append({"candidate_id": cid, "action": "new"})
            continue
        state = actual.get(cid)
        if state == "conflict":
            actions.append({"candidate_id": cid, "action": "conflict"})
            continue
        if state == "missing":
            actions.append({"candidate_id": cid, "action": "changed"})
            continue
        if old["logical_path"] != new["name"]:
            actions.append({"candidate_id": cid, "action": "renamed"})
            continue
        if old["stable_fingerprint"] != new["stable_fingerprint"]:
            actions.append({"candidate_id": cid, "action": "changed"})
            continue
        if old["audio_sha256"] != new["audio_sha256"]:
            actions.append({"candidate_id": cid, "action": "changed"})
            continue
        actions.append({"candidate_id": cid, "action": "unchanged"})
    return actions


def _resolve_baseline_state(p: Project, baseline: dict[str, dict],
                            kind: str) -> dict[str, str]:
    """Return actual-file state per candidate_id: valid | missing | conflict.

    For each baseline entry we resolve the actual committed physical file
    by combining the run's ``published_physical_ref`` (never absolute) with
    its ``target_root_absolute``. Missing or unexpected bytes are reported
    honestly. A folder run exposes ``ref/<name>``; a zip run exposes
    ``ref`` itself. A pair with one half missing counts as ``missing`` so the
    next export delivers it again.
    """
    if not baseline:
        return {}
    states: dict[str, str] = {}
    per_run: dict[str, dict] = {}
    archives: dict[Path, dict[str, str]] = {}
    for cid, row in baseline.items():
        run_id = row["run_id"]
        payload = per_run.get(run_id)
        if payload is None:
            try:
                payload = ledger.load_intent(p, run_id)
            except ledger.LedgerError:
                payload = {}
            per_run[run_id] = payload
        physical: Path | None = None
        phys = payload.get("published_physical_ref")
        root = payload.get("target_root_absolute")
        if isinstance(phys, str) and isinstance(root, str) and phys \
                and not os.path.isabs(phys) and ".." not in Path(phys).parts:
            base = Path(root) / phys
            if kind == "folder":
                candidate = base / row["logical_path"]
                if base.is_dir() and candidate.is_file():
                    physical = candidate
            elif kind == "zip":
                if base.is_file():
                    physical = base
        if physical is None:
            states[cid] = "missing"
            continue
        try:
            _ensure_regular(physical)
        except ExportError:
            states[cid] = "missing"
            continue
        sidecar_name = mf.audio_sidecar_name(row["logical_path"])
        if kind == "zip":
            # A damaged archive is delivered again as a new file; nothing in the
            # old one would be overwritten.
            if physical not in archives:
                archives[physical] = _zip_member_hashes(physical)
            members = archives[physical]
            if members.get(row["logical_path"]) != row["audio_sha256"] or \
                    members.get(sidecar_name) != row["sidecar_sha256"]:
                states[cid] = "missing"
            continue
        sidecar = physical.with_name(sidecar_name)
        if not sidecar.is_file():
            states[cid] = "missing"
        elif _sha256_file(physical) != row["audio_sha256"] or \
                _sha256_file(sidecar) != row["sidecar_sha256"]:
            states[cid] = "conflict"
    return states


def _zip_member_hashes(path: Path) -> dict[str, str]:
    """Actual SHA-256 per readable member; damaged members are left out."""
    out: dict[str, str] = {}
    try:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                h = hashlib.sha256()
                try:
                    with archive.open(info) as fh:
                        while chunk := fh.read(1024 * 1024):
                            h.update(chunk)
                except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError,
                        zlib.error):
                    continue
                out[info.filename] = h.hexdigest()
    except (OSError, zipfile.BadZipFile):
        return {}
    return out


# ---------------------------------------------------------------------------
# Public preview
# ---------------------------------------------------------------------------

def status(p: Project, tools: dict, q: dict) -> dict:
    """Read-only status of an interrupted folder/ZIP delivery.

    The response deliberately carries no absolute target path. It is used by
    the UI to offer recovery even when no accepted candidate is left, because
    ``export.start`` cannot be reached in that situation.
    """
    kind = q.get("kind")
    if kind == "managed":
        from . import export_managed
        return export_managed.handle(p, tools, "export.status", q)
    if kind not in ("folder", "zip"):
        raise ExportError("BAD_KIND")
    target_raw = q.get("target")
    if not isinstance(target_raw, (str, os.PathLike)):
        raise ExportError("BAD_TARGET")
    target = _validate_target_directory(Path(target_raw))
    answer = {"kind": kind, "pending": False, "run_id": None, "state": None}
    if not ledger.schema_ready(p):
        return answer
    token = _target_token(target)
    row = p.db.execute(
        "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? AND kind=?",
        (p.id, token, kind),
    ).fetchone()
    if row is None:
        return answer
    pending = ledger.pending_intent(p, row["id"], kind)
    if pending is None:
        return answer
    return {
        "kind": kind,
        "pending": True,
        "run_id": pending.get("run_id"),
        "state": pending.get("state"),
    }


def handle(p: Project, tools: dict, method: str, q: dict) -> dict:
    if not isinstance(method, str):
        raise ExportError("BAD_METHOD")
    try:
        result = _dispatch(p, tools, method, q)
    except OSError as exc:
        raise _io_error(exc) from exc
    if method == "export.preview" and isinstance(q, dict) and "items" in result:
        return _page_preview(result, q)
    return result


def _page_preview(result: dict, q: dict) -> dict:
    """Return one window of ``items``/``blocked`` plus the totals.

    Hash and counters always cover the whole selection. A few thousand items do
    not fit into one protocol line, so the lists are cut explicitly:
    ``items_total``/``blocked_total`` tell the caller what is not shown.
    """
    offset = q.get("item_offset") or 0
    limit = q.get("item_limit") or _PAGE_LIMIT
    if type(offset) is not int or type(limit) is not int or offset < 0 \
            or not 1 <= limit <= _PAGE_LIMIT:
        raise ExportError("BAD_PAGE")
    items, blocked = result["items"], result["blocked"]
    return {**result,
            "items": items[offset:offset + limit],
            "blocked": blocked[offset:offset + limit],
            "items_total": len(items),
            "blocked_total": len(blocked),
            "item_offset": offset}


def _dispatch(p: Project, tools: dict, method: str, q: dict) -> dict:
    if method == "export.status":
        return status(p, tools, q)
    if method in ("export.preview", "export.start", "export.verify", "export.recover"):
        if isinstance(q, dict) and q.get("kind") == "managed":
            # Managed mode lives in its own module; import lazily so a customer
            # without the managed extension can still preview/export folders.
            # The managed handler receives the ordinary method name and the
            # same request payload.
            from . import export_managed
            return export_managed.handle(p, tools, method, q)
        if method == "export.preview":
            return preview(p, tools, q)
        if method == "export.start":
            return start(p, tools, q)
        if method == "export.verify":
            return verify(p, tools, q)
        return recover(p, tools, q)
    raise ExportError("UNKNOWN_METHOD")


METHODS = ("export.preview", "export.start", "export.verify", "export.recover", "export.status")


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------

def preview(p: Project, tools: dict, q: dict) -> dict:
    args = _validate_preview_args(
        q.get("candidate_ids"), q.get("target"), q.get("kind"), q.get("mode"),
        q.get("zip_name"),
    )
    if args["kind"] == "managed":
        from . import export_managed
        return export_managed.handle(p, tools, "export.preview", q)
    target = _validate_target_directory(args["target"])
    kind = args["kind"]
    mode = args["mode"]

    if mode == "full":
        # Ein bewusst angefordeter Voll-Export erzeugt einen vollstaendigen
        # neuen Lauf. Eine bestehende Baseline darf ihn weder auf "unchanged"
        # reduzieren noch mit NOTHING_TO_EXPORT blockieren (Masterplan 12.4).
        baseline: dict[str, dict] = {}
        actual: dict[str, str] = {}
        target_id: str | None = None
    elif not ledger.schema_ready(p):
        # First-ever preview: no ledger rows yet. This is allowed and yields
        # an empty baseline. ``export.start`` will create the tables.
        baseline = {}
        actual = {}
        target_id = None
    else:
        token = _target_token(target)
        row = p.db.execute(
            "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? AND kind=?",
            (p.id, token, kind),
        ).fetchone()
        target_id = row["id"] if row is not None else None
        try:
            baseline = ledger.baseline_map(p, target_id) if target_id else {}
            actual = _resolve_baseline_state(p, baseline, kind) if target_id else {}
        except ledger.LedgerError as exc:
            raise ExportError("LEDGER_CORRUPT", str(exc)) from exc

    items: list[dict] = []
    blocked: list[dict] = []
    selected_current: dict[str, dict] = {}
    selected_dtos: dict[str, dict] = {}

    for cid in args["candidate_ids"]:
        try:
            dto = _library_detail(p, cid)
        except (ValueError, StoreError) as exc:
            blocked.append({
                "candidate_id": cid,
                "code": _error_code(exc, "candidate_error"),
            })
            continue
        revision_row = _current_revision_row(p, cid)
        revision_id = revision_row["revision_id"] if revision_row else None
        if revision_id is None:
            blocked.append({"candidate_id": cid, "code": "no_current_revision"})
            continue
        review = _latest_review(p, cid, revision_id)
        qc = _qc_severities(p, revision_id)
        artifact = _artifact_for_revision(p, revision_id)
        reasons = _blocked_for(dto, required_artifact=artifact, review=review,
                               warnings=qc, revision_row=revision_row)
        if reasons:
            blocked.append({"candidate_id": cid, "reasons": reasons})
            continue
        assert artifact is not None and review is not None
        try:
            resolved = _resolve_pair(p, tools, dto, artifact, revision_row)
        except ExportError as exc:
            blocked.append({"candidate_id": cid, "reasons": [{"code": exc.code}]})
            continue
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            # One clip that cannot be verified must not stop the others, and
            # the user needs the actual reason.
            blocked.append({"candidate_id": cid, "reasons": [
                {"code": _error_code(exc, "verification_failed")}
            ]})
            continue
        item = {k: v for k, v in resolved.items() if not k.startswith("_")}
        item["action"] = "new"
        item["acl_ok"] = True
        item["decision"] = dto.get("decision")
        item["state_version"] = dto.get("state_version")
        items.append(item)
        selected_current[cid] = item
        selected_dtos[cid] = dto

    # Set stable fingerprints before delta classification.
    for item in items:
        item["stable_fingerprint"] = _stable_fingerprint(item)

    # Delta classification against baseline.
    classifications = _classify(selected_current, baseline, actual=actual)
    by_cid = {row["candidate_id"]: row["action"] for row in classifications}
    for item in items:
        action = by_cid.get(item["candidate_id"], "new")
        item["action"] = action
        if action == "conflict":
            blocked.append({"candidate_id": item["candidate_id"],
                            "reasons": [{"code": "baseline_conflict"}]})

    # Name collision detection (case-insensitive) across selected items, and
    # also against retained baseline names of candidates not selected.
    names: dict[str, str] = {}
    for item in items:
        if item["action"] == "unchanged":
            continue
        key = item["name"].casefold()
        if key in names:
            blocked.append({
                "candidate_id": item["candidate_id"],
                "reasons": [{"code": "name_collision", "other": names[key]}],
            })
            continue
        names[key] = item["candidate_id"]
    retained_names: dict[str, str] = {}
    for cid, base in baseline.items():
        if cid in selected_current:
            continue
        retained_names[base["path_key"]] = cid
    for item in items:
        if item["action"] == "unchanged":
            continue
        key = item["name"].casefold()
        if key in retained_names:
            blocked.append({
                "candidate_id": item["candidate_id"],
                "reasons": [{"code": "name_collision_retained",
                             "other": retained_names[key]}],
            })

    # Full deltas bind to a specific format; no cross-format assumptions.
    # Each item carries its actual (sidecar-derived) format hash; the preview
    # fingerprint covers those values individually so cross-format changes are
    # always visible and stale previews are rejected.
    fingerprint_doc = _fingerprint_doc(
        items, blocked, kind, mode, p.id,
        target_token=_target_token(target),
        logical_target_id=_logical_target_id(target, kind),
        zip_name=args["zip_name"],
    )
    preview_hash = _preview_hash(fingerprint_doc)
    blocked_ids = {b.get("candidate_id") for b in blocked if b.get("candidate_id")}
    eligible_ids = [i["candidate_id"] for i in items
                    if i["action"] not in ("conflict", "unchanged")
                    and i["candidate_id"] not in blocked_ids]
    plan_count = len(eligible_ids)
    eligible_set = set(eligible_ids)
    problems = _target_problems(
        target, kind, args["zip_name"],
        [i["name"] for i in items if i["candidate_id"] in eligible_set],
    ) if plan_count else []

    return {
        "preview_hash": preview_hash,
        "count": plan_count,
        "items": items,
        "blocked": blocked,
        "kind": kind,
        "mode": mode,
        "target_token": _target_token(target),
        "logical_target_id": _logical_target_id(target, kind),
        "would_create": _would_create_name(target, kind, args["zip_name"]),
        "unchanged_count": sum(1 for i in items if i["action"] == "unchanged"),
        "eligible_count": plan_count,
        "selected_count": len(args["candidate_ids"]),
        "problems": problems,
    }


def _long_paths_enabled() -> bool:
    if not _IS_WINDOWS:
        return True
    try:
        import ctypes
        return bool(ctypes.WinDLL("ntdll").RtlAreLongPathsEnabled())
    except (AttributeError, OSError):
        return False


def _path_problem(paths: list[Path]) -> dict | None:
    """Files longer than the system limit fail halfway; say so beforehand."""
    if _long_paths_enabled() or not paths:
        return None
    longest = max(len(str(path).encode("utf-16-le")) // 2 for path in paths)
    if longest <= 259:
        return None
    return {"code": "PATH_TOO_LONG",
            "message": tr(f"Der laengste Dateipfad waere {longest} Zeichen lang; Windows "
                          "erlaubt hier 259. Bitte einen kuerzeren Zielpfad waehlen.",
                          f"The longest file path would be {longest} characters; Windows allows "
                          "259 here. Please choose a shorter target path.")}


def _target_problems(target: Path, kind: str, zip_name: str | None,
                     names: list[str]) -> list[dict]:
    """Conditions of the target itself that would make ``export.start`` fail."""
    problems: list[dict] = []
    if kind == "zip" and zip_name is not None and os.path.lexists(target / zip_name):
        problems.append({
            "code": "TARGET_NAME_TAKEN",
            "message": tr(f"Im Ziel gibt es bereits \u201e{zip_name}\u201c.",
                          f"The target already contains \u201c{zip_name}\u201d."),
            "name": zip_name,
            "suggestion": _free_zip_name(target, zip_name),
        })
    staging = target / (_STAGING_PREFIX + "0" * 12)
    paths = [staging / "build" / mf.audio_sidecar_name(name) for name in names]
    if kind == "zip":
        ref = zip_name or "foley-export-00000000T000000Z-00000000.zip"
        paths.append(staging / _staged_zip_name(ref))
    else:
        paths += [target / "foley-export-00000000T000000Z-00000000"
                  / mf.audio_sidecar_name(name) for name in names]
    too_long = _path_problem(paths)
    if too_long is not None:
        problems.append(too_long)
    return problems


def _free_zip_name(target: Path, zip_name: str) -> str:
    """Dated variant of a taken ZIP name that does not exist yet."""
    stem = zip_name[:-4]
    day = datetime.now().strftime("%Y-%m-%d")
    for number in range(1, 10_000):
        suffix = f"_{day}" + (f"_{number}" if number > 1 else "") + ".zip"
        name = stem[:_NAME_LIMIT - len(suffix)] + suffix
        if not os.path.lexists(target / name):
            return name
    return "foley-export-" + uuid.uuid4().hex + ".zip"


def _raise_problems(preview_result: dict) -> None:
    for problem in preview_result.get("problems") or []:
        raise ExportError(problem["code"], problem.get("message", ""),
                          **{k: v for k, v in problem.items() if k not in ("code", "message")})


def _fingerprint_doc(items: list[dict], blocked: list[dict],
                     kind: str, mode: str, project_id: str,
                     *, target_token: str, logical_target_id: str,
                     zip_name: str | None = None) -> dict:
    core = {
        "schema": "export-preview-v3",
        "project_id": project_id,
        "target_token": target_token,
        "logical_target_id": logical_target_id,
        "kind": kind,
        "mode": mode,
        "zip_name": zip_name if kind == "zip" else None,
        "format_policy": _format_policy(),
        "items": [
            {
                "candidate_id": i["candidate_id"],
                "revision_id": i["revision_id"],
                "artifact_id": i["artifact_id"],
                "state_version": i.get("state_version"),
                "stable_fingerprint": i["stable_fingerprint"],
                "format_hash": i["format_hash"],
                "sample_rate": i["sample_rate"],
                "channels": i["channels"],
                "audio_sha256": i["audio_sha256"],
                "sidecar_sha256": i["sidecar_sha256"],
                "name": i["name"],
                "action": i["action"],
            }
            for i in sorted(items, key=lambda x: x["candidate_id"])
        ],
        "blocked": [
            {"candidate_id": b.get("candidate_id"),
             "reasons": b.get("reasons", [{"code": b.get("code")}])}
            for b in sorted(blocked, key=lambda x: str(x.get("candidate_id")))
        ],
    }
    return core


def _preview_hash(doc: dict) -> str:
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _would_create_name(target: Path, kind: str, zip_name: str | None = None) -> str:
    if kind == "zip" and zip_name is not None:
        return zip_name
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = "-" + uuid.uuid4().hex[:8]
    base = "foley-export-" + ts + suffix
    if kind == "zip":
        return base + ".zip"
    return base


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------

def start(p: Project, tools: dict, q: dict) -> dict:
    if not isinstance(q.get("mutation_token"), str) or not q["mutation_token"]:
        raise ExportError("BAD_TOKEN")
    args = _validate_preview_args(
        q.get("candidate_ids"), q.get("target"), q.get("kind"), q.get("mode"),
        q.get("zip_name"),
    )
    target = _validate_target_directory(args["target"])
    fingerprint = q.get("preview_hash")
    if not isinstance(fingerprint, str) or not _HEX64.match(fingerprint):
        raise ExportError("BAD_PREVIEW_HASH")
    # Replay resolution must happen BEFORE any preview recomputation: a
    # committed run has already changed the baseline, so recomputing the
    # preview would no longer match the original hash. A prior receipt for
    # this exact token/method/payload is authoritative.
    replay = _lookup_receipt(p, q["mutation_token"], args, target, fingerprint)
    if replay is not None:
        return replay
    # Compute the current expected preview hash, read-only, then compare under
    # the guard. Any drift between preview and start is a hard stale error.
    expected_q = {
        "candidate_ids": args["candidate_ids"],
        "target": str(target),
        "kind": args["kind"],
        "mode": args["mode"],
    }
    if args.get("zip_name") is not None:
        expected_q["zip_name"] = args["zip_name"]
    expected = preview(p, tools, expected_q)
    if expected["preview_hash"] != fingerprint:
        raise ExportError("STALE_PREVIEW")
    if expected["count"] == 0 and expected.get("blocked"):
        raise ExportError("NOTHING_TO_EXPORT", blocked=expected["blocked"])

    params = {
        "candidate_ids": args["candidate_ids"],
        "target_token": _target_token(target),
        "kind": args["kind"],
        "mode": args["mode"],
        "preview_hash": fingerprint,
    }
    if args.get("zip_name") is not None:
        params["zip_name"] = args["zip_name"]

    # Any pending intent for this target blocks a new start; recovery must be
    # explicitly resolved first. This pre-check uses the same target/kind
    # lookup as ``preview`` and stays read-only.
    if ledger.schema_ready(p):
        try:
            token = _target_token(target)
            row = p.db.execute(
                "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? AND kind=?",
                (p.id, token, args["kind"]),
            ).fetchone()
            if row is not None:
                pending = ledger.pending_intent(p, row["id"], args["kind"])
                if pending is not None:
                    raise ExportError("DELIVERY_PENDING", run_id=pending.get("run_id"))
        except ledger.LedgerError as exc:
            raise ExportError("LEDGER_CORRUPT", str(exc)) from exc

    # If there were no changes (all unchanged) we return early without a run.
    if expected["count"] == 0:
        if not any(b.get("reasons") for b in expected["blocked"]) and \
                expected["unchanged_count"] > 0 and args["mode"] == "delta":
            return {
                "run_id": None,
                "count": 0,
                "verified": True,
                "name": None,
                "status": "no_changes",
            }
        raise ExportError("NOTHING_TO_EXPORT", blocked=expected["blocked"])
    _raise_problems(expected)

    # ---------------------------------------------------------------------
    # Build the plan into a private staging directory. All expensive work
    # (hashing, copying, ZIP creation, verification) happens OUTSIDE the
    # mutation. The mutation itself is limited to intent registration and
    # the final commit.
    # ---------------------------------------------------------------------
    plan = _build_plan(expected)

    run_folder_name = _would_create_name(target, args["kind"], args["zip_name"])
    final_path = target / run_folder_name
    try:
        final_path.lstat()
        raise ExportError("TARGET_NAME_TAKEN")
    except FileNotFoundError:
        pass

    staging_root = _make_staging_root(target)
    staged_dir = staging_root / "build"
    # While the journal holds an open intent the staging belongs to recovery.
    # In every other case a failed run must not leave playable, possibly
    # partial files in the user's folder.
    intent_open = False
    try:
        staged_dir.mkdir()
        entries = _materialize_plan(p, tools, plan, staged_dir)
        result_run_id = str(uuid.uuid4())
        manifest_doc = mf.build(
            {
                "run_id": result_run_id,
                "project_id": p.id,
                "target_id": result_run_id,
                "logical_target_id": expected["logical_target_id"],
                "delivery_kind": args["kind"],
                "mode": args["mode"],
                "created_at": _now(),
            },
            entries,
        )
        manifest_bytes = mf.dumps(manifest_doc)
        manifest_path = staged_dir / mf.MANIFEST_NAME
        with open(manifest_path, "xb") as fh:
            fh.write(manifest_bytes)
            fh.flush()
            os.fsync(fh.fileno())

        # Verify exact staging contents (ZIP + exact member set).
        verify_payload = verify_export(staged_dir)
        if verify_payload.get("status") != "ok" or verify_payload.get("warnings"):
            raise ExportError("STAGE_VERIFY_FAILED", report=verify_payload)

        if args["kind"] == "zip":
            staged_zip = staging_root / _staged_zip_name(run_folder_name)
            _build_zip_from_stage(staged_dir, staged_zip, manifest_doc)
            stage_zip_report = verify_export(staged_zip)
            if stage_zip_report.get("status") != "ok":
                raise ExportError("STAGE_VERIFY_FAILED", report=stage_zip_report)
            publication = (staged_zip, final_path, "zip")
        else:
            publication = (staged_dir, final_path, "folder")

        # Register the intent, publish, verify published, commit ledger.
        lineage = _lineage_id(entries, manifest_doc, args["kind"], expected["logical_target_id"])
        final_run_id = result_run_id

        def _mut() -> dict:
            ledger.ensure_schema(p)
            token = _target_token(target)
            target_id = ledger.register_target(
                p,
                project_id=p.id,
                canonical_root_ref=token,
                logical_target_id=expected["logical_target_id"],
                kind=args["kind"],
                now=_now(),
            )
            # Pending may have appeared between preview and now; re-check.
            pending = ledger.pending_intent(p, target_id, args["kind"])
            if pending is not None:
                raise ExportError("DELIVERY_PENDING", run_id=pending["run_id"])
            payload = {
                "run_id": final_run_id,
                "target_id": target_id,
                "project_id": p.id,
                "logical_target_id": expected["logical_target_id"],
                "kind": args["kind"],
                "mode": args["mode"],
                "state": "prepared",
                "preview_hash": fingerprint,
                "target_root_absolute": str(target),
                "published_physical_ref": run_folder_name,
                # Recovery braucht den tatsaechlichen Staging-Ort und die
                # urspruengliche Auswahl, um ohne Raten zu veroeffentlichen
                # oder sauber zurueckzurollen.
                "staging_ref": staging_root.name,
                "candidate_ids": list(args["candidate_ids"]),
                "zip_name": args.get("zip_name"),
                "members": mf.expected_members(manifest_doc),
                "manifest_sha256": mf.sha256_bytes(manifest_bytes),
                "entries": entries,
                "selected_count": expected["selected_count"],
                "created_at": _now(),
                "lineage": lineage,
            }
            ledger.append_intent(p, payload)
            return {"run_id": final_run_id, "target_id": target_id}

        start_result = p.mutate(
            "export.start",
            q["mutation_token"],
            params,
            _mut,
        )
        target_id = start_result["target_id"]
        if start_result["run_id"] != final_run_id:
            # Receipt of an earlier, abandoned call: no intent was written now.
            raise ExportError("MUTATION_TOKEN_REUSED")
        intent_open = True

        def _abandon(reason: str, error: str) -> None:
            nonlocal intent_open

            def _mark() -> dict:
                ledger.transition(p, final_run_id, "prepared", "abandoned",
                                  {"error": error[:200]}, _now())
                return {"abandoned": True}

            with contextlib.suppress(Exception):
                p.mutate("export.start.abandon", q["mutation_token"] + ".rollback",
                         {"run_id": final_run_id, "reason": reason}, _mark)
                intent_open = False

        # Publish the actual bytes (no-replace). Nothing of this run is visible
        # when that fails, so the intent is closed again.
        staged_src, final_dst, publish_kind = publication
        try:
            _publish_no_replace(staged_src, final_dst, kind=publish_kind)
        except ExportError as exc:
            _abandon("publish_refused", exc.code)
            raise
        except OSError as exc:
            _abandon("publish_failed", str(exc))
            raise _io_error(exc, "PUBLISH_FAILED") from exc

        # Re-verify actual published bytes.
        published_report = verify_export(final_dst)
        if published_report.get("status") != "ok":
            _abandon("post_publish_conflict", "post_publish_conflict")
            raise ExportError("POST_PUBLISH_CONFLICT", report=published_report)

        # Commit the ledger.
        def _commit() -> dict:
            payload = ledger.load_intent(p, final_run_id)
            if payload["state"] != "prepared":
                raise ledger.LedgerError("STALE_RUN")
            extra = {"published_verified_at": _now()}
            ledger.transition(p, final_run_id, "prepared", "committed", extra, _now())
            run_full = ledger.load_intent(p, final_run_id)
            ledger.commit_delivery(p, run_full, entries, _now())
            return {
                "committed": True,
                "run_id": final_run_id,
                "name": run_folder_name,
            }

        commit_result = p.mutate(
            "export.start.commit",
            q["mutation_token"] + ".commit",
            {"run_id": final_run_id, "target_id": target_id},
            _commit,
        )

        # Cleanup: private staging is only removed after ledger commit and
        # verification, and never on the path that could still be needed for
        # recovery of a partial folder.
        _cleanup_staging(staging_root)

        return {
            "run_id": final_run_id,
            "count": len(entries),
            "verified": True,
            "name": commit_result.get("name", run_folder_name),
            "status": "ok",
        }
    except BaseException:
        if not intent_open:
            _cleanup_staging(staging_root)
        raise


# ---------------------------------------------------------------------------
# Intent-coordination helpers
# ---------------------------------------------------------------------------

def _lineage_id(entries: list[dict], manifest_doc: dict, kind: str,
                logical_target_id: str) -> str:
    payload = {
        "schema": "delivery-lineage-v1",
        "logical_target_id": logical_target_id,
        "kind": kind,
        "entries": sorted(
            [[e["candidate_id"], e["stable_fingerprint"], e["name"]] for e in entries],
            key=lambda row: row[0],
        ),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# Plan materialization
# ---------------------------------------------------------------------------

def _build_plan(expected: dict) -> list[dict]:
    plan: list[dict] = []
    blocked_ids = {b.get("candidate_id") for b in expected["blocked"] if b.get("candidate_id")}
    for item in expected["items"]:
        action = item["action"]
        if action in ("unchanged", "conflict"):
            continue
        if item["candidate_id"] in blocked_ids:
            continue
        plan.append(item)
    if not plan:
        raise ExportError("NOTHING_TO_EXPORT")
    return plan


def _make_staging_root(target: Path) -> Path:
    base = target / (_STAGING_PREFIX + uuid.uuid4().hex[:12])
    base.mkdir()
    return base


def _lookup_receipt(p: Project, token: str, args: dict, target: Path,
                    fingerprint: str) -> dict | None:
    """Serve an exact replay of ``export.start`` from the store receipt.

    A conflicting payload for the same token is rejected here (before any
    preview recomputation, which would be affected by the already-committed
    baseline). Returns the real saved ``published_physical_ref``/run id when
    the original call committed, otherwise ``None`` so the call proceeds.
    """
    try:
        row = p.db.execute(
            "SELECT method,payload_hash,response_json FROM mutation_receipt "
            "WHERE project_id=? AND token=?",
            (p.id, token),
        ).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    from .store import _payload_hash as _receipt_hash  # single source of truth
    params = {
        "candidate_ids": args["candidate_ids"],
        "target_token": _target_token(target),
        "kind": args["kind"],
        "mode": args["mode"],
        "preview_hash": fingerprint,
    }
    if args.get("zip_name") is not None:
        params["zip_name"] = args["zip_name"]
    expected_hash = _receipt_hash("export.start", p.id, params)
    if row["method"] != "export.start" or row["payload_hash"] != expected_hash:
        raise StoreError("RECEIPT_CONFLICT", tr("Token bereits mit anderem Payload verwendet",
                                                "Token was already used with different data"))
    try:
        saved = json.loads(row["response_json"])
    except ValueError as exc:
        raise StoreError("RECEIPT_CORRUPT", tr("Receipt unlesbar",
                                               "Receipt cannot be read")) from exc
    if not isinstance(saved, dict):
        raise StoreError("RECEIPT_CORRUPT", tr("Receipt unlesbar", "Receipt cannot be read"))
    run_id = saved.get("run_id")
    if not isinstance(run_id, str):
        return None
    try:
        payload = ledger.load_intent(p, run_id)
    except ledger.LedgerError:
        return None
    if payload.get("state") != "committed":
        return None
    name = payload.get("published_physical_ref")
    if not isinstance(name, str):
        name = saved.get("name")
    entries = payload.get("entries") or []
    return {
        "run_id": run_id,
        "count": len(entries),
        "verified": True,
        "name": name,
        "status": "ok",
    }


def _cleanup_staging(staging_root: Path) -> None:
    # Bounded, best-effort cleanup of our own private staging only.
    try:
        shutil.rmtree(staging_root, ignore_errors=True)
    except OSError:
        pass


def _materialize_plan(p: Project, tools: dict, plan: list[dict],
                      staged_dir: Path) -> list[dict]:
    entries: list[dict] = []
    seen_names: set[str] = set()
    for item in plan:
        name = item["name"]
        mf.check_pair_names(name)
        key = name.casefold()
        if key in seen_names:
            raise ExportError("NAME_COLLISION")
        seen_names.add(key)
        audio_dst = staged_dir / name
        sidecar_dst = staged_dir / mf.audio_sidecar_name(name)
        if audio_dst.exists() or sidecar_dst.exists():
            raise ExportError("STAGING_CONFLICT", name=name)
        try:
            verified = _verify_artifact_pair(p, tools, item["artifact_id"])
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise _artifact_error(exc) from exc
        audio_src = Path(verified["audio"])
        sidecar_src = Path(verified["sidecar"])
        _ensure_regular(audio_src)
        _ensure_regular(sidecar_src)
        # Copy with hashing so we can verify bytes we actually publish.
        audio_sha = _copy_hashing(audio_src, audio_dst)
        sidecar_sha = _copy_hashing(sidecar_src, sidecar_dst)
        if audio_sha != item["audio_sha256"]:
            raise ExportError("AUDIO_DRIFT")
        if sidecar_sha != item["sidecar_sha256"]:
            raise ExportError("SIDECAR_DRIFT")
        entries.append({
            "candidate_id": item["candidate_id"],
            "revision_id": item["revision_id"],
            "artifact_id": item["artifact_id"],
            "format_hash": item["format_hash"],
            "sample_rate": item["sample_rate"],
            "channels": item["channels"],
            "frames": item["frames"],
            "name": name,
            "path": name,
            "audio_sha256": audio_sha,
            "sidecar_sha256": sidecar_sha,
            "size_bytes": audio_dst.stat().st_size,
            "sidecar_size_bytes": sidecar_dst.stat().st_size,
            "stable_fingerprint": item["stable_fingerprint"],
            "action": item["action"],
        })
    return entries


def _copy_hashing(src: Path, dst: Path) -> str:
    h = hashlib.sha256()
    with open(src, "rb") as fh_in, open(dst, "xb") as fh_out:
        while chunk := fh_in.read(1024 * 1024):
            h.update(chunk)
            fh_out.write(chunk)
        fh_out.flush()
        os.fsync(fh_out.fileno())
    return h.hexdigest()


def _build_zip_from_stage(staged_dir: Path, out_zip: Path, manifest_doc: dict) -> None:
    # Deterministic store-only archive; no exotic compression.
    members = _stage_member_list(staged_dir)
    with zipfile.ZipFile(out_zip, "x", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for rel in members:
            zf.write(staged_dir / rel, rel)
    # fsync actual archive bytes.
    with open(out_zip, "r+b") as fh:
        os.fsync(fh.fileno())


def _stage_member_list(staged_dir: Path) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for path in sorted(staged_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(staged_dir).as_posix()
        key = mf.member_name(rel)
        if key in seen:
            raise ExportError("NAME_COLLISION")
        seen.add(key)
        out.append(rel)
    return out


# ---------------------------------------------------------------------------
# No-replace publication
# ---------------------------------------------------------------------------

def _same_volume(a: Path, b: Path) -> bool:
    """True when both paths resolve to the same filesystem volume.

    ``os.rename`` is only used across a same-volume pair; a rename across
    volumes silently becomes a (non-atomic, replace-capable) copy/move on
    Windows and must be rejected.
    """
    try:
        return os.stat(os.path.realpath(str(a.parent))).st_dev == \
            os.stat(os.path.realpath(str(b.parent))).st_dev
    except OSError as exc:
        raise ExportError("SAME_VOLUME_REQUIRED") from exc


def _publish_no_replace(staged: Path, final: Path, *, kind: str) -> None:
    if not _same_volume(staged, final):
        raise ExportError("SAME_VOLUME_REQUIRED")
    if final.exists():
        raise ExportError("TARGET_EXISTS")
    if kind == "folder":
        _ensure_directory(staged)
    else:
        _ensure_regular(staged)
    if os.name == "nt":
        _retry_locked(lambda: os.rename(staged, final))
    else:
        if kind == "folder":
            # directory link is not portable; adapt via rename which on POSIX
            # also fails if ``final`` exists.
            os.rename(staged, final)
        else:
            os.link(staged, final, follow_symlinks=False)
            staged.unlink()


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def verify_export(path: Path) -> dict:
    """Independent verification of a published folder or single ZIP.

    Returns a JSON-serialisable report. ``issues`` make it ``invalid``;
    ``warnings`` list files next to the delivery that are not part of it
    (``Thumbs.db``, DAW peak files, notes) and do not. Raises
    :class:`ExportError` when the path is missing.
    """
    if not isinstance(path, Path):
        path = Path(path)
    if not path.exists():
        raise ExportError("PATH_MISSING")
    report: dict[str, Any] = {
        "status": "ok",
        "path_type": None,
        "run_id": None,
        "entries": 0,
        "issues": [],
        "warnings": [],
    }
    try:
        if path.is_dir():
            report["path_type"] = "folder"
            _verify_folder(path, report)
        elif path.is_file() and path.suffix.lower() == ".zip":
            report["path_type"] = "zip"
            _verify_zip(path, report)
        else:
            raise ExportError("NOT_FOLDER_OR_ZIP")
    except ExportError as exc:
        report["status"] = "invalid"
        report["issues"].append({"code": exc.code, "details": exc.details})
        return report
    except (mf.ManifestError, OSError) as exc:
        code = _io_error(exc, "VERIFY_IO_FAILED").code if isinstance(exc, OSError) else exc.code
        report["status"] = "invalid"
        report["issues"].append({"code": code})
        return report
    if report["issues"]:
        report["status"] = "invalid"
    return report


def _verify_folder(root: Path, report: dict) -> None:
    manifest_path = root / mf.MANIFEST_NAME
    _ensure_regular(manifest_path)
    try:
        raw = manifest_path.read_bytes()
    except OSError as exc:
        raise ExportError("MANIFEST_UNREADABLE") from exc
    if len(raw) > mf.MANIFEST_LIMIT:
        raise ExportError("MANIFEST_LIMIT")
    try:
        manifest_doc = mf.parse(raw)
        mf.validate(manifest_doc)
    except mf.ManifestError as exc:
        raise ExportError("MANIFEST_INVALID", str(exc)) from exc
    expected = mf.expected_members(manifest_doc)
    expected[mf.MANIFEST_NAME] = {
        "size_bytes": len(raw),
        "sha256": mf.sha256_bytes(raw),
    }
    mf.check_member_set(list(expected.keys()))
    actual = set()
    for path in root.rglob("*"):
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            if rel not in expected:
                report.setdefault("warnings", []).append(
                    {"code": "unexpected_member", "name": rel})
                continue
            actual.add(rel)
            meta = expected[rel]
            try:
                _ensure_regular(path)
                size = path.stat().st_size
            except (ExportError, OSError):
                report["issues"].append({"code": "member_unreadable", "name": rel})
                continue
            if size != meta["size_bytes"]:
                report["issues"].append({"code": "size_mismatch", "name": rel})
                continue
            try:
                digest = _sha256_file(path)
            except OSError:
                report["issues"].append({"code": "member_unreadable", "name": rel})
                continue
            if digest != meta["sha256"]:
                report["issues"].append({"code": "hash_mismatch", "name": rel})
    for name in expected:
        if name == mf.MANIFEST_NAME:
            continue
        if name not in actual:
            report["issues"].append({"code": "missing_member", "name": name})
    report["run_id"] = manifest_doc["run_id"]
    report["entries"] = len(manifest_doc["entries"])


def _verify_zip(path: Path, report: dict) -> None:
    _ensure_regular(path)
    total = 0
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > _ZIP_MEMBER_LIMIT + 1:
                raise ExportError("ZIP_MEMBER_LIMIT")
            bad = archive.testzip()
            if bad is not None:
                raise ExportError("ZIP_CRC_MISMATCH", name=bad)
            names: list[str] = []
            for entry in entries:
                if entry.file_size > _ZIP_MEMBER_LIMIT_BYTES:
                    raise ExportError("ZIP_MEMBER_SIZE_LIMIT")
                total += entry.file_size
                if total > _ZIP_TOTAL_LIMIT:
                    raise ExportError("ZIP_TOTAL_LIMIT")
                names.append(entry.filename)
                mode = (entry.external_attr >> 16) & 0xFFFF
                if entry.is_dir() or stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                    raise ExportError("ZIP_UNSUPPORTED_MEMBER")
                if entry.flag_bits & 1:
                    raise ExportError("ZIP_ENCRYPTED")
                if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ExportError("ZIP_COMPRESSION")
            mf.check_member_set(names)
            if mf.MANIFEST_NAME not in names:
                raise ExportError("ZIP_NO_MANIFEST")
            raw = _read_zip_member(archive, mf.MANIFEST_NAME, 32 * 1024 * 1024)
            try:
                manifest_doc = mf.parse(raw)
                mf.validate(manifest_doc)
            except mf.ManifestError as exc:
                raise ExportError("MANIFEST_INVALID", str(exc)) from exc
            expected = mf.expected_members(manifest_doc)
            expected[mf.MANIFEST_NAME] = {
                "size_bytes": len(raw),
                "sha256": mf.sha256_bytes(raw),
            }
            if set(names) != set(expected):
                report["issues"].append({"code": "zip_member_set_mismatch"})
            for name, meta in expected.items():
                if name not in names:
                    report["issues"].append({"code": "missing_member", "name": name})
                    continue
                entry = archive.getinfo(name)
                if entry.file_size != meta["size_bytes"]:
                    report["issues"].append({"code": "size_mismatch", "name": name})
                    continue
                h = hashlib.sha256()
                try:
                    with archive.open(entry) as fh:
                        while chunk := fh.read(1024 * 1024):
                            h.update(chunk)
                except (OSError, zipfile.BadZipFile):
                    report["issues"].append({"code": "member_unreadable", "name": name})
                    continue
                if h.hexdigest() != meta["sha256"]:
                    report["issues"].append({"code": "hash_mismatch", "name": name})
            report["run_id"] = manifest_doc["run_id"]
            report["entries"] = len(manifest_doc["entries"])
    except zipfile.BadZipFile as exc:
        raise ExportError("ZIP_CORRUPT") from exc


def _read_zip_member(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    try:
        info = archive.getinfo(name)
    except KeyError as exc:
        raise ExportError("ZIP_NO_MANIFEST") from exc
    if info.file_size > limit:
        raise ExportError("ZIP_MANIFEST_LIMIT")
    with archive.open(info) as fh:
        data = fh.read(limit + 1)
    if len(data) != info.file_size:
        raise ExportError("ZIP_MANIFEST_SIZE")
    return data


# ---------------------------------------------------------------------------
# Recovery helpers (used by verify pipeline)
# ---------------------------------------------------------------------------

def _staged_zip_name(published_ref: str) -> str:
    name = published_ref + ".staged.zip"
    return name if len(name.encode("utf-16-le")) // 2 <= _NAME_LIMIT else "export.staged.zip"


def _staged_source(staging_root: Path, kind: str, published_ref: str) -> Path:
    if kind == "folder":
        return staging_root / "build"
    if kind == "zip":
        return staging_root / _staged_zip_name(published_ref)
    raise ExportError("BAD_KIND")


def _staged_manifest(source: Path, kind: str) -> tuple[bytes, dict]:
    try:
        if kind == "folder":
            if not source.is_dir():
                raise OSError(tr("Staging-Ordner fehlt", "The staging folder is missing"))
            raw = (source / mf.MANIFEST_NAME).read_bytes()
        else:
            if not source.is_file():
                raise OSError(tr("Staging-ZIP fehlt", "The staged ZIP is missing"))
            with zipfile.ZipFile(source) as archive:
                raw = _read_zip_member(archive, mf.MANIFEST_NAME, 32 * 1024 * 1024)
        doc = mf.parse(raw)
        mf.validate(doc)
        return raw, doc
    except (OSError, zipfile.BadZipFile, mf.ManifestError) as exc:
        raise ExportError("STAGE_UNREADABLE", str(exc)[:200]) from exc


def _staging_state(target_path: Path, pending: Mapping[str, Any]) -> tuple[Path | None, str]:
    """Locate the private staging of *pending* and classify its contents.

    Returns (root, "valid"|"invalid"|"missing"). The staging reference is
    stored in new intents. Intents created before that field existed are
    matched by the manifest run_id instead (never by an arbitrary directory).
    """
    run_id = pending.get("run_id")
    kind = pending.get("kind")
    published_ref = pending.get("published_physical_ref")
    manifest_sha = pending.get("manifest_sha256")
    if kind not in ("folder", "zip") or not all(
            isinstance(value, str) and value
            for value in (run_id, published_ref, manifest_sha)):
        return None, "invalid"

    def inspect(root: Path) -> str:
        if root.is_symlink() or not root.is_dir():
            return "missing"
        source = _staged_source(root, kind, published_ref)
        try:
            raw, doc = _staged_manifest(source, kind)
        except ExportError:
            return "invalid"
        if doc.get("run_id") != run_id:
            return "foreign"
        if mf.sha256_bytes(raw) != manifest_sha:
            return "invalid"
        try:
            report = verify_export(source)
        except Exception:
            return "invalid"
        return "valid" if report.get("status") == "ok" else "invalid"

    ref = pending.get("staging_ref")
    if ref is not None:
        if not isinstance(ref, str) or not ref or Path(ref).name != ref:
            return None, "invalid"
        root = target_path / ref
        if root.is_dir():
            state = inspect(root)
            if state == "valid":
                return root, "valid"
            return root, "invalid"
        return None, "missing"

    # Legacy intent without staging_ref: find a staging bundle whose manifest
    # run_id belongs to this pending intent.
    try:
        roots = sorted(target_path.iterdir(), key=lambda entry: entry.name)
    except OSError:
        return None, "missing"
    for root in roots:
        if (not root.is_dir() or root.is_symlink()
                or not root.name.startswith(_STAGING_PREFIX)):
            continue
        source = _staged_source(root, kind, published_ref)
        try:
            raw, doc = _staged_manifest(source, kind)
        except ExportError:
            continue
        if doc.get("run_id") != run_id:
            continue
        if mf.sha256_bytes(raw) != manifest_sha:
            return root, "invalid"
        try:
            report = verify_export(source)
        except Exception:
            return root, "invalid"
        return root, ("valid" if report.get("status") == "ok" else "invalid")
    return None, "missing"


def recover_target(p: Project, target: Path, kind: str) -> dict:
    """Resolve a pending intent for a concrete target/kind.

    Decision matrix (see §12.2):
      * final valid, ledger committed  -> nothing to do
      * final valid, ledger prepared   -> adopt as historical if it matches
        the intent, else conflict
      * final absent, staging valid    -> return 'publish_after_guard'
      * final conflict or unexpected   -> 'conflict', preserve everything
    """
    if kind not in _KIND:
        raise ExportError("BAD_KIND")
    target_path = _validate_target_directory(target)
    if not ledger.schema_ready(p):
        return {"action": "no_ledger"}
    token = _target_token(target_path)
    row = p.db.execute(
        "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? AND kind=?",
        (p.id, token, kind),
    ).fetchone()
    if row is None:
        return {"action": "no_pending"}
    pending = ledger.pending_intent(p, row["id"], kind)
    if pending is None:
        return {"action": "no_pending"}
    final_path = target_path / pending["published_physical_ref"]
    try:
        state = _classify_published(pending, final_path, kind)
    except ExportError as exc:
        return {"action": "conflict", "run_id": pending["run_id"], "code": exc.code}
    if state == "valid":
        # Byte match: adopt as historical (never resurrect review status).
        return {"action": "adopt_historical", "run_id": pending["run_id"]}
    if state == "absent":
        staging_root, staging_state = _staging_state(target_path, pending)
        if staging_state == "valid":
            return {"action": "publish_after_guard", "run_id": pending["run_id"],
                    "staging": str(staging_root)}
        if staging_state == "invalid":
            return {"action": "incomplete_preserve", "run_id": pending["run_id"]}
        return {"action": "abandon", "run_id": pending["run_id"]}
    return {"action": "conflict", "run_id": pending["run_id"]}


def _classify_published(intent_payload: dict, final_path: Path, kind: str) -> str:
    try:
        if kind == "folder":
            if not final_path.is_dir():
                return "absent"
        else:
            if not final_path.is_file():
                return "absent"
    except OSError:
        return "conflict"
    report = verify_export(final_path)
    if report.get("status") != "ok":
        return "conflict"
    # Compare against intent's saved member hashes.
    saved = intent_payload.get("members") or {}
    expected_manifest_sha = intent_payload.get("manifest_sha256")
    try:
        if kind == "folder":
            mp = final_path / mf.MANIFEST_NAME
            raw = mp.read_bytes()
        else:
            with zipfile.ZipFile(final_path) as archive:
                raw = _read_zip_member(archive, mf.MANIFEST_NAME, 32 * 1024 * 1024)
        if mf.sha256_bytes(raw) != expected_manifest_sha:
            return "conflict"
        manifest_doc = mf.parse(raw)
        mf.validate(manifest_doc)
        new_actual = mf.expected_members(manifest_doc)
        for name, meta in saved.items():
            if new_actual.get(name) != meta:
                return "conflict"
    except (mf.ManifestError, OSError, zipfile.BadZipFile):
        return "conflict"
    return "valid"


__all__ = [
    "ExportError", "METHODS", "handle", "preview", "start", "verify", "recover",
    "verify_export", "recover_target",
]


def verify(p: Project, tools: dict, q: dict) -> dict:
    raw_path = q.get("path")
    if raw_path is None:
        raise ExportError("BAD_PATH")
    if q.get("kind") == "managed":
        from . import export_managed
        return export_managed.handle(p, tools, "export.verify", q)
    try:
        report = verify_export(Path(raw_path))
    except ExportError as exc:
        return {"status": "invalid", "issues": [{"code": exc.code}]}
    # Bounded answer; the totals say how much was left out.
    issues, warnings = report.get("issues", []), report.get("warnings", [])
    return {**report,
            "issues": [_short_name(row) for row in issues[:_REPORT_LIMIT]],
            "warnings": [_short_name(row) for row in warnings[:_REPORT_LIMIT]],
            "issues_total": len(issues), "warnings_total": len(warnings)}


def _short_name(row: dict) -> dict:
    name = row.get("name")
    if isinstance(name, str) and len(name) > _NAME_LIMIT:
        return {**row, "name": "\u2026" + name[-(_NAME_LIMIT - 1):]}
    return row


def _recover_response(target: Path, kind: str, action: str, *,
                      run_id: str | None = None, recovered: bool = False,
                      entries: int = 0, status: str = "no_changes",
                      foreign: list[str] | None = None) -> dict:
    """Liefert immer die im RPC-Vertrag erwartete, flache Antwortform."""
    return {
        "run_id": run_id,
        "kind": kind,
        "target": str(target),
        "action": action,
        "recovered": recovered,
        "entries": entries,
        "status": status,
        "foreign": foreign or [],
    }


def _rollback_unpublished(p: Project, target: Path, kind: str, run_id: str,
                          token: str) -> dict:
    """Close an intent whose final name holds bytes that are not this run's.

    Only the private staging is removed. Whatever sits at the final name stays
    untouched and is named in ``foreign``.
    """
    intent = ledger.load_intent(p, run_id)
    staging_root, _state = _staging_state(target, intent)
    if staging_root is not None and staging_root.name.startswith(_STAGING_PREFIX):
        _cleanup_staging(staging_root)
        if staging_root.exists():
            return _recover_response(target, kind, "rollback", run_id=run_id, status="invalid")

    def _close() -> dict:
        payload = ledger.load_intent(p, run_id)
        if payload.get("state") not in ("prepared", "preparing"):
            raise ledger.LedgerError("STALE_RUN")
        ledger.transition(p, run_id, payload["state"], "abandoned",
                          {"reason": "recover_rollback_foreign"}, _now())
        return {"action": "rolled_back", "run_id": run_id}

    p.mutate("export.recover.rollback", token, {"run_id": run_id}, _close)
    final_ref = intent.get("published_physical_ref")
    left = [final_ref] if isinstance(final_ref, str) and \
        os.path.lexists(target / final_ref) else []
    return _recover_response(target, kind, "rollback", run_id=run_id, recovered=True,
                             status="ok", foreign=left)


def recover(p: Project, tools: dict, q: dict) -> dict:
    """Public ``export.recover`` for folder/zip targets.

    Attempts to finish an interrupted publication when the actual bytes match
    the saved intent; otherwise returns a rollback decision. Files are never
    deleted here so that a human can inspect them. The result is always
    normalized to the RPC contract (finish/rollback, no internal actions).
    """
    kind = q.get("kind")
    if kind == "managed":
        from . import export_managed
        return export_managed.handle(p, tools, "export.recover", q)
    if kind not in ("folder", "zip"):
        raise ExportError("BAD_KIND")
    requested_action = q.get("action")
    if requested_action not in ("finish", "rollback"):
        raise ExportError("BAD_ACTION")
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ExportError("BAD_TOKEN")
    target_raw = q.get("target")
    if not isinstance(target_raw, (str, os.PathLike)):
        raise ExportError("BAD_TARGET")
    target = _validate_target_directory(Path(target_raw))
    outcome = recover_target(p, target, kind)
    action = outcome.get("action")
    if action in ("no_ledger", "no_pending"):
        return _recover_response(target, kind, requested_action)
    run_id = outcome.get("run_id")
    if action in ("conflict", "incomplete_preserve") and requested_action == "rollback":
        return _rollback_unpublished(p, target, kind, run_id, token)
    if action in ("conflict", "incomplete_preserve"):
        # Nichts ueberschreiben oder loeschen; der Aufrufer sieht den
        # ungueltigen Zustand und kann ihn pruefen.
        return _recover_response(target, kind, requested_action, run_id=run_id,
                                 status="invalid")
    if action == "publish_after_guard":
        assert isinstance(run_id, str)
        intent = ledger.load_intent(p, run_id)
        staging_root, staging_state = _staging_state(target, intent)
        if staging_state != "valid" or staging_root is None:
            return _recover_response(target, kind, requested_action, run_id=run_id,
                                     status="invalid")
        if requested_action == "rollback":
            # Kontrolliertes Verwerfen: nur das eigene, verifizierte Staging
            # entfernen; danach Intent als abgebrochen markieren.
            try:
                shutil.rmtree(staging_root)
            except OSError:
                return _recover_response(target, kind, requested_action, run_id=run_id,
                                         status="invalid")
            if staging_root.exists():
                return _recover_response(target, kind, requested_action, run_id=run_id,
                                         status="invalid")

            def _abandon_staged() -> dict:
                payload = ledger.load_intent(p, run_id)
                if payload.get("state") in ("committed", "abandoned"):
                    return {"action": "already_closed", "run_id": run_id}
                if payload.get("state") not in ("prepared", "preparing"):
                    raise ledger.LedgerError("STALE_RUN")
                ledger.transition(p, run_id, payload["state"], "abandoned",
                                  {"reason": "recover_rollback"}, _now())
                return {"action": "rolled_back", "run_id": run_id}

            p.mutate("export.recover.rollback", token, {"run_id": run_id},
                     _abandon_staged)
            return _recover_response(target, kind, "rollback", run_id=run_id,
                                     recovered=True, status="ok")

        entries = intent.get("entries")
        if not isinstance(entries, list) or not entries:
            return _recover_response(target, kind, requested_action, run_id=run_id,
                                     status="invalid")
        candidate_ids = intent.get("candidate_ids")
        if not isinstance(candidate_ids, list) or not candidate_ids:
            candidate_ids = [
                entry.get("candidate_id") for entry in entries
                if isinstance(entry, dict)
                and isinstance(entry.get("candidate_id"), str)
            ]
        if not candidate_ids:
            return _recover_response(target, kind, requested_action, run_id=run_id,
                                     status="invalid")
        # Nur mit weiterhin gueltiger, identischer Autorisierung publizieren.
        current_q: dict[str, Any] = {
            "candidate_ids": candidate_ids,
            "target": str(target),
            "kind": kind,
            "mode": intent.get("mode", "full"),
        }
        if kind == "zip" and isinstance(intent.get("zip_name"), str):
            current_q["zip_name"] = intent["zip_name"]
        try:
            current = preview(p, tools, current_q)
        except Exception as exc:
            raise ExportError("AUTHORIZATION_STALE", str(exc)[:200]) from exc
        if current.get("preview_hash") != intent.get("preview_hash"):
            raise ExportError("AUTHORIZATION_STALE", hint="rollback")
        final_ref = intent.get("published_physical_ref")
        if not isinstance(final_ref, str) or not final_ref:
            return _recover_response(target, kind, requested_action, run_id=run_id,
                                     status="invalid")
        final_path = target / final_ref
        if final_path.exists():
            return _recover_response(target, kind, requested_action, run_id=run_id,
                                     status="invalid")
        source = _staged_source(staging_root, kind, final_ref)
        try:
            _publish_no_replace(source, final_path, kind=kind)
        except OSError as exc:
            raise _io_error(exc, "PUBLISH_FAILED") from exc
        report = verify_export(final_path)
        if report.get("status") != "ok":
            raise ExportError("POST_PUBLISH_CONFLICT", report=report)

        def _commit_staged() -> dict:
            payload = ledger.load_intent(p, run_id)
            if payload.get("state") == "committed":
                return {"committed": True, "run_id": run_id}
            if payload.get("state") not in ("prepared", "preparing"):
                raise ledger.LedgerError("STALE_RUN")
            ledger.transition(p, run_id, payload["state"], "committed",
                              {"published_verified_at": _now()}, _now())
            full = ledger.load_intent(p, run_id)
            ledger.commit_delivery(p, full, entries, _now())
            return {"committed": True, "run_id": run_id}

        p.mutate("export.recover.publish", token, {"run_id": run_id},
                 _commit_staged)
        _cleanup_staging(staging_root)
        return _recover_response(target, kind, "finish", run_id=run_id,
                                 recovered=True, entries=len(entries),
                                 status="ok")
    if action == "adopt_historical":
        assert isinstance(run_id, str)

        def _finish() -> dict:
            payload = ledger.load_intent(p, run_id)
            if payload.get("state") == "committed":
                return {"action": "already_committed", "run_id": run_id}
            if payload.get("state") not in ("prepared", "preparing"):
                raise ledger.LedgerError("STALE_RUN")
            ledger.transition(p, run_id, payload["state"], "committed",
                              {"adopted_at": _now()}, _now())
            from .ledger import commit_historical
            full = ledger.load_intent(p, run_id)
            commit_historical(p, full, full.get("entries", []), _now())
            return {"action": "finished", "run_id": run_id}

        p.mutate(
            "export.recover.finish",
            token,
            {"run_id": run_id},
            _finish,
        )
        full = ledger.load_intent(p, run_id)
        staging_root, _staging = _staging_state(target, full)
        if staging_root is not None:
            _cleanup_staging(staging_root)
        return _recover_response(target, kind, "finish", run_id=run_id,
                                 recovered=True,
                                 entries=len(full.get("entries") or []),
                                 status="ok")
    if action == "abandon":
        assert isinstance(run_id, str)

        def _abandon() -> dict:
            payload = ledger.load_intent(p, run_id)
            if payload.get("state") in ("committed", "abandoned"):
                return {"action": "already_closed", "run_id": run_id}
            if payload.get("state") not in ("prepared", "preparing"):
                raise ledger.LedgerError("STALE_RUN")
            ledger.transition(p, run_id, payload["state"], "abandoned",
                              {"reason": "recover_absent"}, _now())
            return {"action": "rolled_back", "run_id": run_id}

        p.mutate(
            "export.recover.abandon",
            token,
            {"run_id": run_id},
            _abandon,
        )
        return _recover_response(target, kind, "rollback", run_id=run_id,
                                 recovered=True, status="ok")
    return _recover_response(target, kind, requested_action, run_id=run_id,
                             status="invalid")
