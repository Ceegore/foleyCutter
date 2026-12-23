"""Rendering-Schicht: DB-Adapter um lib.render_media und pure Helfer.

Verantwortlichkeiten:
  * Native Track + Sidecar aus DB aufloesen und mit ``lib.media.inspect_pcm``
    pruefen (Parent-Pfad stammt aus ``artifact``-Tabelle, nicht vom Aufrufer).
  * Rezept gegen ``lib.render_recipe`` validieren.
  * Eindeutige reservierte Ausgabe-Basenames via ``contracts.preview_name``
    und ``name_reservation``/``export_ledger`` kollisionsfrei halten.
  * Reine Worker ``render_*`` fuer gefakte Audio-Objekte in Tests.
  * ``verify_artifact`` prueft DB-Hashes, Parent-Track und Replay.

Es gibt keine GUI-/IPC-Pfade und keine Persistenz in diesem Modul ausser
dem, was explizit ueber ``p.mutate`` laeuft (Rendering bleibt transaktionsfrei).
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from pathlib import Path
from typing import Any, Mapping, Optional

import numpy as np

from .lib import dsp, render_media, render_recipe
from .lib import media as lib_media
from .lib.contracts import (
    canonical_hash,
    normalize_token,
    preview_name,
    sha256_file,
    stable_sha256,
    strict_json,
)

# ---------------------------------------------------------------------------
# Konstanten
# ---------------------------------------------------------------------------

DEFAULT_RECIPE_OVERRIDES: dict[str, Any] = {}

# Maximale Laenge eines *Schnitts* (nicht des Quelltracks). Der Quelltrack darf
# so lang sein, wie der Import zulaesst; gelesen wird nur der Schnitt.
MAX_CLIP_SECONDS = render_recipe.MAX_CLIP_SECONDS

_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _is_uuid(value: Any) -> bool:
    return isinstance(value, str) and bool(_UUID4.match(value))


# ---------------------------------------------------------------------------
# Reine Helfer (Worker)
# ---------------------------------------------------------------------------

def recipe_from_params(params: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """Erzeugt ein validiertes Rezept aus optionalen Overrides.

    ``None`` -> ``render_recipe.DEFAULT``-Werte ohne Aenderung (wav24, native).
    Unbekannte Schluessel oder ungueltige Werte -> ``ValueError`` mit Code.
    """
    if params is None:
        return render_recipe.recipe()
    if not isinstance(params, Mapping):
        raise ValueError("RECIPE_INVALID")
    overrides: dict[str, Any] = {}
    for key, value in params.items():
        if key not in render_recipe.DEFAULT:
            raise ValueError("RECIPE_UNKNOWN_KEY")
        overrides[key] = value
    return render_recipe.recipe(**overrides)


def _apply_render_to_array(
    x: np.ndarray,
    rate: int,
    start: int,
    end: int,
    recipe: dict[str, Any],
) -> tuple[np.ndarray, dict[str, Any]]:
    """Ruft ``render_recipe.apply``; isoliert fuer Tests mit synthetischen Daten."""
    return render_recipe.apply(x, rate, start, end, recipe)


# Hinweise, die auf JEDEM Render stehen und deshalb nichts ueber diesen einen
# Clip aussagen. Sie bleiben im Receipt (ehrliche Provenance), werden aber
# nicht zu einer Annahmewarnung, die der Nutzer pro Clip abhaken muss: eine
# Warnung auf allen Clips trainiert nur das blinde Wegklicken und entwertet
# die echten (Pegel, DC, Ausloeschung, Fade im Klang).
INFORMATIONAL_WARNINGS = frozenset({"SEMANTIC_QUALITY_NOT_CHECKED"})


def render_qc(trace: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Alle Befunde eines Renders als ``(code, severity)`` fuer ``qc_result``.

    Jeder Render bekommt mindestens einen QC-Eintrag: die Annahme verlangt,
    dass fuer die Fassung eine Pruefung vorliegt (``QC_MISSING`` sonst).
    Clip-spezifische Befunde sind ``review`` und muessen bestaetigt werden;
    ``INFORMATIONAL_WARNINGS`` sind ``not_checked``: sichtbar und Teil der
    Provenance, aber nichts zum Abhaken.
    """
    raw = trace.get("warnings", []) if isinstance(trace, Mapping) else []
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str) or not item or item in seen:
            continue
        seen.add(item)
        out.append((item, "not_checked" if item in INFORMATIONAL_WARNINGS else "review"))
    if not out:
        out.append(("RENDER_VERIFIED", "info"))
    return out


