"""Verwalteter Zielordner (Managed Directory) fuer Paar-Delivery (V3.2 §32).

Neuer Zieltyp ``managed``: flacher, stabiler PCM-Zielbestand im bereits
existierenden, ausdruecklich genehmigten ``target_root``. Alle nicht
sichtbaren Daten (Staging, Backups, Retired) liegen im separaten
``work_root`` auf demselben Volume. Der Zielordner enthaelt ausschliesslich
Sound-/Sidecar-Paare sowie pro Delivery ein unveraenderliches Manifest.

Sicherheitsregeln:
* keine fremden Dateien anfassen, nie ueberschreiben;
* alte Bytes no-replace in Retired verschieben, neue Bytes ueber
  verifizierte temporaere Kopie no-replace veroeffentlichen;
* unveraenderte Audiohaelften nicht bewegen;
* Manifest als letzte sichtbare Datei; es beschreibt immer den gesamten
  aktuellen Bestand, nicht nur den letzten Lauf. Ledger-Commit erst nach
  Pruefung der veroeffentlichten Dateien;
* fremde/veraenderte Bytes blockieren nur den betroffenen Clip (inkl. extern
  angereicherte Provenance), nie die uebrigen;
* nicht mehr freigegebene Clips werden als ``withdrawn`` in den Work-Root
  zurueckgezogen;
* Pending-Intent blockiert neue Ausgabe; ``finish``/``rollback`` setzen nach
  tatsaechlicher Pruefung fort. ``finish`` stoppt an fremden Bytes, ``rollback``
  laesst sie liegen und meldet sie, damit ein Ziel nie dauerhaft blockiert;
* ein Ziel wird nur am Zielordner erkannt. Der Work-Root gehoert zum Lauf und
  wird fuer das Ziel gemerkt.

Dieses Modul nutzt ausschliesslich das autoritative Journal/Target-Schema
(``ledger``) und die gemeinsame Manifest-/Preview-Logik aus ``delivery``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import uuid
from pathlib import Path
from typing import Any

from . import ledger, manifest as mf
from .delivery import (
    ExportError, _artifact_error, _io_error, _latest_review, _current_revision_row, _path_problem,
    _raise_problems, _retry_locked, _verify_artifact_pair, preview as _folder_preview,
)
from .lib.i18n import Messages, tr
from .store import Project

MANAGED_KIND = "managed"
_HEX64 = re.compile(r"^[a-f0-9]{64}$")
_RECOVER_ACTIONS = ("finish", "rollback")


# ---------------------------------------------------------------------------
# Path / IO helpers
# ---------------------------------------------------------------------------

def _real_local_abs(raw: Any, code: str) -> Path:
    if not isinstance(raw, (str, os.PathLike)):
        raise ExportError(code, tr("Pfad fehlt", "Path is missing"))
    text = os.fspath(raw)
    if not text or "\x00" in text:
        raise ExportError(code, tr("Pfad leer", "Path is empty"))
    if not os.path.isabs(text):
        raise ExportError(code, tr("Pfad muss absolut sein", "Path must be absolute"))
    if text.startswith("\\\\") or text.startswith("//"):
        raise ExportError("UNC_NOT_SUPPORTED", tr("UNC-Pfade nicht unterstuetzt",
                                                  "Network (UNC) paths are not supported"))
    stripped = text[2:] if len(text) >= 2 and text[1] == ":" else text
    if ":" in stripped:
        raise ExportError("ADS_NOT_SUPPORTED", tr("Alternate Data Streams nicht unterstuetzt",
                                                  "Alternate data streams are not supported"))
    if _is_reparse_chain(Path(text)):
        raise ExportError("REPARSE_NOT_SUPPORTED", tr("Reparse Point im Pfad",
                                                      "The path contains a link or junction"))
    resolved = Path(os.path.realpath(text))
    return resolved


def _is_reparse_chain(path: Path) -> bool:
    current = path
    parts: list[Path] = []
    while True:
        parts.append(current)
        if current.parent == current:
            break
        current = current.parent
    for part in parts:
        try:
            st = os.lstat(part)
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode):
            return True
        if os.name == "nt" and getattr(st, "st_file_attributes", 0) & 0x400:
            return True
    return False


def _ensure_existing_dir(path: Path, code: str) -> None:
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ExportError(code, tr(f"Verzeichnis fehlt: {path}",
                                   f"Folder missing: {path}")) from exc
    if not stat.S_ISDIR(st.st_mode):
        raise ExportError(code, tr("Kein Verzeichnis", "Not a folder"))
    if _is_reparse(path):
        raise ExportError("REPARSE_NOT_SUPPORTED", tr("Reparse Point",
                                                      "Link or junction not allowed"))


def _is_reparse(path: Path) -> bool:
    try:
        st = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    if os.name == "nt" and getattr(st, "st_file_attributes", 0) & 0x400:
        return True
    return False


def _ensure_regular(path: Path, code: str = "NOT_REGULAR") -> None:
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ExportError("FILE_MISSING", tr(f"Datei fehlt: {path.name}",
                                             f"File missing: {path.name}")) from exc
    if not stat.S_ISREG(st.st_mode):
        raise ExportError(code, tr("Keine regulaere Datei", "Not a regular file"))
    if os.name == "nt" and getattr(st, "st_file_attributes", 0) & 0x400:
        raise ExportError("REPARSE_NOT_SUPPORTED", tr("Reparse Point in Datei",
                                                      "The file is a link"))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _mkdir_private(path: Path, work_root: Path) -> None:
    try:
        rel = path.relative_to(work_root)
    except ValueError as exc:
        raise ExportError("WORK_ROOT_INVALID", tr("Pfad ausserhalb des Work-Roots",
                                                  "Path is outside the work folder")) from exc
    current = work_root
    _ensure_existing_dir(current, "WORK_ROOT_MISSING")
    for part in rel.parts:
        current = current / part
        try:
            st = current.lstat()
        except FileNotFoundError:
            current.mkdir()
            if _is_reparse(current) or not current.is_dir():
                raise ExportError("WORK_ROOT_INVALID", tr("Unterverzeichnis beschaedigt",
                                                          "A subfolder of the work folder is "
                                                          "damaged"))
            continue
        if _is_reparse(current) or not stat.S_ISDIR(st.st_mode):
            raise ExportError("WORK_ROOT_INVALID", tr("Unterverzeichnis beschaedigt",
                                                      "A subfolder of the work folder is "
                                                      "damaged"))


def _same_volume(a: Path, b: Path) -> bool:
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


# ---------------------------------------------------------------------------
# Argument normalization
# ---------------------------------------------------------------------------

def _validate_args(p: Project, q: dict, *, need_work_root: bool) -> dict:
    user_q = {k: v for k, v in q.items() if k not in ("work_root", "kind")}
    target = _real_local_abs(q.get("target"), "BAD_TARGET")
    _ensure_existing_dir(target, "DIR_MISSING")
    if _within(p.root, target):
        raise ExportError("PATH_INSIDE_PROJECT", tr("Verwaltetes Ziel liegt im Projekt",
                                                    "The managed target is inside the project"))
    work_root_raw = q.get("work_root")
    if need_work_root and work_root_raw is None:
        raise ExportError("BAD_WORK_ROOT", tr("work_root fehlt", "The work folder is missing"))
    work_root: Path | None = None
    if work_root_raw is not None:
        work_root = _real_local_abs(work_root_raw, "BAD_WORK_ROOT")
        _ensure_existing_dir(work_root, "WORK_ROOT_MISSING")
        if os.path.normcase(str(work_root)) == os.path.normcase(str(target)):
            raise ExportError("TARGET_EQUALS_WORK")
        if not _same_volume(target, work_root):
            raise ExportError("VOLUME_MISMATCH", tr("Ziel und Work-Root auf unterschiedlichen Volumes",
                                                    "The target and the work folder are on "
                                                    "different drives"))
        if _within(p.root, work_root) or _within(work_root, p.root):
            raise ExportError("PATH_INSIDE_PROJECT", tr("Work-Root liegt im Projekt",
                                                        "The work folder is inside the project"))
        if _within(target, work_root) or _within(work_root, target):
            raise ExportError("NESTED_ROOTS", tr("Ziel und Work-Root duerfen nicht verschachtelt sein",
                                                 "The target and the work folder must not be "
                                                 "inside each other"))
    mode = user_q.get("mode", "full")
    if mode not in ("full", "delta"):
        raise ExportError("BAD_MODE", tr("Nur full oder delta fuer verwaltetes Ziel",
                                         "A managed target only allows full or delta"))
    sidecar_q = dict(user_q, kind="folder", mode=mode, target=str(target))
    if work_root is not None:
        sidecar_q["work_root"] = str(work_root)
    return {"preview_args": sidecar_q, "target": target, "work_root": work_root}


def _within(root: Path, child: Path) -> bool:
    r = os.path.normcase(str(root))
    c = os.path.normcase(str(child))
    if r == c:
        return True
    return c.startswith(r + os.sep)


# ---------------------------------------------------------------------------
# Work layout
# ---------------------------------------------------------------------------

def _work_layout(work_root: Path, run_id: str) -> dict:
    base = work_root / "foley-managed" / run_id
    retired = base / "retired"
    staged = base / "stage"
    return {
        "base": base,
        "staged": staged,
        "retired": retired,
        "backup_audio": retired / "audio",
        "backup_sidecar": retired / "sidecar",
        "backup_new": base / "new-retired",
        "backup_manifest": base / "old-manifest.json",
        "staged_manifest": staged / mf.MANIFEST_NAME,
    }


def _existing_unfinished_intent(p: Project, target_id: str) -> dict | None:
    row = p.db.execute(
        "SELECT id FROM delivery_run WHERE target_id=? AND state IN "
        "('preparing','prepared','publishing','rolling_back') "
        "ORDER BY created_at DESC LIMIT 1",
        (target_id,),
    ).fetchone()
    if row is None:
        return None
    try:
        return ledger.load_intent(p, row["id"])
    except ledger.LedgerError:
        return None


def _target_row(p: Project, token: str) -> str | None:
    if not ledger.schema_ready(p):
        return None
    row = p.db.execute(
        "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? AND kind=?",
        (p.id, token, MANAGED_KIND),
    ).fetchone()
    return row["id"] if row is not None else None


def _target_token(target: Path, work_root: Path | None = None) -> str:
    """Identity of a managed target: the target folder alone.

    Earlier versions mixed the work root in, so choosing another one made the
    engine's own files look foreign. ``work_root`` only rebuilds that old form.
    """
    canonical = os.path.normcase(os.path.realpath(str(target)))
    doc = {"schema": "managed-target-v2", "target": canonical}
    if work_root is not None:
        doc["work_root"] = os.path.normcase(os.path.realpath(str(work_root)))
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _resolve_target(p: Project, target: Path) -> tuple[str | None, str]:
    """``(target_id, token)``; also finds rows stored under the old identity."""
    token = _target_token(target)
    target_id = _target_row(p, token)
    if target_id is None:
        target_id = _legacy_target_row(p, target)
    return target_id, token


def _legacy_target_row(p: Project, target: Path) -> str | None:
    if not ledger.schema_ready(p):
        return None
    wanted = os.path.normcase(os.path.realpath(str(target)))
    best: tuple[bool, int, str] | None = None
    for row in p.db.execute(
            "SELECT id FROM delivery_target WHERE project_id=? AND kind=? ORDER BY created_at",
            (p.id, MANAGED_KIND)).fetchall():
        run = _latest_run(p, row["id"])
        root = run.get("target_root_absolute") if run else None
        if not isinstance(root, str) or os.path.normcase(os.path.realpath(root)) != wanted:
            continue
        size = p.db.execute("SELECT COUNT(*) AS n FROM delivery_baseline WHERE target_id=?",
                            (row["id"],)).fetchone()["n"]
        rank = (_existing_unfinished_intent(p, row["id"]) is not None, int(size), row["id"])
        if best is None or rank[:2] > best[:2]:
            best = rank
    return best[2] if best is not None else None


def _latest_run(p: Project, target_id: str) -> dict | None:
    row = p.db.execute(
        "SELECT id FROM delivery_run WHERE target_id=? ORDER BY created_at DESC LIMIT 1",
        (target_id,)).fetchone()
    if row is None:
        return None
    try:
        return ledger.load_intent(p, row["id"])
    except ledger.LedgerError:
        return None


def _remembered_work_root(p: Project, target_id: str | None) -> str | None:
    """Work root of the target's last run, when that folder still exists."""
    run = _latest_run(p, target_id) if target_id is not None else None
    raw = run.get("work_root_absolute") if run else None
    return raw if isinstance(raw, str) and os.path.isdir(raw) else None


