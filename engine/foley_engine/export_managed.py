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
* Manifest als letzte sichtbare Datei; Ledger-Commit erst nach vollstaendiger
  Zielpruefung;
* fremde/veraenderte Bytes blockieren (inkl. extern angereicherte Provenance);
* Pending-Intent blockiert neue Ausgabe; ``finish``/``rollback`` setzen nach
  tatsaechlicher Pruefung fort; fremde Bytes blockieren beide Aktionen.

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
import uuid
from pathlib import Path
from typing import Any

from . import ledger, manifest as mf
from .delivery import ExportError, preview as _folder_preview
from .store import Project, StoreError

MANAGED_KIND = "managed"
_HEX64 = re.compile(r"^[a-f0-9]{64}$")
_RECOVER_ACTIONS = ("finish", "rollback")
_RETIRED_LIMIT = 50_000
_PENDING_STATES = ("preparing", "prepared", "publishing", "rolling_back")


# ---------------------------------------------------------------------------
# Path / IO helpers
# ---------------------------------------------------------------------------

def _real_local_abs(raw: Any, code: str) -> Path:
    if not isinstance(raw, (str, os.PathLike)):
        raise ExportError(code, "Pfad fehlt")
    text = os.fspath(raw)
    if not text or "\x00" in text:
        raise ExportError(code, "Pfad leer")
    if not os.path.isabs(text):
        raise ExportError(code, "Pfad muss absolut sein")
    if text.startswith("\\\\") or text.startswith("//"):
        raise ExportError("UNC_NOT_SUPPORTED", "UNC-Pfade nicht unterstuetzt")
    stripped = text[2:] if len(text) >= 2 and text[1] == ":" else text
    if ":" in stripped:
        raise ExportError("ADS_NOT_SUPPORTED", "Alternate Data Streams nicht unterstuetzt")
    if _is_reparse_chain(Path(text)):
        raise ExportError("REPARSE_NOT_SUPPORTED", "Reparse Point im Pfad")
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
        raise ExportError(code, f"Verzeichnis fehlt: {path}") from exc
    if not stat.S_ISDIR(st.st_mode):
        raise ExportError(code, "Kein Verzeichnis")
    if _is_reparse(path):
        raise ExportError("REPARSE_NOT_SUPPORTED", "Reparse Point")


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
        raise ExportError("FILE_MISSING", f"Datei fehlt: {path.name}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise ExportError(code, "Keine regulaere Datei")
    if os.name == "nt" and getattr(st, "st_file_attributes", 0) & 0x400:
        raise ExportError("REPARSE_NOT_SUPPORTED", "Reparse Point in Datei")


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
        raise ExportError("WORK_ROOT_INVALID", "Pfad ausserhalb des Work-Roots") from exc
    current = work_root
    _ensure_existing_dir(current, "WORK_ROOT_MISSING")
    for part in rel.parts:
        current = current / part
        try:
            st = current.lstat()
        except FileNotFoundError:
            current.mkdir()
            if _is_reparse(current) or not current.is_dir():
                raise ExportError("WORK_ROOT_INVALID", "Unterverzeichnis beschaedigt")
            continue
        if _is_reparse(current) or not stat.S_ISDIR(st.st_mode):
            raise ExportError("WORK_ROOT_INVALID", "Unterverzeichnis beschaedigt")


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
        raise ExportError("PATH_INSIDE_PROJECT", "Verwaltetes Ziel liegt im Projekt")
    work_root_raw = q.get("work_root")
    if need_work_root and work_root_raw is None:
        raise ExportError("BAD_WORK_ROOT", "work_root fehlt")
    work_root: Path | None = None
    if work_root_raw is not None:
        work_root = _real_local_abs(work_root_raw, "BAD_WORK_ROOT")
        _ensure_existing_dir(work_root, "WORK_ROOT_MISSING")
        if os.path.normcase(str(work_root)) == os.path.normcase(str(target)):
            raise ExportError("TARGET_EQUALS_WORK")
        if not _same_volume(target, work_root):
            raise ExportError("VOLUME_MISMATCH", "Ziel und Work-Root auf unterschiedlichen Volumes")
        if _within(p.root, work_root) or _within(work_root, p.root):
            raise ExportError("PATH_INSIDE_PROJECT", "Work-Root liegt im Projekt")
        if _within(target, work_root) or _within(work_root, target):
            raise ExportError("NESTED_ROOTS", "Ziel und Work-Root duerfen nicht verschachtelt sein")
    mode = user_q.get("mode", "full")
    if mode not in ("full", "delta"):
        raise ExportError("BAD_MODE", "Nur full oder delta fuer verwaltetes Ziel")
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
    canonical = os.path.normcase(os.path.realpath(str(target)))
    doc = {"schema": "managed-target-v2", "target": canonical}
    if work_root is not None:
        doc["work_root"] = os.path.normcase(os.path.realpath(str(work_root)))
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _logical_id(token: str) -> str:
    return "tgt-" + token[:24] + "-" + MANAGED_KIND


# ---------------------------------------------------------------------------
# Baseline actual-state resolution
# ---------------------------------------------------------------------------

def _actual_pair_state(target: Path, baseline: dict[str, dict]) -> dict[str, str]:
    states: dict[str, str] = {}
    for cid, base in baseline.items():
        audio = target / base["logical_path"]
        sidecar = target / mf.audio_sidecar_name(base["logical_path"])
        a_exists = audio.exists()
        s_exists = sidecar.exists()
        if not a_exists and not s_exists:
            states[cid] = "missing"
            continue
        if a_exists != s_exists:
            states[cid] = "conflict"
            continue
        try:
            _ensure_regular(audio)
            _ensure_regular(sidecar)
        except ExportError:
            states[cid] = "conflict"
            continue
        if _sha256_file(audio) != base["audio_sha256"]:
            states[cid] = "conflict"
            continue
        if _sha256_file(sidecar) != base["sidecar_sha256"]:
            states[cid] = "conflict"
            continue
        states[cid] = "valid"
    return states


def _is_own_managed(name: str, baseline: dict[str, dict]) -> bool:
    for base in baseline.values():
        if base["logical_path"] == name or \
                mf.audio_sidecar_name(base["logical_path"]) == name:
            return True
    return False


# ---------------------------------------------------------------------------
# Preview
# ---------------------------------------------------------------------------

def preview(p: Project, tools: dict, q: dict) -> dict:
    args = _validate_args(p, q, need_work_root=False)
    requested_mode = args["preview_args"]["mode"]
    # Der Folder-Vollpreview liefert zustandsunabhaengig die Kandidaten-
    # Autorisierung. Dieselbe Auflösung wird fuer den Managed-Preview
    # wiederverwendet, statt sie fuer einen zweiten Snapshot zu wiederholen.
    folder_args = dict(args["preview_args"])
    folder_args["mode"] = "full"
    folder = _folder_preview(p, tools, folder_args)
    token = _target_token(args["target"], args["work_root"])
    target_id = _target_row(p, token)
    baseline = ledger.baseline_map(p, target_id) if target_id else {}
    actual = _actual_pair_state(args["target"], baseline) if baseline else {}

    items: list[dict] = []
    blocked = list(folder["blocked"])
    selected_ids = {i["candidate_id"] for i in folder["items"] if i["action"] != "conflict"}

    for rule in folder["items"]:
        cid = rule["candidate_id"]
        if cid not in selected_ids:
            continue
        base = baseline.get(cid)
        before: dict | None = None
        action = "new"
        if base is not None:
            state = actual.get(cid, "missing")
            if state == "conflict":
                blocked.append({"candidate_id": cid, "reasons": [{"code": "foreign_or_changed"}]})
                continue
            before = {
                "audio_path": base["logical_path"],
                "audio_path_key": base["path_key"],
                "audio_sha256": base["audio_sha256"],
                "sidecar_sha256": base["sidecar_sha256"],
                "state": state,
            }
            if base["logical_path"] != rule["name"]:
                action = "renamed"
            elif state == "missing":
                action = "changed"
            elif state == "valid" and base["stable_fingerprint"] == rule["stable_fingerprint"]:
                action = "unchanged"
            else:
                action = "changed"
        item = dict(rule)
        item["action"] = action
        item["before"] = before
        item["managed_kind"] = MANAGED_KIND
        items.append(item)

    # Name collisions target-wide (case-insensitive), also blocking names in
    # target that are foreign (not owned in any baseline path).
    seen: dict[str, str] = {}
    for item in items:
        if item["action"] == "unchanged":
            continue
        for nm in (item["name"], mf.audio_sidecar_name(item["name"])):
            key = nm.casefold()
            if key in seen:
                blocked.append({"candidate_id": item["candidate_id"],
                                "reasons": [{"code": "name_collision", "name": nm}]})
                break
            seen[key] = item["candidate_id"]
    retention: dict[str, str] = {}
    selected_now = {i["candidate_id"] for i in items}
    for cid, base in baseline.items():
        if cid in selected_now:
            continue
        retention[base["path_key"]] = cid
        retention[mf.audio_sidecar_name(base["logical_path"]).casefold()] = cid
    for item in items:
        if item["action"] == "unchanged":
            continue
        if item["name"].casefold() in retention or \
                mf.audio_sidecar_name(item["name"]).casefold() in retention:
            blocked.append({"candidate_id": item["candidate_id"],
                            "reasons": [{"code": "name_collision_retained"}]})
    # Foreign collisions in target must not be adopted or overwritten.
    for item in items:
        if item["action"] == "unchanged":
            continue
        for nm in (item["name"], mf.audio_sidecar_name(item["name"])):
            if _is_own_managed(nm, baseline):
                continue
            path = args["target"] / nm
            if path.exists():
                blocked.append({"candidate_id": item["candidate_id"],
                                "reasons": [{"code": "foreign_target_file", "name": nm}]})
                break

    eligible = [i for i in items
                if i["action"] not in ("unchanged", "conflict") and
                i["candidate_id"] not in {b.get("candidate_id") for b in blocked}]
    fingerprint = _preview_hash(items, blocked, token, args["work_root"])
    return {
        "preview_hash": fingerprint,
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
        "selected_count": len(items),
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
    args = _validate_args(p, q, need_work_root=True)
    work_root = args["work_root"]
    assert work_root is not None
    token = _target_token(args["target"], work_root)
    fingerprint = q.get("preview_hash")
    mode = args["preview_args"]["mode"]
    if not isinstance(fingerprint, str) or not _HEX64.match(fingerprint):
        raise ExportError("BAD_PREVIEW_HASH")
    current = preview(p, tools, {
        "candidate_ids": q.get("candidate_ids"),
        "target": str(args["target"]),
        "work_root": str(work_root),
        "kind": MANAGED_KIND,
        "mode": mode,
    })
    if current["preview_hash"] != fingerprint:
        raise ExportError("STALE_PREVIEW")
    if current["count"] == 0:
        if current["unchanged_count"] > 0 and not current["blocked"]:
            return {"run_id": None, "count": 0, "verified": True,
                    "name": None, "status": "no_changes"}
        raise ExportError("NOTHING_TO_EXPORT", blocked=current["blocked"])

    # Pending intent blocks a new delivery to the same target.
    if ledger.schema_ready(p):
        existing_target_id = _target_row(p, token)
        if existing_target_id is not None:
            pending = _existing_unfinished_intent(p, existing_target_id)
            if pending is not None:
                raise ExportError("DELIVERY_PENDING", run_id=pending["run_id"])

    # Zustandsunabhaengige Kandidaten-Autorisierung aus dem Managed-Preview;
    # sie ignoriert Baselines/Zielbestand und bindet Auswahl, Revision, Review,
    # QC und Namen. So bleibt die Freigabe im Recovery pruefbar, auch wenn der
    # Managed-Lauf das Ziel bereits (teilweise) veraendert hat.
    candidate_ids = list(args["preview_args"]["candidate_ids"])
    authorization_hash = current["authorization_hash"]

    run_id = str(uuid.uuid4())
    layout = _work_layout(work_root, run_id)
    for key in ("base", "staged", "backup_audio", "backup_sidecar", "backup_new"):
        _mkdir_private(layout[key], work_root)
    _mkdir_private(layout["retired"], work_root)
    if not _same_volume(layout["staged"], args["target"]):
        raise ExportError("VOLUME_MISMATCH", "Staging und Ziel auf unterschiedlichen Volumes")

    entries = _materialize(p, tools, current["items"], layout, mode)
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
        entries,
    )
    mf.validate(manifest_doc)
    manifest_bytes = mf.dumps(manifest_doc)
    with open(layout["staged_manifest"], "xb") as fh:
        fh.write(manifest_bytes)
        fh.flush()
        os.fsync(fh.fileno())

    _verify_stage(manifest_doc, layout["staged"])
    old_manifest_sha = _backup_old(entries, current["items"], args["target"], layout)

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
            for it in current["items"]
        ],
        "entries_new": entries,
        "manifest_sha256": mf.sha256_bytes(manifest_bytes),
        # None means the managed target had no manifest before this run.
        "old_manifest_sha256": old_manifest_sha,
        "members": mf.expected_members(manifest_doc),
        "created_at": _now(),
    }

    def _mut() -> dict:
        ledger.ensure_schema(p)
        target_id = ledger.register_target(
            p, project_id=p.id, canonical_root_ref=token,
            logical_target_id=current["logical_target_id"],
            kind=MANAGED_KIND, now=_now(),
        )
        pending = _existing_unfinished_intent(p, target_id)
        if pending is not None:
            raise ledger.LedgerError("DELIVERY_PENDING:" + str(pending["run_id"]))
        intent["target_id"] = target_id
        ledger.append_intent(p, intent)
        return {"run_id": run_id, "target_id": target_id}

    p.mutate("export.managed.start", q["mutation_token"],
             {"candidate_ids": q.get("candidate_ids"),
              "target_token": token,
              "preview_hash": fingerprint}, _mut)

    # Publishing state committed BEFORE first visible asset move.
    def _commit_publishing() -> dict:
        ledger.transition(p, run_id, "prepared", "publishing", {}, _now())
        return {"state": "publishing"}

    p.mutate("export.managed.publish", q["mutation_token"] + ".publish",
             {"run_id": run_id}, _commit_publishing)

    try:
        _publish(manifest_doc, entries, current["items"], args["target"], layout)
    except ExportError:
        # Stay in publishing; recovery must decide explicitly.
        raise

    report = _verify_target(manifest_doc, args["target"], lenient=False)
    if report["status"] != "ok":
        raise ExportError("POST_PUBLISH_CONFLICT", report=report)

    def _commit() -> dict:
        payload = ledger.load_intent(p, run_id)
        if payload.get("state") != "publishing":
            raise ledger.LedgerError("STALE_RUN")
        ledger.transition(p, run_id, "publishing", "committed",
                          {"published_verified_at": _now()}, _now())
        run_full = ledger.load_intent(p, run_id)
        ledger.commit_delivery(p, run_full, entries, _now())
        return {"committed": True, "run_id": run_id}

    p.mutate("export.managed.commit", q["mutation_token"] + ".commit",
             {"run_id": run_id}, _commit)
    _cleanup(layout)
    return {"run_id": run_id, "count": len(entries), "verified": True,
            "name": manifest_doc["entries"][0]["name"] if len(manifest_doc["entries"]) == 1 else None,
            "status": "ok"}