def render_warnings(trace: Mapping[str, Any]) -> list[str]:
    """Stabile, clip-spezifische Warnungscodes aus dem Render-Trace.

    Liefert nur Codes, die eine Annahme tatsaechlich an eine Bestaetigung
    binden sollen; ``INFORMATIONAL_WARNINGS`` sind ausgenommen.
    """
    raw = trace.get("warnings", []) if isinstance(trace, Mapping) else []
    out: list[str] = []
    for item in raw:
        if isinstance(item, str) and item and item not in out \
                and item not in INFORMATIONAL_WARNINGS:
            out.append(item)
    return out


def canonical_reserved_stem(prefix: Optional[str], base: str) -> str:
    """Normalisierter Namensstamm vor Variantensuffix (ohne Endung/Format).

    Nutzt ``contracts.normalize_token`` fuer konsistente Unicode-/Umlaut-Behandlung.
    """
    if not isinstance(base, str) or not base:
        raise ValueError("BAD_NAME")
    if prefix is None or prefix == "":
        normalized_prefix = ""
    elif isinstance(prefix, str):
        normalized_prefix = normalize_token(prefix, strip_extension=False)
    else:
        raise ValueError("BAD_NAME")
    normalized_base = normalize_token(base)
    if not normalized_prefix or normalized_base == normalized_prefix or normalized_base.startswith(normalized_prefix + "_"):
        return normalized_base
    return normalized_prefix + "_" + normalized_base


def _reservation_key(stem: str, container: str) -> str:
    """Case-insensitiver Namensschluessel ohne Format-Endung."""
    ext = "." + container
    value = stem.lower()
    if value.endswith(ext):
        value = value[: -len(ext)]
    return value


def _check_track_for_render(x: np.ndarray, rate: int, start: int, end: int) -> None:
    if rate <= 0:
        raise ValueError("INVALID_TRACK")
    if type(start) is not int or type(end) is not int or start < 0 or end <= start or end > len(x):
        raise ValueError("INVALID_BOUNDS")
    if end - start > rate * MAX_CLIP_SECONDS:
        raise ValueError("CLIP_TOO_LONG")


# ---------------------------------------------------------------------------
# DB-Aufloesung: Track-Parent
# ---------------------------------------------------------------------------

def _row_to_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    return {k: row[k] for k in row.keys()}