def _with_work_root(p: Project, q: dict, args: dict, target_id: str | None) -> dict:
    if args["work_root"] is not None:
        return args
    remembered = _remembered_work_root(p, target_id)
    if remembered is None:
        return args
    return _validate_args(p, {**q, "work_root": remembered}, need_work_root=True)


def _register(p: Project, target_id: str | None, token: str, logical_id: str) -> str:
    """Target row for a new run; a row under the old identity is taken over."""
    if target_id is not None:
        p.db.execute(
            "UPDATE delivery_target SET canonical_root_ref=?, logical_target_id=? "
            "WHERE id=? AND canonical_root_ref<>?", (token, logical_id, target_id, token))
        return target_id
    return ledger.register_target(
        p, project_id=p.id, canonical_root_ref=token, logical_target_id=logical_id,
        kind=MANAGED_KIND, now=_now())


def _logical_id(token: str) -> str:
    return "tgt-" + token[:24] + "-" + MANAGED_KIND


# ---------------------------------------------------------------------------
# Baseline actual-state resolution
# ---------------------------------------------------------------------------

def _pair(name: str) -> tuple[str, str]:
    return name, mf.audio_sidecar_name(name)


def _actual_pair_state(target: Path, baseline: dict[str, dict]) -> dict[str, str]:
    """``valid`` | ``missing`` (both gone) | ``partial`` (one gone) | ``conflict``.

    A deleted half is repaired by the next export; only bytes that differ from
    what was delivered are somebody's work and block the clip.
    """
    states: dict[str, str] = {}
    for cid, base in baseline.items():
        audio_name, sidecar_name = _pair(base["logical_path"])
        found = 0
        state = "valid"
        for name, want in ((audio_name, base["audio_sha256"]),
                           (sidecar_name, base["sidecar_sha256"])):
            path = target / name
            if not os.path.lexists(path):
                continue
            found += 1
            try:
                _ensure_regular(path)
                if _sha256_file(path) != want:
                    state = "conflict"
            except ExportError:
                state = "conflict"
        if state == "valid" and found < 2:
            state = "partial" if found else "missing"
        states[cid] = state
    return states


def _before(base: dict, state: str) -> dict:
    return {
        "audio_path": base["logical_path"],
        "audio_path_key": base["path_key"],
        "audio_sha256": base["audio_sha256"],
        "sidecar_sha256": base["sidecar_sha256"],
        "state": state,
    }


def _withdrawal_reason(p: Project, candidate_id: str) -> str | None:
    """Why a delivered clip no longer belongs into the target, else ``None``.

    Only the user's decision counts. A clip that merely fails a technical check
    right now keeps its delivered files.
    """
    row = _current_revision_row(p, candidate_id)
    if row is None or row["revision_id"] is None:
        return "no_current_revision"
    if row["lifecycle"] not in (None, "active"):
        return "retired"
    review = _latest_review(p, candidate_id, row["revision_id"])
    if review is None or review["decision"] != "accepted":
        return "not_accepted"
    return None


def _manifest_state(p: Project, target: Path, baseline: dict[str, dict]) -> str:
    """``none`` | ``current`` | ``missing`` | ``outdated`` | ``foreign`` |
    ``other_project``. Another tool's ``manifest.json`` is never moved away."""
    path = target / mf.MANIFEST_NAME
    if not os.path.lexists(path):
        return "missing" if baseline else "none"
    try:
        _ensure_regular(path)
        doc = mf.parse(path.read_bytes())
        mf.validate(doc)
    except (ExportError, mf.ManifestError, OSError):
        return "foreign"
    if doc["project_id"] != p.id:
        return "other_project"
    if not doc["logical_target_id"].endswith("-" + MANAGED_KIND):
        return "foreign"
    listed = {e["candidate_id"]: (e["name"], e["audio_sha256"], e["sidecar_sha256"])
              for e in doc["entries"]}
    wanted = {cid: (b["logical_path"], b["audio_sha256"], b["sidecar_sha256"])
              for cid, b in baseline.items()}
    return "current" if listed == wanted else "outdated"