# ---------------------------------------------------------------------------
# Materialization
# ---------------------------------------------------------------------------

def _materialize(p: Project, tools: dict, items: list[dict], layout: dict,
                 mode: str = "full") -> list[dict]:
    from .rendering import verify_artifact
    entries: list[dict] = []
    seen_audio: set[str] = set()
    seen_sidecar: set[str] = set()
    for item in items:
        if item["action"] in ("unchanged", "conflict"):
            continue
        if mode == "delta" and item["action"] == "unchanged":
            continue
        name = item["name"]
        mf.check_pair_names(name)
        key = name.casefold()
        if key in seen_audio:
            raise ExportError("NAME_COLLISION")
        seen_audio.add(key)
        side_key = mf.audio_sidecar_name(name).casefold()
        if side_key in seen_audio or side_key in seen_sidecar:
            raise ExportError("NAME_COLLISION")
        seen_sidecar.add(side_key)
        try:
            verified = verify_artifact(p, tools, item["artifact_id"])
        except (ValueError, StoreError) as exc:
            raise ExportError("VERIFY_FAILED", str(exc)[:200]) from exc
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
        if src_audio.name != name:
            raise ExportError("NAME_BINDING")
        if src_sidecar.name != mf.audio_sidecar_name(name):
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


def _verify_stage(manifest_doc: dict, staged: Path) -> None:
    expected = mf.expected_members(manifest_doc)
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
                if before.get("state") == "missing":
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