def _load_track_parent(p: Any, track_id: str) -> dict[str, Any]:
    """Aufloesung Track -> decoded_track-Artefakt (PCM) + Sidecar.

    Der Parent ist ein Artefakt vom Typ ``pcm_master``/``derived``, dessen
    Verknuepfung zu einer ``decoded_track``-Provenance fuehrt. In P1 wird pro
    Track genau ein finales Decode-Artefakt gespeichert (artifact.track_id via
    track.artifact_id).
    """
    if not _is_uuid(track_id):
        raise ValueError("INVALID_TRACK_ID")
    row = p.db.execute(
        "SELECT id, source_id, parent_track_id, artifact_id, sample_rate, "
        "channel_count, channel_layout, frame_count, stream_index "
        "FROM track WHERE id=?",
        (track_id,),
    ).fetchone()
    if row is None:
        raise ValueError("TRACK_NOT_FOUND")
    artifact_id = row["artifact_id"]
    if not _is_uuid(artifact_id):
        raise ValueError("TRACK_ARTIFACT_MISSING")
    art = p.db.execute(
        "SELECT id, owner_type, owner_id, artifact_role, relative_audio_path, "
        "relative_sidecar_path, audio_hash, sidecar_hash, size_bytes, "
        "tech_json, state FROM artifact WHERE id=?",
        (artifact_id,),
    ).fetchone()
    if art is None:
        raise ValueError("ARTIFACT_NOT_FOUND")
    if art["state"] not in ("published", "retired"):
        raise ValueError("ARTIFACT_NOT_PUBLISHED")
    audio_path = _safe_relative(p, art["relative_audio_path"])
    sidecar_path = _safe_relative(p, art["relative_sidecar_path"])
    if not audio_path.is_file() or not sidecar_path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    # Der Track ist ein einmal geschriebenes Projektartefakt; sein Hash wird
    # pro unveraenderter Datei einmal berechnet statt bei jedem Schnitt.
    if stable_sha256(audio_path) != art["audio_hash"]:
        raise ValueError("HASH_MISMATCH")
    if sha256_file(sidecar_path) != art["sidecar_hash"]:
        raise ValueError("SIDECAR_INVALID")
    return {
        "track_id": row["id"],
        "source_id": row["source_id"],
        "artifact_id": artifact_id,
        "artifact_role": art["artifact_role"],
        "audio_path": audio_path,
        "sidecar_path": sidecar_path,
        "audio_hash": art["audio_hash"],
        "sidecar_hash": art["sidecar_hash"],
        "sample_rate": int(row["sample_rate"]),
        "channel_count": int(row["channel_count"]),
        "frame_count": int(row["frame_count"]),
        "stream_index": int(row["stream_index"]),
    }


def _safe_relative(p: Any, rel: str) -> Path:
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")):
        raise ValueError("ARTIFACT_PATH_INVALID")
    if ".." in rel.split("/") or ".." in rel.split("\\"):
        raise ValueError("ARTIFACT_PATH_INVALID")
    root = Path(p.root).resolve()
    full = (root / rel).resolve()
    if not str(full).startswith(str(root) + os.sep) and root != full.parent:
        try:
            full.relative_to(root)
        except ValueError as exc:
            raise ValueError("ARTIFACT_PATH_INVALID") from exc
    return full


def _relative_to_project(p: Any, path: Path) -> str:
    root = Path(p.root).resolve()
    full = Path(path).resolve()
    try:
        rel = full.relative_to(root)
    except ValueError as exc:
        raise ValueError("ARTIFACT_PATH_INVALID") from exc
    return rel.as_posix()


# ---------------------------------------------------------------------------
# Namensreservierung
# ---------------------------------------------------------------------------

def _namespace_name_available(conn: Any, key: str, candidate_id: Optional[str],
                              exclude_candidate: Optional[str] = None) -> bool:
    row = conn.execute(
        "SELECT candidate_id FROM name_reservation WHERE canonical_name_key=?",
        (key,),
    ).fetchone()
    if row is None:
        return True
    existing = row["candidate_id"]
    if exclude_candidate is not None and existing == exclude_candidate:
        return True
    if candidate_id is not None and existing == candidate_id:
        return True
    return False


def _variant_no_taken(conn: Any, namespace: str, variant_no: int) -> bool:
    row = conn.execute(
        "SELECT 1 FROM candidate WHERE name_namespace=? AND variant_no=?",
        (namespace, variant_no),
    ).fetchone()
    return row is not None