_MANIFEST_PROBLEMS = {
    "foreign": "MANIFEST_FOREIGN",
    "other_project": "TARGET_USED_BY_OTHER_PROJECT",
}
MESSAGES = Messages({
    "MANIFEST_FOREIGN": (
        "Im Ziel liegt eine manifest.json, die nicht von Foley Sound Studio stammt "
        "oder veraendert wurde. Bitte verschieben oder einen anderen Zielordner waehlen.",
        "The target contains a manifest.json that was not created by Foley Sound Studio "
        "or has been changed. Please move it or choose another target folder."),
    "TARGET_USED_BY_OTHER_PROJECT": (
        "Dieser Zielordner wird bereits von einem anderen Projekt verwaltet. "
        "Bitte einen eigenen Zielordner waehlen.",
        "This target folder is already managed by another project. "
        "Please choose a separate target folder."),
})


def _retained_entries(p: Project, baseline: dict[str, dict],
                      moved: set[str]) -> list[dict]:
    """Manifest entries of delivered clips this run does not touch."""
    runs: dict[str, dict[str, dict]] = {}
    out: list[dict] = []
    for cid, base in baseline.items():
        if cid in moved:
            continue
        run_id = base["run_id"]
        if run_id not in runs:
            try:
                payload = ledger.load_intent(p, run_id)
            except ledger.LedgerError as exc:
                raise ExportError("LEDGER_CORRUPT", str(exc)) from exc
            runs[run_id] = {e["candidate_id"]: e for e in payload.get("entries_new") or []}
        entry = runs[run_id].get(cid)
        if entry is None:
            raise ExportError("LEDGER_CORRUPT", tr("Bestandseintrag ohne Lieferung",
                                                   "An existing entry has no matching delivery"))
        out.append({**entry, "action": "unchanged"})
    return out


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------

def _authorization(p: Project, tools: dict, candidate_ids: Any, target: Path) -> dict:
    """Target-independent approval snapshot of the selection.

    An empty selection is valid here: when the last approved clip is rejected,
    the export only withdraws files.
    """
    if candidate_ids == []:
        return {"items": [], "blocked": [], "preview_hash": hashlib.sha256(
            b"managed-empty-selection").hexdigest()}
    return _folder_preview(p, tools, {
        "candidate_ids": candidate_ids,
        "target": str(target),
        "kind": "folder",
        "mode": "full",
    })


def _block(blocked: list[dict], candidate_id: str, code: str, **details: Any) -> None:
    blocked.append({"candidate_id": candidate_id, "reasons": [{"code": code, **details}]})


def _block_names(items: list[dict], blocked: list[dict], baseline: dict[str, dict],
                 target: Path) -> None:
    """Block every item whose target name is not free. Others stay eligible."""
    writing = [i for i in items if i["action"] in ("new", "changed", "renamed")]
    seen: dict[str, str] = {}
    own = {name.casefold() for base in baseline.values() for name in _pair(base["logical_path"])}
    for item in writing:
        key = item["name"].casefold()
        if key in seen:
            _block(blocked, item["candidate_id"], "name_collision",
                   name=item["name"], other=seen[key])
            continue
        seen[key] = item["candidate_id"]
        for name in _pair(item["name"]):
            if name.casefold() not in own and os.path.lexists(target / name):
                _block(blocked, item["candidate_id"], "foreign_target_file", name=name)
                break
    # A delivered name becomes free only if its owner really moves in this run;
    # blocking one item can therefore take a name away from the next.
    owner = {base["path_key"]: cid for cid, base in baseline.items()}
    while True:
        blocked_ids = {b.get("candidate_id") for b in blocked}
        freed = {i["before"]["audio_path_key"] for i in items
                 if i["action"] in ("renamed", "withdrawn") and i["before"]
                 and i["candidate_id"] not in blocked_ids}
        stuck = [i for i in writing if i["candidate_id"] not in blocked_ids
                 and owner.get(i["name"].casefold(), i["candidate_id"]) != i["candidate_id"]
                 and i["name"].casefold() not in freed]
        if not stuck:
            return
        for item in stuck:
            _block(blocked, item["candidate_id"], "name_collision_retained",
                   name=item["name"], other=owner[item["name"].casefold()])


def _eligible(items: list[dict], blocked: list[dict]) -> list[dict]:
    blocked_ids = {b.get("candidate_id") for b in blocked}
    return [i for i in items if i["action"] not in ("unchanged", "conflict")
            and i["candidate_id"] not in blocked_ids]


def preview(p: Project, tools: dict, q: dict) -> dict:
    args = _validate_args(p, q, need_work_root=False)
    target_id, token = _resolve_target(p, args["target"])
    chosen = args["work_root"]
    args = _with_work_root(p, q, args, target_id)
    requested_mode = args["preview_args"]["mode"]
    # Der Folder-Vollpreview liefert zustandsunabhaengig die Kandidaten-
    # Autorisierung. Dieselbe Auflösung wird fuer den Managed-Preview
    # wiederverwendet, statt sie fuer einen zweiten Snapshot zu wiederholen.
    folder = _authorization(p, tools, args["preview_args"].get("candidate_ids"), args["target"])
    baseline = ledger.baseline_map(p, target_id) if target_id else {}
    actual = _actual_pair_state(args["target"], baseline) if baseline else {}

    items: list[dict] = []
    blocked = list(folder["blocked"])
    for rule in folder["items"]:
        if rule["action"] == "conflict":
            continue
        cid = rule["candidate_id"]
        base = baseline.get(cid)
        before: dict | None = None
        action = "new"
        if base is not None:
            state = actual.get(cid, "missing")
            if state == "conflict":
                _block(blocked, cid, "foreign_or_changed", name=base["logical_path"])
                continue
            before = _before(base, state)
            if base["logical_path"] != rule["name"]:
                action = "renamed"
            elif state == "valid" and base["stable_fingerprint"] == rule["stable_fingerprint"]:
                action = "unchanged"
            else:
                action = "changed"
        items.append({**rule, "action": action, "before": before, "managed_kind": MANAGED_KIND})
    selected_count = len(items)

    # Delivered clips that are no longer approved leave the target, whether or
    # not they are part of the selection.
    selected = {i["candidate_id"] for i in items}
    for cid, base in baseline.items():
        if cid in selected:
            continue
        reason = _withdrawal_reason(p, cid)
        if reason is None:
            continue
        blocked = [b for b in blocked if b.get("candidate_id") != cid]
        state = actual.get(cid, "missing")
        if state == "conflict":
            _block(blocked, cid, "foreign_or_changed", name=base["logical_path"])
            continue
        items.append({
            "candidate_id": cid, "revision_id": None, "artifact_id": None,
            "name": base["logical_path"], "path": base["logical_path"],
            "audio_sha256": base["audio_sha256"], "sidecar_sha256": base["sidecar_sha256"],
            "stable_fingerprint": base["stable_fingerprint"],
            "action": "withdrawn", "reason": reason,
            "before": _before(base, state), "managed_kind": MANAGED_KIND,
        })

    _block_names(items, blocked, baseline, args["target"])
    eligible = _eligible(items, blocked)

    manifest_state = _manifest_state(p, args["target"], baseline)
    problems: list[dict] = []
    if manifest_state in _MANIFEST_PROBLEMS:
        code = _MANIFEST_PROBLEMS[manifest_state]
        problems.append({"code": code, "message": MESSAGES[code], "name": mf.MANIFEST_NAME})
    paths = [args["target"] / mf.audio_sidecar_name(i["name"]) for i in eligible]
    if args["work_root"] is not None and eligible:
        layout = _work_layout(args["work_root"], "0" * 36)
        paths += [layout["retired"] / ("old-00000000-" + mf.audio_sidecar_name(i["name"]))
                  for i in eligible]
    too_long = _path_problem(paths)
    if too_long is not None:
        problems.append(too_long)

    return {
        "preview_hash": _preview_hash(items, blocked, token, args["work_root"]),
        "count": len(eligible),
        "items": items,
        "blocked": blocked,
        "kind": MANAGED_KIND,
        "mode": requested_mode,
        "authorization_hash": folder["preview_hash"],
        "target_token": token,
        "logical_target_id": _logical_id(token),
        "would_create": None,
        "unchanged_count": sum(1 for i in items if i["action"] == "unchanged"),
        "eligible_count": len(eligible),
        "selected_count": selected_count,
        "withdrawn_count": sum(1 for i in eligible if i["action"] == "withdrawn"),
        "manifest_state": manifest_state,
        "work_root_remembered": chosen is None and args["work_root"] is not None,
        "problems": problems,
    }