def _publish(manifest_doc: dict, entries: list[dict], items: list[dict],
             target: Path, layout: dict) -> None:
    expected = mf.expected_members(manifest_doc)
    by_id = {item["candidate_id"]: item for item in items}
    # Early conflict: before any visible change verify that existing live
    # bytes are exactly the known old baseline bytes (no foreign overrides).
    for entry in entries:
        if entry["action"] == "unchanged":
            continue
        before = by_id[entry["candidate_id"]]["before"]
        if before is None:
            for src_name in (entry["name"], mf.audio_sidecar_name(entry["name"])):
                if (target / src_name).exists():
                    raise ExportError("FOREIGN_BYTES", name=src_name)
            continue
        for src_name, want in (
            (before["audio_path"], before["audio_sha256"]),
            (mf.audio_sidecar_name(before["audio_path"]), before["sidecar_sha256"]),
        ):
            live = target / src_name
            if live.exists():
                _ensure_regular(live)
                if _sha256_file(live) != want:
                    raise ExportError("FOREIGN_BYTES", name=src_name)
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
        if entry["action"] == "unchanged":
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
                raise ExportError("PUBLISH_FAILED", str(exc)[:200]) from exc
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
        raise ExportError("PUBLISH_MANIFEST_FAILED", str(exc)[:200]) from exc