def choose_reserved_name(conn: Any, *, namespace: str, prefix: Optional[str],
                         base: str, container: str, candidate_id: Optional[str],
                         start_variant: int = 1) -> tuple[int, str, str]:
    """Waehlt naechste freie Variantennummer und kanonischen Dateinamen.

    Regeln: keine Wiederverwendung von Namen im selben Namespace/Casefold;
    keine Wiederverwendung bestehender Exportledger-Pfade (case-insensitiv).
    Liefert ``(variant_no, filename, canonical_stem)``.
    """
    if not isinstance(namespace, str) or not namespace:
        raise ValueError("BAD_NAMESPACE")
    if container not in ("wav", "flac"):
        raise ValueError("BAD_FORMAT")
    stem = canonical_reserved_stem(prefix, base)
    if not stem:
        raise ValueError("BAD_NAME")
    if not 1 <= start_variant <= 2**31 - 1:
        raise ValueError("BAD_VARIANT")
    variant = int(start_variant)
    guard = 0
    while guard < 1_000_000:
        guard += 1
        if _variant_no_taken(conn, namespace, variant) and (
            candidate_id is None or not _candidate_owns_variant(conn, candidate_id, namespace, variant)
        ):
            variant += 1
            continue
        filename = preview_name("", stem, variant, extension=container)
        key = _reservation_key(stem, container) + f"_v{variant:03d}"
        if not _namespace_name_available(conn, key, candidate_id):
            variant += 1
            continue
        if _exportledger_taken(conn, filename):
            variant += 1
            continue
        return variant, filename, stem
    raise ValueError("NAME_CONFLICT")


def _candidate_owns_variant(conn: Any, candidate_id: str, namespace: str, variant: int) -> bool:
    row = conn.execute(
        "SELECT name_namespace, variant_no FROM candidate WHERE id=?",
        (candidate_id,),
    ).fetchone()
    return row is not None and row["name_namespace"] == namespace and int(row["variant_no"]) == variant