def _preview_hash(items: list[dict], blocked: list[dict], token: str,
                  work_root: Path | None) -> str:
    doc = {
        "schema": "managed-preview-v2",
        "target": token,
        "work_root": os.path.normcase(os.path.realpath(str(work_root))) if work_root else None,
        "project_id": None,
        "items": [
            {
                "candidate_id": i["candidate_id"],
                "revision_id": i["revision_id"],
                "artifact_id": i["artifact_id"],
                "name": i["name"],
                "action": i["action"],
                "audio_sha256": i["audio_sha256"],
                "sidecar_sha256": i["sidecar_sha256"],
                "stable_fingerprint": i["stable_fingerprint"],
                "before": i["before"],
            }
            for i in sorted(items, key=lambda x: x["candidate_id"])
        ],
        "blocked": sorted(
            [{"candidate_id": b.get("candidate_id"),
              "reasons": b.get("reasons", [{"code": b.get("code")}])}
             for b in blocked],
            key=lambda x: str(x.get("candidate_id")),
        ),
    }
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------

def start(p: Project, tools: dict, q: dict) -> dict:
    if not isinstance(q.get("mutation_token"), str) or not q["mutation_token"]:
        raise ExportError("BAD_TOKEN")
    args = _validate_args(p, q, need_work_root=False)
    fingerprint = q.get("preview_hash")
    mode = args["preview_args"]["mode"]
    if not isinstance(fingerprint, str) or not _HEX64.match(fingerprint):
        raise ExportError("BAD_PREVIEW_HASH")
    target_id, token = _resolve_target(p, args["target"])
    args = _with_work_root(p, q, args, target_id)
    work_root = args["work_root"]
    if work_root is None:
        raise ExportError("BAD_WORK_ROOT", tr("work_root fehlt", "The work folder is missing"))
    current = preview(p, tools, {
        "candidate_ids": q.get("candidate_ids"),
        "target": str(args["target"]),
        "work_root": str(work_root),
        "kind": MANAGED_KIND,
        "mode": mode,
    })
    if current["preview_hash"] != fingerprint:
        raise ExportError("STALE_PREVIEW")
    # Without file changes the manifest may still have to be brought up to date
    # (deleted by hand, or written by a version that listed only the last run).
    refresh = not current["blocked"] and \
        current.get("manifest_state") in ("missing", "outdated")
    if current["count"] == 0 and not refresh:
        _raise_problems(current)
        if not current["blocked"] and (current["unchanged_count"] > 0
                                       or current.get("manifest_state") == "current"):
            return {"run_id": None, "count": 0, "verified": True,
                    "name": None, "status": "no_changes", "withdrawn": 0}
        raise ExportError("NOTHING_TO_EXPORT", blocked=current["blocked"])

    # Pending intent blocks a new delivery to the same target.
    if target_id is not None:
        pending = _existing_unfinished_intent(p, target_id)
        if pending is not None:
            raise ExportError("DELIVERY_PENDING", run_id=pending["run_id"])
    _raise_problems(current)

    # Zustandsunabhaengige Kandidaten-Autorisierung aus dem Managed-Preview;
    # sie ignoriert Baselines/Zielbestand und bindet Auswahl, Revision, Review,
    # QC und Namen. So bleibt die Freigabe im Recovery pruefbar, auch wenn der
    # Managed-Lauf das Ziel bereits (teilweise) veraendert hat.
    # Blockierte Clips gehoeren nicht zum Lauf; sie halten die uebrigen nicht auf.
    candidate_ids = list(args["preview_args"]["candidate_ids"])
    run_items = _eligible(current["items"], current["blocked"])
    withdrawn = [{"candidate_id": i["candidate_id"], "name": i["name"], "action": "withdrawn"}
                 for i in run_items if i["action"] == "withdrawn"]
    authorization_hash = current["authorization_hash"]

    run_id = str(uuid.uuid4())
    layout = _work_layout(work_root, run_id)
    for key in ("base", "staged", "backup_audio", "backup_sidecar", "backup_new"):
        _mkdir_private(layout[key], work_root)
    _mkdir_private(layout["retired"], work_root)
    if not _same_volume(layout["staged"], args["target"]):
        raise ExportError("VOLUME_MISMATCH", tr("Staging und Ziel auf unterschiedlichen Volumes",
                                                "The staging folder and the target are on "
                                                "different drives"))

    try:
        entries = _materialize(p, tools, run_items, layout, mode)
        moves = entries + withdrawn
        published = _published_names(entries)
        baseline = ledger.baseline_map(p, target_id) if target_id is not None else {}
        manifest_doc = mf.build(
            {
                "run_id": run_id,
                "project_id": p.id,
                "target_id": run_id,
                "logical_target_id": current["logical_target_id"],
                "delivery_kind": "folder",
                "mode": mode,
                "created_at": _now(),
            },
            entries + _retained_entries(p, baseline, {i["candidate_id"] for i in run_items}),
        )
        manifest_bytes = mf.dumps(manifest_doc)
        with open(layout["staged_manifest"], "xb") as fh:
            fh.write(manifest_bytes)
            fh.flush()
            os.fsync(fh.fileno())

        _verify_stage(manifest_doc, layout["staged"], published)
        old_manifest_sha = _backup_old(moves, run_items, args["target"], layout)
        # Last look at the target before anything is recorded: foreign bytes or a
        # file held open by another program end the run without a trace.
        _check_live(moves, run_items, args["target"])
        _check_unlocked(run_items, args["target"])

        members = mf.expected_members(manifest_doc)
        intent = {
            "run_id": run_id,
            "target_id": None,
            "project_id": p.id,
            "logical_target_id": current["logical_target_id"],
            "kind": MANAGED_KIND,
            "mode": mode,
            "state": "prepared",
            "preview_hash": fingerprint,
            "candidate_ids": candidate_ids,
            "authorization_hash": authorization_hash,
            "target_root_absolute": str(args["target"]),
            "work_root_absolute": str(work_root),
            "published_physical_ref": None,
            "entries_before": [
                {"candidate_id": it["candidate_id"], "before": it["before"]}
                for it in run_items
            ],
            "entries_new": entries,
            "entries_withdrawn": withdrawn,
            "manifest_sha256": mf.sha256_bytes(manifest_bytes),
            # None means the managed target had no manifest before this run.
            "old_manifest_sha256": old_manifest_sha,
            "members": {name: members[name] for name in sorted(published)},
            "created_at": _now(),
        }

        def _mut() -> dict:
            ledger.ensure_schema(p)
            row_id = _register(p, target_id, token, current["logical_target_id"])
            pending = _existing_unfinished_intent(p, row_id)
            if pending is not None:
                raise ExportError("DELIVERY_PENDING", run_id=pending["run_id"])
            intent["target_id"] = row_id
            ledger.append_intent(p, intent)
            return {"run_id": run_id, "target_id": row_id}

        started = p.mutate("export.managed.start", q["mutation_token"],
                           {"candidate_ids": q.get("candidate_ids"),
                            "target_token": token,
                            "preview_hash": fingerprint}, _mut)
        if started["run_id"] != run_id:
            raise ExportError("MUTATION_TOKEN_REUSED")
    except BaseException:
        # No intent was written: the private copies are worthless.
        shutil.rmtree(layout["base"], ignore_errors=True)
        raise

    # Publishing state committed BEFORE first visible asset move.
    def _commit_publishing() -> dict:
        ledger.transition(p, run_id, "prepared", "publishing", {}, _now())
        return {"state": "publishing"}

    p.mutate("export.managed.publish", q["mutation_token"] + ".publish",
             {"run_id": run_id}, _commit_publishing)

    # A failure stays in ``publishing``; recovery must decide explicitly.
    try:
        _publish(manifest_doc, moves, run_items, args["target"], layout)
    except OSError as exc:
        raise _io_error(exc, "PUBLISH_FAILED") from exc

    report = _verify_target(manifest_doc, args["target"], lenient=False, names=published)
    if report["status"] != "ok":
        raise ExportError("POST_PUBLISH_CONFLICT", report=report)

    def _commit() -> dict:
        payload = ledger.load_intent(p, run_id)
        if payload.get("state") != "publishing":
            raise ledger.LedgerError("STALE_RUN")
        ledger.transition(p, run_id, "publishing", "committed",
                          {"published_verified_at": _now()}, _now())
        run_full = ledger.load_intent(p, run_id)
        ledger.commit_delivery(p, run_full, entries, _now(),
                               withdrawn=[w["candidate_id"] for w in withdrawn])
        return {"committed": True, "run_id": run_id}

    p.mutate("export.managed.commit", q["mutation_token"] + ".commit",
             {"run_id": run_id}, _commit)
    _cleanup(layout)
    return {"run_id": run_id, "count": len(entries), "verified": True,
            "name": entries[0]["name"] if len(entries) == 1 else None,
            "status": "ok", "withdrawn": len(withdrawn)}