def _move_no_replace(src: Path, dst: Path) -> None:
    if dst.exists():
        raise ExportError("TARGET_EXISTS")
    _ensure_regular(src)
    if os.name == "nt":
        os.rename(src, dst)
    else:
        os.link(src, dst, follow_symlinks=False)
        src.unlink()


def _publish_no_replace(src: Path, dst: Path) -> None:
    if dst.exists():
        raise ExportError("TARGET_EXISTS")
    _ensure_regular(src)
    if os.name == "nt":
        os.rename(src, dst)
    else:
        os.link(src, dst, follow_symlinks=False)
        src.unlink()


# ---------------------------------------------------------------------------
# Target verification
# ---------------------------------------------------------------------------

def _verify_target(manifest_doc: dict, target: Path, *, lenient: bool) -> dict:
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
        for name in (audio, mf.audio_sidecar_name(audio)):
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
    args = _validate_args(p, q, need_work_root=True)
    work_root = args["work_root"]
    assert work_root is not None
    token = _target_token(args["target"], work_root)
    if not ledger.schema_ready(p):
        raise ExportError("NO_LEDGER")
    target_id = _target_row(p, token)
    if target_id is None:
        raise ExportError("NO_TARGET")
    intent = _existing_unfinished_intent(p, target_id)
    if intent is None:
        raise ExportError("NO_PENDING")
    run_id = intent["run_id"]
    if intent.get("work_root_absolute") and \
            os.path.normcase(os.path.realpath(intent["work_root_absolute"])) != \
            os.path.normcase(str(work_root)):
        raise ExportError("WORK_ROOT_MISMATCH")
    layout = _work_layout(work_root, run_id)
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

    if action == "finish":
        return _recover_finish(p, tools, q, intent, layout, args["target"])
    return _recover_rollback(p, tools, q, intent, layout, args["target"])