def _exportledger_taken(conn: Any, filename: str) -> bool:
    """Wurde unter diesem Namen schon einmal ein Clip ausgeliefert?

    Ein neuer Schnitt darf keinen Namen bekommen, unter dem bereits ein
    anderer Clip in einem Exportziel liegt. Die tatsaechlichen Auslieferungen
    stehen in ``delivery_baseline`` (``export_ledger`` wird von keinem Code
    geschrieben und wurde hier bisher als einzige Quelle geprueft, die
    Pruefung griff also nie).
    """
    row = conn.execute(
        "SELECT 1 FROM export_ledger WHERE lower(relative_path)=lower(?) LIMIT 1",
        (filename,),
    ).fetchone()
    if row is not None:
        return True
    has_baseline = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='delivery_baseline'"
    ).fetchone()
    if has_baseline is None:
        return False
    row = conn.execute(
        "SELECT 1 FROM delivery_baseline WHERE lower(logical_path)=lower(?) "
        "OR lower(logical_path) LIKE lower(?) ESCAPE '\\' LIMIT 1",
        (filename, "%/" + filename.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")),
    ).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# Datei-Publikation (beschraenkt auf Projektbaum)
# ---------------------------------------------------------------------------

def _staging_root(p: Any, tag: str) -> Path:
    base = Path(p.root) / "scratch" / "render" / tag
    base.mkdir(parents=True, exist_ok=True)
    return base


def _artifact_dir(p: Any, artifact_id: str) -> Path:
    if not _is_uuid(artifact_id):
        raise ValueError("BAD_ARTIFACT_ID")
    d = Path(p.root) / "artifacts" / artifact_id
    return d


def _resolve_parent_for_render(p: Any, tools: Mapping[str, str], track: Mapping[str, Any]
                              ) -> tuple[np.ndarray, dict[str, Any], str]:
    ff = tools.get("ffmpeg")
    fp = tools.get("ffprobe")
    if not ff or not fp:
        raise ValueError("TOOL_MISSING")
    try:
        info, x, source_status = render_media.parent(
            track["audio_path"], track["sidecar_path"], ff, fp
        )
    except ValueError:
        raise
    if info["artifact_id"] != track["artifact_id"]:
        raise ValueError("PARENT_MISMATCH")
    if info["sample_rate"] != track["sample_rate"] or info["channels"] != track["channel_count"]:
        raise ValueError("PARENT_MISMATCH")
    if info["frames"] != track["frame_count"]:
        raise ValueError("PARENT_MISMATCH")
    return x, info, source_status


# ---------------------------------------------------------------------------
# Reiner Render-Worker (kein DB/IO) fuer Tests
# ---------------------------------------------------------------------------

def render_slice(
    audio: np.ndarray,
    rate: int,
    start: int,
    end: int,
    recipe: Mapping[str, Any],
) -> tuple[np.ndarray, dict[str, Any]]:
    """Reine Funktion: Slice + DSP; kein Dateizugriff."""
    if not isinstance(audio, np.ndarray):
        raise ValueError("INVALID_SIGNAL")
    _check_track_for_render(audio, rate, start, end)
    validated = recipe_from_params(recipe)
    return _apply_render_to_array(audio, rate, start, end, validated)


# ---------------------------------------------------------------------------
# Materialisierung (Dateiebene) - wird von cuts.cut innerhalb der Transaktion
# vorbereitet; Commit/Receipt im Controller.
# ---------------------------------------------------------------------------

def materialize_render(
    p: Any,
    tools: Mapping[str, str],
    *,
    track: Mapping[str, Any],
    recipe: dict[str, Any],
    interval_start: int,
    interval_end: int,
    filename: str,
    artifact_id: str,
) -> dict[str, Any]:
    """Erzeugt Audio+Sidecar+Format-Receipt im privaten Artefaktordner.

    Aufruf geschieht ausserhalb einer DB-Transaktion. Bei Fehler bleiben
    Diagnose-Dateien im Scratch-Ordner, nichts im finalen Artefaktordner.
    """
    ff = tools.get("ffmpeg")
    fp = tools.get("ffprobe")
    if not ff or not fp:
        raise ValueError("TOOL_MISSING")
    if not _is_uuid(artifact_id):
        raise ValueError("BAD_ARTIFACT_ID")
    if not isinstance(filename, str) or not filename:
        raise ValueError("BAD_NAME")
    if Path(filename).name != filename:
        raise ValueError("BAD_NAME")
    if not filename.lower().endswith("." + recipe["container"]):
        raise ValueError("BAD_FORMAT")
    if not (0 <= interval_start < interval_end <= track["frame_count"]):
        raise ValueError("INVALID_BOUNDS")

    staging = _staging_root(p, artifact_id)
    # Frisches privates Arbeits-Unterverzeichnis; nie in bestehende Artefakte.
    # Wichtig: render_media.materialize legt das Zielverzeichnis selbst mit
    # ``exist_ok=False`` an. Wir duerfen es hier daher weder vorab anlegen noch
    # wiederverwenden.
    work = staging / "render"
    if work.exists() or work.is_symlink():
        raise ValueError("RENDER_STAGING_CONFLICT")

    try:
        receipt_meta = render_media.materialize(
            track["audio_path"],
            track["sidecar_path"],
            work,
            filename,
            interval_start,
            interval_end,
            recipe,
            ff,
            fp,
            verify=False,       # verified exactly once, just below
        )
    except FileExistsError as exc:
        raise ValueError("RENDER_STAGING_CONFLICT") from exc
    try:
        status = render_media.verify_render(
            track["audio_path"],
            track["sidecar_path"],
            work / filename,
            work / (filename + ".provenance.json"),
            ff,
            fp,
        )
    except ValueError:
        raise
    if not status or status.get("recipe_replay") != "pass":
        raise ValueError("RENDER_VERIFY_FAILED")
    if not status.get("audio") == "pass":
        raise ValueError("RENDER_VERIFY_FAILED")
    return {
        "staging_dir": work,
        "audio": work / filename,
        "sidecar": work / (filename + ".provenance.json"),
        "format_receipt": receipt_meta,
        "verification": status,
    }


# ---------------------------------------------------------------------------
# verify_artifact
# ---------------------------------------------------------------------------

def verify_artifact(p: Any, tools: Mapping[str, str], artifact_id: str) -> dict[str, Any]:
    """Prueft DB-Hashes, Parent-Track und das Replay eines Render-Artefakts."""
    if not _is_uuid(artifact_id):
        raise ValueError("BAD_ARTIFACT_ID")
    art = p.db.execute(
        "SELECT id, owner_type, owner_id, artifact_role, relative_audio_path, "
        "relative_sidecar_path, audio_hash, sidecar_hash, size_bytes, "
        "tech_json, state FROM artifact WHERE id=?",
        (artifact_id,),
    ).fetchone()
    if art is None:
        raise ValueError("ARTIFACT_NOT_FOUND")
    if art["state"] not in ("published", "retired"):
        raise ValueError("ARTIFACT_NOT_PUBLISHED")
    audio_path = _safe_relative(p, art["relative_audio_path"])
    sidecar_path = _safe_relative(p, art["relative_sidecar_path"])
    if not audio_path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    if not sidecar_path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    audio_sha = sha256_file(audio_path)
    if audio_sha != art["audio_hash"]:
        raise ValueError("HASH_MISMATCH")
    sidecar_sha = sha256_file(sidecar_path)
    if sidecar_sha != art["sidecar_hash"]:
        raise ValueError("SIDECAR_INVALID")
    if art["size_bytes"] != audio_path.stat().st_size:
        raise ValueError("HASH_MISMATCH")

    # Track-Parent aus tech_json oder owner aufloesen.
    tech = strict_json(art["tech_json"].encode("utf-8"))
    track_id = tech.get("track_id") if isinstance(tech, dict) else None
    if not isinstance(track_id, str) or not _is_uuid(track_id):
        raise ValueError("TRACK_ARTIFACT_MISSING")
    track = _load_track_parent(p, track_id)

    ff = tools.get("ffmpeg")
    fp = tools.get("ffprobe")
    if not ff or not fp:
        raise ValueError("TOOL_MISSING")
    try:
        # Ein Artefakt aus einem aelteren Engine-Build bleibt pruefbar (Parent,
        # Receipt, Format, PCM-Hash); nur der bitgenaue Replay entfaellt dort.
        status = render_media.verify_render(
            track["audio_path"],
            track["sidecar_path"],
            audio_path,
            sidecar_path,
            ff,
            fp,
            allow_other_build=True,
        )
    except ValueError as exc:
        # Replay-Fehler sind immer ``ValueError``; Kategorie beibehalten.
        if str(exc) in ("PARENT_OR_BUILD_MISMATCH", "TRACE_MISMATCH", "OUTPUT_MISMATCH",
                        "FINGERPRINT_MISMATCH", "PCM_ROUNDTRIP_MISMATCH",
                        "RECEIPT_PATH_OR_SIZE", "ENCODE_FORMAT_MISMATCH",
                        "ENCODE_STREAM_COUNT", "FORMAT_FILENAME",
                        "PCM_OVER_RANGE", "OVER_RANGE"):
            raise
        raise ValueError("RENDER_VERIFY_FAILED") from exc
    if status.get("recipe_replay") not in ("pass", "other_build"):
        raise ValueError("RENDER_VERIFY_FAILED")
    if status.get("output") == "pass" or status.get("audio") != "pass":
        raise ValueError("RENDER_VERIFY_FAILED")
    return {
        "audio": audio_path,
        "sidecar": sidecar_path,
        "sha256": audio_sha,
        "sidecar_sha256": sidecar_sha,
        "verification": status,
        "artifact_id": artifact_id,
    }


# ---------------------------------------------------------------------------
# Persistenz-Helfer (nur aus cuts, innerhalb p.transaction)
# ---------------------------------------------------------------------------

def persist_render_artifact(
    conn: Any,
    p: Any,
    *,
    artifact_id: str,
    owner_type: str,
    owner_id: str,
    track_id: str,
    staging: Mapping[str, Any],
    tech: Mapping[str, Any],
    source: Mapping[str, Any],
    publish: bool = True,
) -> dict[str, Any]:
    """Verschiebt Render-Ergebnis in den finalen Artefaktordner und schreibt Row.

    Dateioperationen: Zaehlen hier als unkritisch, weil der Controller nur
    Dateien aus ``staging`` in einen noch nicht existierenden Zielordner
    verschiebt. Bei Fehler wird nichts committet und der Zielordner
    zurueckgerollt.
    """
    target_dir = _artifact_dir(p, artifact_id)
    if target_dir.exists():
        raise ValueError("ARTIFACT_EXISTS")
    audio_src: Path = staging["audio"]
    sidecar_src: Path = staging["sidecar"]
    filename = audio_src.name
    sidecar_name = sidecar_src.name
    try:
        target_dir.mkdir(parents=True, exist_ok=False)
        audio_dst = target_dir / filename
        sidecar_dst = target_dir / sidecar_name
        os.replace(audio_src, audio_dst)
        try:
            os.replace(sidecar_src, sidecar_dst)
        except OSError:
            try:
                os.replace(audio_dst, audio_src)
            finally:
                raise
    except OSError as exc:
        raise ValueError("PUBLISH_FAILED") from exc

    audio_hash = sha256_file(audio_dst)
    sidecar_hash = sha256_file(sidecar_dst)
    size_bytes = audio_dst.stat().st_size
    rel_audio = _relative_to_project(p, audio_dst)
    rel_sidecar = _relative_to_project(p, sidecar_dst)

    tech_full = dict(tech)
    if source.get("assignment_id"):
        tech_full.setdefault("assignment_id", source["assignment_id"])
    if source.get("source_sha256"):
        tech_full.setdefault("source_sha256", source["source_sha256"])
    if source.get("source_original_basename"):
        tech_full.setdefault("source_original_basename", source["source_original_basename"])

    try:
        conn.execute(
            "INSERT INTO artifact(id, owner_type, owner_id, artifact_role, "
            "format_fingerprint, relative_audio_path, relative_sidecar_path, "
            "audio_hash, sidecar_hash, size_bytes, tech_json, state, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))",
            (
                artifact_id,
                owner_type,
                owner_id,
                "pcm_master",
                _format_fingerprint(tech),
                rel_audio,
                rel_sidecar,
                audio_hash,
                sidecar_hash,
                size_bytes,
                _json_dump(tech_full),
                "published" if publish else "pending",
            ),
        )
    except Exception:
        # Datei-Rollback bei SQL-Fehler, damit kein verwaister published-Ordner
        # entsteht.
        try:
            if audio_dst.exists():
                os.replace(audio_dst, audio_src)
            if sidecar_dst.exists():
                os.replace(sidecar_dst, sidecar_src)
            target_dir.rmdir()
        except OSError:
            pass
        raise

    return {
        "artifact_id": artifact_id,
        "audio": audio_dst,
        "sidecar": sidecar_dst,
        "audio_hash": audio_hash,
        "sidecar_hash": sidecar_hash,
        "size_bytes": size_bytes,
        "track_id": track_id,
        "filename": filename,
    }


def _json_dump(value: Any) -> str:
    import json
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("ARTIFACT_TECH_INVALID") from exc


def _format_fingerprint(tech: Mapping[str, Any]) -> str:
    """Format-Fingerprint aus tatsaechlichem Output/Recipe (Domain ``format_v1``)."""
    trace = tech.get("trace") if isinstance(tech, Mapping) else None
    output = tech.get("output") if isinstance(tech, Mapping) else None
    recipe = tech.get("recipe") if isinstance(tech, Mapping) else None
    if not isinstance(trace, Mapping) or not isinstance(output, Mapping) or not isinstance(recipe, Mapping):
        raise ValueError("ARTIFACT_TECH_INVALID")
    payload = {
        "domain": "format_v1",
        "recipe": dict(recipe),
        "recipe_hash": trace.get("recipe_hash"),
        "container": output.get("container"),
        "codec": output.get("codec"),
        "bits": output.get("bits"),
        "sample_rate": output.get("sample_rate"),
        "channels": output.get("channels"),
    }
    return canonical_hash(payload)


__all__ = [
    "recipe_from_params",
    "render_slice",
    "render_warnings",
    "canonical_reserved_stem",
    "choose_reserved_name",
    "materialize_render",
    "verify_artifact",
    "persist_render_artifact",
    "DEFAULT_RECIPE_OVERRIDES",
]