# ---------------------------------------------------------------------------
# Materialization
# ---------------------------------------------------------------------------

def _materialize(p: Project, tools: dict, items: list[dict], layout: dict,
                 mode: str = "full") -> list[dict]:
    entries: list[dict] = []
    seen_audio: set[str] = set()
    for item in items:
        if item["action"] in ("unchanged", "conflict", "withdrawn"):
            continue
        name = item["name"]
        mf.check_pair_names(name)
        key = name.casefold()
        if key in seen_audio:
            raise ExportError("NAME_COLLISION")
        seen_audio.add(key)
        try:
            verified = _verify_artifact_pair(p, tools, item["artifact_id"])
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise _artifact_error(exc) from exc
        src_audio = Path(verified["audio"])
        src_sidecar = Path(verified["sidecar"])
        _ensure_regular(src_audio)
        _ensure_regular(src_sidecar)
        dst_audio = layout["staged"] / name
        dst_sidecar = layout["staged"] / mf.audio_sidecar_name(name)
        if dst_audio.exists() or dst_sidecar.exists():
            raise ExportError("STAGING_CONFLICT")
        audio_sha = _copy(src_audio, dst_audio)
        sidecar_sha = _copy(src_sidecar, dst_sidecar)
        if audio_sha != item["audio_sha256"]:
            raise ExportError("AUDIO_DRIFT")
        if sidecar_sha != item["sidecar_sha256"]:
            raise ExportError("SIDECAR_DRIFT")
        # The delivered name may differ after a rename; the rendered pair itself
        # must belong together.
        if src_sidecar.name != mf.audio_sidecar_name(src_audio.name):
            raise ExportError("NAME_BINDING")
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
            "size_bytes": dst_audio.stat().st_size,
            "sidecar_size_bytes": dst_sidecar.stat().st_size,
            "stable_fingerprint": item["stable_fingerprint"],
            "action": item["action"],
        })
    return entries


def _copy(src: Path, dst: Path) -> str:
    h = hashlib.sha256()
    with open(src, "rb") as fh_in, open(dst, "xb") as fh_out:
        while chunk := fh_in.read(1024 * 1024):
            h.update(chunk)
            fh_out.write(chunk)
        fh_out.flush()
        os.fsync(fh_out.fileno())
    return h.hexdigest()


def _published_names(entries: list[dict]) -> set[str]:
    """Files a run brings into the target (retained clips are not staged)."""
    return {name for entry in entries if entry.get("action") not in ("unchanged", "withdrawn")
            for name in _pair(entry["name"])}


def _staged_members(manifest_doc: dict, names: set[str] | None) -> dict[str, dict]:
    return {name: meta for name, meta in mf.expected_members(manifest_doc).items()
            if names is None or name in names}


def _verify_stage(manifest_doc: dict, staged: Path, names: set[str] | None = None) -> None:
    expected = _staged_members(manifest_doc, names)
    for name, meta in expected.items():
        path = staged / name
        _ensure_regular(path)
        if path.stat().st_size != meta["size_bytes"]:
            raise ExportError("STAGE_SIZE")
        if _sha256_file(path) != meta["sha256"]:
            raise ExportError("STAGE_HASH")
    for path in staged.iterdir():
        rel = path.name
        if rel == mf.MANIFEST_NAME:
            continue
        if rel not in expected:
            raise ExportError("STAGE_UNEXPECTED", rel)


# ---------------------------------------------------------------------------
# Backups
# ---------------------------------------------------------------------------

def _backup_old(entries: list[dict], items: list[dict], target: Path,
                layout: dict) -> str | None:
    by_id = {item["candidate_id"]: item for item in items}
    old_manifest = target / mf.MANIFEST_NAME
    old_manifest_sha: str | None = None
    if old_manifest.exists():
        _ensure_regular(old_manifest)
        backup_manifest = layout["backup_manifest"]
        if backup_manifest.exists():
            raise ExportError("BACKUP_COLLISION", name=mf.MANIFEST_NAME)
        old_manifest_sha = _copy(old_manifest, backup_manifest)
    for entry in entries:
        if entry["action"] == "unchanged":
            continue
        before = by_id[entry["candidate_id"]]["before"]
        if before is None:
            continue
        audio_name = before["audio_path"]
        sidecar_name = mf.audio_sidecar_name(audio_name)
        for src_name, dst_dir, want in (
            (audio_name, layout["backup_audio"], before["audio_sha256"]),
            (sidecar_name, layout["backup_sidecar"], before["sidecar_sha256"]),
        ):
            src = target / src_name
            dst = dst_dir / src_name
            if dst.exists():
                raise ExportError("BACKUP_COLLISION")
            try:
                _ensure_regular(src)
            except ExportError:
                if before.get("state") in ("missing", "partial"):
                    continue
                raise
            actual = _copy(src, dst)
            if actual != want:
                raise ExportError("BACKUP_DRIFT", name=src_name)
    return old_manifest_sha


# ---------------------------------------------------------------------------
# Publish
# ---------------------------------------------------------------------------

def _retired_target(layout: dict, name: str) -> Path:
    return layout["retired"] / ("old-" + name)


def _known_old(rows: list[dict]) -> dict[str, set[str]]:
    """Delivered bytes a run may move away, by name.

    A name can belong to another clip of the same run (swapped names, or a new
    clip taking the name of a withdrawn one), hence one map for the whole run.
    """
    known: dict[str, set[str]] = {}
    for row in rows:
        before = row.get("before")
        if before is None or row.get("action") in ("unchanged", "conflict"):
            continue
        audio, sidecar = _pair(before["audio_path"])
        known.setdefault(audio.casefold(), set()).add(before["audio_sha256"])
        known.setdefault(sidecar.casefold(), set()).add(before["sidecar_sha256"])
    return known


def _check_live(entries: list[dict], items: list[dict], target: Path) -> None:
    """Every file at a name this run touches must be one of its known old ones."""
    known = _known_old(items)
    by_id = {item["candidate_id"]: item for item in items}
    for entry in entries:
        if entry["action"] == "unchanged":
            continue
        names = [] if entry["action"] == "withdrawn" else list(_pair(entry["name"]))
        before = by_id[entry["candidate_id"]]["before"]
        if before is not None:
            names += _pair(before["audio_path"])
        for name in names:
            live = target / name
            if not os.path.lexists(live):
                continue
            _ensure_regular(live)
            if _sha256_file(live) not in known.get(name.casefold(), ()):
                raise ExportError("FOREIGN_BYTES", name=name)


def _check_unlocked(items: list[dict], target: Path) -> None:
    """Renaming a file onto itself needs the same access as moving it away."""
    if os.name != "nt":
        return
    names = [name for item in items if item["before"] is not None
             for name in _pair(item["before"]["audio_path"])]
    for name in [*names, mf.MANIFEST_NAME]:
        live = target / name
        if not live.exists():
            continue
        try:
            _retry_locked(lambda: os.rename(live, live))
        except OSError as exc:
            raise _io_error(exc, "PUBLISH_FAILED", name=name) from exc