def _recover_finish(p: Project, tools: dict, q: dict, intent: dict,
                    layout: dict, target: Path) -> dict:
    run_id = intent["run_id"]
    state = intent["state"]
    if not _staged_intact(layout):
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
        current = _folder_preview(p, tools, {
            "candidate_ids": candidate_ids,
            "target": str(target),
            "kind": "folder",
            "mode": "full",
        })
        if current.get("preview_hash") != authorization_hash:
            raise ExportError("AUTHORIZATION_STALE", hint="rollback")
    else:
        current = _folder_preview_from_intent(p, tools, intent)
        if current.get("preview_hash") != intent["preview_hash"]:
            raise ExportError("AUTHORIZATION_STALE", hint="rollback")
        for b in current.get("blocked", []):
            if b.get("candidate_id") is not None:
                raise ExportError("AUTHORIZATION_STALE", hint="rollback")
    if not _staged_intact(layout):
        raise ExportError("STAGE_CORRUPT")
    # Publish remaining members; skip bytes already equal to intended.
    entries = intent["entries_new"]
    items = intent.get("entries_before") or []
    by_id = {row["candidate_id"]: row for row in items}
    # Verify currently published actual bytes on partial publication. Old
    # bytes may still be live after a crash before their retirement.
    for entry in entries:
        before = by_id.get(entry["candidate_id"], {}).get("before")
        audio = entry["name"]
        sidecar = mf.audio_sidecar_name(audio)
        for src_name, old_hash in (
            (audio, before["audio_sha256"]
             if before and audio == before["audio_path"] else None),
            (sidecar, before["sidecar_sha256"]
             if before and sidecar == mf.audio_sidecar_name(before["audio_path"]) else None),
        ):
            if src_name not in expected_map:
                raise ExportError("STAGE_CORRUPT", name=src_name)
            live = target / src_name
            if not live.exists():
                continue
            _ensure_regular(live)
            digest = _sha256_file(live)
            allowed = {expected_map[src_name]["sha256"]}
            if old_hash:
                allowed.add(old_hash)
            if digest not in allowed:
                raise ExportError("FOREIGN_BYTES", name=src_name)
    if state == "prepared":
        p.mutate("export.managed.finish.publishing",
                 q["mutation_token"] + ".publishing",
                 {"run_id": run_id},
                 lambda: (ledger.transition(p, run_id, "prepared", "publishing", {}, _now()),
                          {"state": "publishing"})[1])
    elif state not in ("publishing",):
        raise ExportError("BAD_STATE", state)

    _publish_resume(staged_manifest, entries, by_id, target, layout)

    report = _verify_target(staged_manifest, target, lenient=False)
    if report["status"] != "ok":
        raise ExportError("POST_PUBLISH_CONFLICT", report=report)

    def _commit() -> dict:
        payload = ledger.load_intent(p, run_id)
        if payload.get("state") != "publishing":
            raise ledger.LedgerError("STALE_RUN")
        ledger.transition(p, run_id, "publishing", "committed",
                          {"published_verified_at": _now(), "historical": True}, _now())
        run_full = ledger.load_intent(p, run_id)
        ledger.commit_delivery(p, run_full, entries, _now())
        return {"committed": True, "run_id": run_id}

    p.mutate("export.managed.finish.commit", q["mutation_token"] + ".commit",
             {"run_id": run_id}, _commit)
    _cleanup(layout)
    return {"run_id": run_id, "kind": MANAGED_KIND,
            "target": str(intent["target_root_absolute"]), "action": "finish",
            "recovered": True, "entries": len(entries), "status": "ok"}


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

    staged_manifest = mf.parse(layout["staged_manifest"].read_bytes())
    expected = mf.expected_members(staged_manifest)
    entries = intent["entries_new"]
    by_id = {row["candidate_id"]: row for row in (intent.get("entries_before") or [])}
    manifest_path = target / mf.MANIFEST_NAME
    manifest_backed = "old_manifest_sha256" in intent
    old_manifest_sha = intent.get("old_manifest_sha256")
    live_manifest_sha = None
    if manifest_path.exists():
        _ensure_regular(manifest_path)
        live_manifest_sha = _sha256_file(manifest_path)
        if live_manifest_sha != intent.get("manifest_sha256") and manifest_backed:
            if not isinstance(old_manifest_sha, str) or live_manifest_sha != old_manifest_sha:
                raise ExportError("FOREIGN_BYTES", name=mf.MANIFEST_NAME)
    need_manifest_restore = (
        manifest_backed
        and isinstance(old_manifest_sha, str)
        and live_manifest_sha != old_manifest_sha
    )
    if need_manifest_restore:
        backup_manifest = layout.get("backup_manifest")
        if backup_manifest is None or not backup_manifest.is_file():
            raise ExportError("BACKUP_MISSING", name=mf.MANIFEST_NAME)
        if _sha256_file(backup_manifest) != old_manifest_sha:
            raise ExportError("BACKUP_DRIFT", name=mf.MANIFEST_NAME)

    # Verify all current foreign/own live bytes before any change: an unknown
    # byte (not intended and not known old) blocks rollback entirely.
    for entry in entries:
        name = entry["name"]
        sidecar = mf.audio_sidecar_name(name)
        before = by_id.get(entry["candidate_id"], {}).get("before")
        for src_name in (name, sidecar):
            live = target / src_name
            if not live.exists():
                continue
            _ensure_regular(live)
            digest = _sha256_file(live)
            wanted = expected.get(src_name, {}).get("sha256")
            old_audio = before["audio_sha256"] if before else None
            old_side = before["sidecar_sha256"] if before else None
            allowed = {v for v in (wanted, old_audio, old_side) if v}
            if digest not in allowed:
                raise ExportError("FOREIGN_BYTES", name=src_name)
    # Restore old pairs no-replace where we moved them; new bytes moved to
    # private retired.
    for entry in entries:
        name = entry["name"]
        sidecar = mf.audio_sidecar_name(name)
        for src_name in (name, sidecar):
            meta = expected.get(src_name)
            live = target / src_name
            if live.exists() and meta is not None:
                _ensure_regular(live)
                if _sha256_file(live) != meta["sha256"]:
                    continue
                private = layout["backup_new"] / (src_name + "-" + uuid.uuid4().hex[:8])
                _move_no_replace(live, private)
    for entry in entries:
        base = by_id.get(entry["candidate_id"])
        if base is None or base["before"] is None:
            continue
        before = base["before"]
        for src_name, dir_key in (
            (before["audio_path"], "backup_audio"),
            (mf.audio_sidecar_name(before["audio_path"]), "backup_sidecar"),
        ):
            want = before["audio_sha256"] if src_name == before["audio_path"] else before["sidecar_sha256"]
            live = target / src_name
            if live.exists():
                _ensure_regular(live)
                if _sha256_file(live) == want:
                    # Alter Stand wurde nie verschoben oder ist bereits
                    # wiederhergestellt; no-replace-Restore ist nicht noetig.
                    continue
                raise ExportError("TARGET_EXISTS", name=src_name)
            if before.get("state") == "missing":
                # Der alte Baseline-Zustand dieses Paares war "fehlt"; es
                # gibt daher nichts wiederherzustellen und auch keine Sicherung.
                continue
            backup = layout[dir_key] / src_name
            if not backup.exists():
                raise ExportError("BACKUP_MISSING", name=src_name)
            tmp = layout["base"] / ("restore-" + src_name + "-" + uuid.uuid4().hex[:8])
            digest = _copy(backup, tmp)
            if digest != want:
                with contextlib.suppress(OSError):
                    tmp.unlink()
                raise ExportError("BACKUP_DRIFT", name=src_name)
            _publish_no_replace(tmp, live)
    # Withdraw our visible manifest if it is still the one of this run, then
    # restore the manifest that was visible before this run (if any).
    if manifest_path.exists():
        _ensure_regular(manifest_path)
        current_sha = _sha256_file(manifest_path)
        if current_sha == intent.get("manifest_sha256"):
            retired_manifest = layout["retired"] / ("manifest-" + uuid.uuid4().hex[:16] + ".json")
            _move_no_replace(manifest_path, retired_manifest)
        elif manifest_backed:
            if not isinstance(old_manifest_sha, str) or current_sha != old_manifest_sha:
                raise ExportError("FOREIGN_BYTES", name=mf.MANIFEST_NAME)
    if (not manifest_path.exists() and manifest_backed
            and isinstance(old_manifest_sha, str)):
        backup_manifest = layout.get("backup_manifest")
        if backup_manifest is None or not backup_manifest.is_file():
            raise ExportError("BACKUP_MISSING", name=mf.MANIFEST_NAME)
        if _sha256_file(backup_manifest) != old_manifest_sha:
            raise ExportError("BACKUP_DRIFT", name=mf.MANIFEST_NAME)
        tmp_manifest = layout["base"] / ("restore-manifest-" + uuid.uuid4().hex[:8] + ".json")
        digest = _copy(backup_manifest, tmp_manifest)
        if digest != old_manifest_sha:
            with contextlib.suppress(OSError):
                tmp_manifest.unlink()
            raise ExportError("BACKUP_DRIFT", name=mf.MANIFEST_NAME)
        _publish_no_replace(tmp_manifest, manifest_path)

    def _mark() -> dict:
        ledger.transition(p, run_id, "rolling_back", "rolled_back",
                          {"rolled_back_at": _now()}, _now())
        return {"rolled_back": True}

    p.mutate("export.managed.rollback.done", q["mutation_token"] + ".done",
             {"run_id": run_id}, _mark)
    return {"run_id": run_id, "kind": MANAGED_KIND,
            "target": str(intent["target_root_absolute"]), "action": "rollback",
            "recovered": True, "entries": 0, "status": "ok"}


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


def _staged_intact(layout: dict) -> bool:
    try:
        raw = layout["staged_manifest"].read_bytes()
        doc = mf.parse(raw)
        mf.validate(doc)
    except (OSError, mf.ManifestError):
        return False
    expected = mf.expected_members(doc)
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
        entry["candidate_id"] for entry in (intent.get("entries_new") or [])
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
        if entry["action"] == "unchanged":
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
            tmp = layout["base"] / ("resume-" + src_name + "-" + uuid.uuid4().hex[:8])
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
    """Read-only pending status for a managed target/work-root pair."""
    args = _validate_args(p, q, need_work_root=True)
    work_root = args["work_root"]
    assert work_root is not None
    token = _target_token(args["target"], work_root)
    target_id = _target_row(p, token)
    pending = _existing_unfinished_intent(p, target_id) if target_id is not None else None
    return {
        "kind": MANAGED_KIND,
        "pending": pending is not None,
        "run_id": pending.get("run_id") if pending else None,
        "state": pending.get("state") if pending else None,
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