def _publish(manifest_doc: dict, entries: list[dict], items: list[dict],
             target: Path, layout: dict) -> None:
    expected = mf.expected_members(manifest_doc)
    # Early conflict: before any visible change verify that existing live
    # bytes are exactly the known old baseline bytes (no foreign overrides).
    _check_live(entries, items, target)
    # Move old known bytes into retired (no-replace); unchanged audio halves
    # stay visible.
    for item in items:
        before = item["before"]
        if before is None:
            continue
        if item["action"] == "unchanged":
            continue
        for src_name in (before["audio_path"],
                         mf.audio_sidecar_name(before["audio_path"])):
            live = target / src_name
            if not live.exists():
                continue
            _ensure_regular(live)
            retired = _retired_target(layout, src_name)
            if retired.exists():
                retired = layout["retired"] / ("old-" + uuid.uuid4().hex[:8] + "-" + src_name)
            _move_no_replace(live, retired)
    # Publish new bytes via verified temporary copies, no-replace.
    for entry in entries:
        if entry["action"] in ("unchanged", "withdrawn"):
            continue
        name = entry["name"]
        for src_name in (name, mf.audio_sidecar_name(name)):
            staged_path = layout["staged"] / src_name
            live = target / src_name
            tmp = layout["base"] / ("publish-" + uuid.uuid4().hex[:16])
            digest = _copy(staged_path, tmp)
            meta = expected[src_name]
            if digest != meta["sha256"]:
                with contextlib.suppress(OSError):
                    tmp.unlink()
                raise ExportError("PUBLISH_DRIFT", name=src_name)
            try:
                _publish_no_replace(tmp, live)
            except OSError as exc:
                with contextlib.suppress(OSError):
                    tmp.unlink()
                raise _io_error(exc, "PUBLISH_FAILED", name=src_name) from exc
    # Manifest last; previous manifest is history, never overwritten.
    live_manifest = target / mf.MANIFEST_NAME
    if live_manifest.exists():
        retired_manifest = _retired_target(layout, "manifest-" + uuid.uuid4().hex[:16] + ".json")
        _move_no_replace(live_manifest, retired_manifest)
    tmp_manifest = layout["base"] / ("manifest-" + uuid.uuid4().hex[:16] + ".json")
    shutil.copyfile(layout["staged_manifest"], tmp_manifest)
    with open(tmp_manifest, "r+b") as fh:
        os.fsync(fh.fileno())
    if _sha256_file(tmp_manifest) != mf.sha256_bytes(mf.dumps(manifest_doc)):
        with contextlib.suppress(OSError):
            tmp_manifest.unlink()
        raise ExportError("MANIFEST_DRIFT")
    try:
        _publish_no_replace(tmp_manifest, live_manifest)
    except OSError as exc:
        with contextlib.suppress(OSError):
            tmp_manifest.unlink()
        raise _io_error(exc, "PUBLISH_MANIFEST_FAILED", name=mf.MANIFEST_NAME) from exc


def _move_no_replace(src: Path, dst: Path) -> None:
    if dst.exists():
        raise ExportError("TARGET_EXISTS")
    _ensure_regular(src)
    if os.name == "nt":
        _retry_locked(lambda: os.rename(src, dst))
    else:
        os.link(src, dst, follow_symlinks=False)
        src.unlink()


def _publish_no_replace(src: Path, dst: Path) -> None:
    if dst.exists():
        raise ExportError("TARGET_EXISTS")
    _ensure_regular(src)
    if os.name == "nt":
        _retry_locked(lambda: os.rename(src, dst))
    else:
        os.link(src, dst, follow_symlinks=False)
        src.unlink()


# ---------------------------------------------------------------------------
# Target verification
# ---------------------------------------------------------------------------

def _verify_target(manifest_doc: dict, target: Path, *, lenient: bool,
                   names: set[str] | None = None) -> dict:
    """Check the live manifest and the files in ``names`` (default: all).

    A run answers for the files it published. A retained clip the user changed
    meanwhile is reported by the next preview and by ``export.verify``.
    """
    report: dict[str, Any] = {"status": "ok", "issues": []}
    manifest_path = target / mf.MANIFEST_NAME
    try:
        _ensure_regular(manifest_path)
        raw = manifest_path.read_bytes()
    except (ExportError, OSError):
        if not lenient:
            report["status"] = "invalid"
            report["issues"].append({"code": "manifest_missing"})
        return report
    try:
        live = mf.parse(raw)
        mf.validate(live)
    except mf.ManifestError:
        report["status"] = "invalid"
        report["issues"].append({"code": "manifest_invalid"})
        return report
    if live["run_id"] != manifest_doc["run_id"]:
        report["status"] = "invalid"
        report["issues"].append({"code": "manifest_run_mismatch"})
        return report
    if mf.sha256_bytes(raw) != mf.sha256_bytes(mf.dumps(manifest_doc)):
        report["status"] = "invalid"
        report["issues"].append({"code": "manifest_drift"})
        return report
    expected = mf.expected_members(manifest_doc)
    for audio in (e["name"] for e in manifest_doc["entries"]):
        for name in _pair(audio):
            if names is not None and name not in names:
                continue
            path = target / name
            try:
                _ensure_regular(path)
            except ExportError:
                report["issues"].append({"code": "missing_member", "name": name})
                continue
            meta = expected[name]
            if path.stat().st_size != meta["size_bytes"]:
                report["issues"].append({"code": "size_mismatch", "name": name})
                continue
            if _sha256_file(path) != meta["sha256"]:
                report["issues"].append({"code": "hash_mismatch", "name": name})
    if report["issues"]:
        report["status"] = "invalid"
    return report


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------

def recover(p: Project, tools: dict, q: dict) -> dict:
    action = q.get("action")
    if action not in _RECOVER_ACTIONS:
        raise ExportError("BAD_ACTION")
    token_mut = q.get("mutation_token")
    if not isinstance(token_mut, str) or not token_mut:
        raise ExportError("BAD_TOKEN")
    args = _validate_args(p, q, need_work_root=False)
    if not ledger.schema_ready(p):
        raise ExportError("NO_LEDGER")
    target_id, _token = _resolve_target(p, args["target"])
    if target_id is None:
        raise ExportError("NO_TARGET")
    intent = _existing_unfinished_intent(p, target_id)
    if intent is None:
        raise ExportError("NO_PENDING")
    run_id = intent["run_id"]
    # Staging and backups are where the interrupted run put them, whatever work
    # root is selected now.
    work_root = args["work_root"]
    if isinstance(intent.get("work_root_absolute"), str):
        work_root = Path(intent["work_root_absolute"])
    if work_root is None:
        raise ExportError("BAD_WORK_ROOT", tr("work_root fehlt", "The work folder is missing"))
    if not work_root.is_dir():
        raise ExportError("WORK_ROOT_MISSING",
                          tr("Das Arbeitsverzeichnis des unterbrochenen Exports fehlt. "
                             "Bitte den Ordner wiederherstellen (auch leer).",
                             "The work folder of the interrupted export is missing. Please "
                             "restore the folder (it may be empty)."))
    layout = _work_layout(_real_local_abs(work_root, "BAD_WORK_ROOT"), run_id)
    if action == "rollback":
        return _recover_rollback(p, tools, q, intent, layout, args["target"])
    try:
        manifest_raw = layout["staged_manifest"].read_bytes()
        staged_manifest = mf.parse(manifest_raw)
        mf.validate(staged_manifest)
    except (OSError, mf.ManifestError) as exc:
        raise ExportError("STAGE_MISSING") from exc
    if staged_manifest["run_id"] != run_id:
        raise ExportError("STAGE_RUN_MISMATCH")
    expected_manifest = intent.get("manifest_sha256")
    if not isinstance(expected_manifest, str) or \
            mf.sha256_bytes(manifest_raw) != expected_manifest:
        raise ExportError("STAGE_CORRUPT")
    return _recover_finish(p, tools, q, intent, layout, args["target"])


def _recover_finish(p: Project, tools: dict, q: dict, intent: dict,
                    layout: dict, target: Path) -> dict:
    run_id = intent["run_id"]
    state = intent["state"]
    entries = intent["entries_new"]
    withdrawn = intent.get("entries_withdrawn") or []
    published = _published_names(entries)
    if not _staged_intact(layout, published):
        raise ExportError("STAGE_CORRUPT")
    staged_manifest = mf.parse(layout["staged_manifest"].read_bytes())
    expected_map = mf.expected_members(staged_manifest)
    # A visible manifest must be either the known old one or this run's new
    # one. Anything else was added or changed externally and blocks finish.
    if "old_manifest_sha256" in intent:
        live_manifest = target / mf.MANIFEST_NAME
        if live_manifest.exists():
            _ensure_regular(live_manifest)
            live_manifest_sha = _sha256_file(live_manifest)
            allowed_manifests = {intent.get("manifest_sha256")}
            old_manifest_sha = intent.get("old_manifest_sha256")
            if isinstance(old_manifest_sha, str):
                allowed_manifests.add(old_manifest_sha)
            if live_manifest_sha not in allowed_manifests:
                raise ExportError("FOREIGN_BYTES", name=mf.MANIFEST_NAME)
    # Ensure backup of all old pairs exists before any visible change.
    _backup_missing_check(layout, intent)
    # Validate original authorization. New intents store a target-independent
    # candidate snapshot (folder full preview); old intents use the previous
    # target-state reconstruction.
    candidate_ids = intent.get("candidate_ids")
    authorization_hash = intent.get("authorization_hash")
    if isinstance(candidate_ids, list) and isinstance(authorization_hash, str):
        current = _authorization(p, tools, candidate_ids, target)
        if current.get("preview_hash") != authorization_hash:
            raise ExportError("AUTHORIZATION_STALE", hint="rollback")
    else:
        current = _folder_preview_from_intent(p, tools, intent)
        if current.get("preview_hash") != intent["preview_hash"]:
            raise ExportError("AUTHORIZATION_STALE", hint="rollback")
        for b in current.get("blocked", []):
            if b.get("candidate_id") is not None:
                raise ExportError("AUTHORIZATION_STALE", hint="rollback")
    if any(_withdrawal_reason(p, row["candidate_id"]) is None for row in withdrawn):
        raise ExportError("AUTHORIZATION_STALE", hint="rollback")
    if not _staged_intact(layout, published):
        raise ExportError("STAGE_CORRUPT")
    # Publish remaining members; skip bytes already equal to intended.
    items = intent.get("entries_before") or []
    by_id = {row["candidate_id"]: row for row in items}
    # Verify currently published actual bytes on partial publication. Old
    # bytes may still be live after a crash before their retirement.
    known = _known_old(items)
    for entry in entries:
        for src_name in _pair(entry["name"]):
            if src_name not in expected_map:
                raise ExportError("STAGE_CORRUPT", name=src_name)
            live = target / src_name
            if not live.exists():
                continue
            _ensure_regular(live)
            if _sha256_file(live) not in {expected_map[src_name]["sha256"],
                                          *known.get(src_name.casefold(), ())}:
                raise ExportError("FOREIGN_BYTES", name=src_name)
    if state == "prepared":
        p.mutate("export.managed.finish.publishing",
                 q["mutation_token"] + ".publishing",
                 {"run_id": run_id},
                 lambda: (ledger.transition(p, run_id, "prepared", "publishing", {}, _now()),
                          {"state": "publishing"})[1])
    elif state not in ("publishing",):
        raise ExportError("BAD_STATE", state)

    _publish_resume(staged_manifest, entries + withdrawn, by_id, target, layout)

    report = _verify_target(staged_manifest, target, lenient=False, names=published)
    if report["status"] != "ok":
        raise ExportError("POST_PUBLISH_CONFLICT", report=report)

    def _commit() -> dict:
        payload = ledger.load_intent(p, run_id)
        if payload.get("state") != "publishing":
            raise ledger.LedgerError("STALE_RUN")
        ledger.transition(p, run_id, "publishing", "committed",
                          {"published_verified_at": _now(), "historical": True}, _now())
        run_full = ledger.load_intent(p, run_id)
        ledger.commit_delivery(p, run_full, entries, _now(),
                               withdrawn=[w["candidate_id"] for w in withdrawn])
        return {"committed": True, "run_id": run_id}

    p.mutate("export.managed.finish.commit", q["mutation_token"] + ".commit",
             {"run_id": run_id}, _commit)
    _cleanup(layout)
    return {"run_id": run_id, "kind": MANAGED_KIND,
            "target": str(intent["target_root_absolute"]), "action": "finish",
            "recovered": True, "entries": len(entries), "status": "ok",
            "foreign": [], "not_restored": []}


def _recover_rollback(p: Project, tools: dict, q: dict, intent: dict,
                     layout: dict, target: Path) -> dict:
    run_id = intent["run_id"]
    state = intent["state"]
    if state == "prepared":
        p.mutate("export.managed.rollback.mark",
                 q["mutation_token"] + ".mark",
                 {"run_id": run_id},
                 lambda: (ledger.transition(p, run_id, "prepared", "rolling_back",
                                            {"reason": "explicit_rollback"}, _now()),
                          {"state": "rolling_back"})[1])
        state = "rolling_back"
    elif state not in ("publishing", "rolling_back"):
        raise ExportError("BAD_STATE", state)
    if state == "publishing":
        p.mutate("export.managed.rollback.mark",
                 q["mutation_token"] + ".mark2",
                 {"run_id": run_id},
                 lambda: (ledger.transition(p, run_id, "publishing", "rolling_back",
                                            {"reason": "explicit_rollback"}, _now()),
                          {"state": "rolling_back"})[1])

    # From here on: put away what this run published, bring back what it moved,
    # and leave every other file alone. Foreign files are named in the answer
    # but never stop the rollback, otherwise the target stays blocked for good.
    entries = intent["entries_new"]
    new_members = _intended_members(layout, entries)
    work_lost = not layout["base"].exists()
    foreign: list[str] = []
    not_restored: list[str] = []

    def live_sha(name: str) -> str | None:
        path = target / name
        if not os.path.lexists(path):
            return None
        try:
            _ensure_regular(path)
        except ExportError:
            return "foreign"
        return _sha256_file(path)

    retire = [name for name, sha in new_members.items() if live_sha(name) == sha]
    restore: list[tuple[str, str, Path]] = []
    for row in intent.get("entries_before") or []:
        before = row.get("before")
        if before is None:
            continue
        audio, sidecar = _pair(before["audio_path"])
        for name, want, backup_dir in (
            (audio, before["audio_sha256"], layout["backup_audio"]),
            (sidecar, before["sidecar_sha256"], layout["backup_sidecar"]),
        ):
            if name not in retire:
                sha = live_sha(name)
                if sha == want:
                    # Alter Stand wurde nie verschoben oder ist bereits
                    # wiederhergestellt.
                    continue
                if sha is not None:
                    foreign.append(name)
                    continue
            if before.get("state") == "missing":
                # Der alte Zustand dieses Paares war "fehlt"; es gibt nichts
                # wiederherzustellen und auch keine Sicherung.
                continue
            backup = backup_dir / name
            if not backup.exists():
                if before.get("state") == "partial":
                    continue
                if work_lost:
                    not_restored.append(name)
                    continue
                raise ExportError("BACKUP_MISSING", name=name)
            if _sha256_file(backup) != want:
                raise ExportError("BACKUP_DRIFT", name=name)
            restore.append((name, want, backup))
    known = _known_old(intent.get("entries_before") or [])
    for name in new_members:
        sha = live_sha(name)
        if sha is not None and name not in retire and name not in foreign \
                and sha not in known.get(name.casefold(), ()):
            foreign.append(name)

    old_manifest_sha = intent.get("old_manifest_sha256")
    manifest_sha = live_sha(mf.MANIFEST_NAME)
    retire_manifest = manifest_sha is not None and manifest_sha == intent.get("manifest_sha256")
    if isinstance(old_manifest_sha, str) and (manifest_sha is None or retire_manifest):
        backup_manifest = layout.get("backup_manifest")
        if backup_manifest is not None and backup_manifest.is_file():
            if _sha256_file(backup_manifest) != old_manifest_sha:
                raise ExportError("BACKUP_DRIFT", name=mf.MANIFEST_NAME)
            restore.append((mf.MANIFEST_NAME, old_manifest_sha, backup_manifest))
        elif work_lost:
            not_restored.append(mf.MANIFEST_NAME)
        else:
            raise ExportError("BACKUP_MISSING", name=mf.MANIFEST_NAME)
    elif manifest_sha is not None and not retire_manifest and manifest_sha != old_manifest_sha:
        foreign.append(mf.MANIFEST_NAME)
    if retire_manifest:
        retire.append(mf.MANIFEST_NAME)

    layout["backup_new"].mkdir(parents=True, exist_ok=True)
    for name in retire:
        _move_no_replace(target / name,
                         layout["backup_new"] / (uuid.uuid4().hex[:8] + "-" + name))
    for name, want, backup in restore:
        tmp = layout["base"] / ("restore-" + uuid.uuid4().hex[:16])
        if _copy(backup, tmp) != want:
            with contextlib.suppress(OSError):
                tmp.unlink()
            raise ExportError("BACKUP_DRIFT", name=name)
        _publish_no_replace(tmp, target / name)

    def _mark() -> dict:
        ledger.transition(p, run_id, "rolling_back", "rolled_back",
                          {"rolled_back_at": _now()}, _now())
        return {"rolled_back": True}

    p.mutate("export.managed.rollback.done", q["mutation_token"] + ".done",
             {"run_id": run_id}, _mark)
    _cleanup(layout)
    return {"run_id": run_id, "kind": MANAGED_KIND,
            "target": str(intent["target_root_absolute"]), "action": "rollback",
            "recovered": True, "entries": 0, "status": "ok",
            "foreign": sorted(foreign), "not_restored": sorted(not_restored)}


def _intended_members(layout: dict, entries: list[dict]) -> dict[str, str]:
    """``{name: sha256}`` of the files an interrupted run wanted to publish."""
    try:
        expected = mf.expected_members(mf.parse(layout["staged_manifest"].read_bytes()))
    except (OSError, mf.ManifestError):
        expected = {}
    out: dict[str, str] = {}
    for entry in entries:
        for name, key in zip(_pair(entry["name"]), ("audio_sha256", "sidecar_sha256")):
            sha = entry.get(key) or expected.get(name, {}).get("sha256")
            if sha:
                out[name] = sha
    return out


def _folder_preview_from_intent(p: Project, tools: dict, intent: dict) -> dict:
    entries = intent.get("entries_before") or []
    ids = [row["candidate_id"] for row in entries]
    if not ids:
        ids = [e["candidate_id"] for e in (intent.get("entries_new") or [])]
    work_root = intent.get("work_root_absolute")
    mode = intent.get("mode", "full")
    q = {
        "candidate_ids": sorted(ids),
        "target": str(Path(intent["target_root_absolute"])),
        "kind": MANAGED_KIND,
        "mode": mode,
    }
    if isinstance(work_root, str):
        q["work_root"] = work_root
    current = preview(p, tools, q)
    # Recompute using the managed preview hash semantics against the intent's
    # original work_root so the fingerprint binds fully.
    token = _target_token(
        Path(intent["target_root_absolute"]),
        Path(work_root) if isinstance(work_root, str) else None,
    )
    target_id = _target_row(p, token)
    baseline = ledger.baseline_map(p, target_id) if target_id else {}
    actual = _actual_pair_state(Path(intent["target_root_absolute"]), baseline) if baseline else {}
    for item in current["items"]:
        base = baseline.get(item["candidate_id"])
        if base is None:
            continue
        state = actual.get(item["candidate_id"], "missing")
        if state == "conflict":
            item["action"] = "conflict"
        elif base["logical_path"] != item["name"]:
            item["action"] = "renamed"
        elif state == "missing":
            item["action"] = "changed"
        elif state == "valid" and base["stable_fingerprint"] == item["stable_fingerprint"]:
            item["action"] = "unchanged"
        else:
            item["action"] = "changed"
    current["preview_hash"] = _preview_hash(
        current["items"], current["blocked"], token,
        Path(work_root) if isinstance(work_root, str) else None,
    )
    return current


def _staged_intact(layout: dict, names: set[str] | None = None) -> bool:
    try:
        raw = layout["staged_manifest"].read_bytes()
        doc = mf.parse(raw)
        mf.validate(doc)
    except (OSError, mf.ManifestError):
        return False
    expected = _staged_members(doc, names)
    for name, meta in expected.items():
        path = layout["staged"] / name
        try:
            _ensure_regular(path)
        except ExportError:
            return False
        if path.stat().st_size != meta["size_bytes"] or _sha256_file(path) != meta["sha256"]:
            return False
    return True


def _backup_missing_check(layout: dict, intent: dict) -> None:
    changed_ids = {
        entry["candidate_id"]
        for key in ("entries_new", "entries_withdrawn") for entry in (intent.get(key) or [])
    }
    for row in intent.get("entries_before") or []:
        if row.get("candidate_id") not in changed_ids:
            # Unveraenderte Baseline-Paare werden weder bewegt noch gesichert.
            continue
        before = row.get("before")
        if before is None or before.get("state") == "missing":
            # Ein neu anzulegendes oder im alten Zustand fehlendes Paar hat
            # keine Sicherung, die geprueft werden koennte.
            continue
        for src_name, dir_key in (
            (before["audio_path"], "backup_audio"),
            (mf.audio_sidecar_name(before["audio_path"]), "backup_sidecar"),
        ):
            live = Path(intent["target_root_absolute"]) / src_name
            if not live.exists():
                continue
            backup = layout[dir_key] / src_name
            try:
                _ensure_regular(backup)
            except ExportError as exc:
                if before.get("state") == "partial":
                    continue  # was already gone; the live file is this run's
                raise ExportError("BACKUP_MISSING", name=src_name) from exc
            want = before["audio_sha256"] if src_name == before["audio_path"] else before["sidecar_sha256"]
            if _sha256_file(backup) != want:
                raise ExportError("BACKUP_DRIFT", name=src_name)


def _publish_resume(manifest_doc: dict, entries: list[dict], by_id: dict[str, dict],
                    target: Path, layout: dict) -> None:
    expected = mf.expected_members(manifest_doc)
    # Finish old-byte retirements if still present.
    for entry in entries:
        base = by_id.get(entry["candidate_id"])
        if base is None or base["before"] is None:
            continue
        before = base["before"]
        for src_name in (before["audio_path"], mf.audio_sidecar_name(before["audio_path"])):
            live = target / src_name
            if not live.exists():
                continue
            _ensure_regular(live)
            digest = _sha256_file(live)
            old_hash = (before["audio_sha256"] if src_name == before["audio_path"]
                        else before["sidecar_sha256"])
            if digest == old_hash:
                retired = _retired_target(layout, src_name)
                if retired.exists():
                    retired = layout["retired"] / ("old-" + uuid.uuid4().hex[:8] + "-" + src_name)
                _move_no_replace(live, retired)
                continue
            if src_name in expected and digest == expected[src_name]["sha256"]:
                # Neuer Inhalt wurde bereits am selben Pfad veroeffentlicht.
                continue
            raise ExportError("FOREIGN_BYTES", name=src_name)
    # Publish remaining new bytes.
    for entry in entries:
        if entry["action"] in ("unchanged", "withdrawn"):
            continue
        for src_name in (entry["name"], mf.audio_sidecar_name(entry["name"])):
            live = target / src_name
            meta = expected[src_name]
            if live.exists():
                if _sha256_file(live) != meta["sha256"]:
                    raise ExportError("FOREIGN_BYTES", name=src_name)
                continue
            staged_path = layout["staged"] / src_name
            try:
                _ensure_regular(staged_path)
            except ExportError as exc:
                raise ExportError("STAGE_CORRUPT") from exc
            tmp = layout["base"] / ("resume-" + uuid.uuid4().hex[:16])
            if _copy(staged_path, tmp) != meta["sha256"]:
                with contextlib.suppress(OSError):
                    tmp.unlink()
                raise ExportError("PUBLISH_DRIFT", name=src_name)
            _publish_no_replace(tmp, live)
    # Manifest last.
    live_manifest = target / mf.MANIFEST_NAME
    manifest_bytes = mf.dumps(manifest_doc)
    expected_manifest = mf.sha256_bytes(manifest_bytes)
    if live_manifest.exists():
        try:
            if _sha256_file(live_manifest) == expected_manifest:
                return
        except OSError:
            pass
        retired = _retired_target(layout, "manifest-" + uuid.uuid4().hex[:16] + ".json")
        _move_no_replace(live_manifest, retired)
    tmp_manifest = layout["base"] / ("resume-manifest-" + uuid.uuid4().hex[:16] + ".json")
    shutil.copyfile(layout["staged_manifest"], tmp_manifest)
    with open(tmp_manifest, "r+b") as fh:
        os.fsync(fh.fileno())
    if _sha256_file(tmp_manifest) != expected_manifest:
        with contextlib.suppress(OSError):
            tmp_manifest.unlink()
        raise ExportError("MANIFEST_DRIFT")
    _publish_no_replace(tmp_manifest, live_manifest)


def _cleanup(layout: dict) -> None:
    # Only private data; never touch visible target files here.
    with contextlib.suppress(OSError):
        if layout["staged"].exists():
            shutil.rmtree(layout["staged"])


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def status(p: Project, q: dict) -> dict:
    """Read-only pending status for a managed target."""
    args = _validate_args(p, q, need_work_root=False)
    target_id, _token = _resolve_target(p, args["target"])
    pending = _existing_unfinished_intent(p, target_id) if target_id is not None else None
    return {
        "kind": MANAGED_KIND,
        "pending": pending is not None,
        "run_id": pending.get("run_id") if pending else None,
        "state": pending.get("state") if pending else None,
        "work_root_remembered": _remembered_work_root(p, target_id) is not None,
    }


def handle(p: Project, tools: dict, method: str, q: dict) -> dict:
    if not isinstance(method, str):
        raise ExportError("BAD_METHOD")
    if not isinstance(q, dict):
        raise ExportError("BAD_PARAMS")
    if method == "export.preview":
        return preview(p, tools, q)
    if method == "export.start":
        return start(p, tools, q)
    if method == "export.recover":
        return recover(p, tools, q)
    if method == "export.status":
        return status(p, q)
    raise ExportError("UNKNOWN_METHOD")


METHODS = ("export.preview", "export.start", "export.recover", "export.status")

__all__ = ["handle", "preview", "start", "recover", "status", "METHODS", "MANAGED_KIND"]
