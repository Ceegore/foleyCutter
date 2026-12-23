"""Library-Service (P5/P6a): Katalog, Detail, Medien, Editor-Draft.

Stellt ausschliesslich lesende Katalog-, Detail- und Medien-Sichten
sowie die persistente Editor-Draft-Sitzung bereit. Alle Pfade liegen
relativ zum Projekt; Medien-URLs und absolute Pfade verlassen die
Engine nicht.

Methoden: ``candidates.list``, ``candidates.detail``, ``media.info``,
``media.peaks``, ``editor.save_draft``, ``editor.reset``, ``editor.get_draft``.

``editor.save_draft`` und ``editor.reset`` sind Mutationen und benoetigen
``mutation_token``. Sie pruefen ``expected_state_version`` (0 fuer neue
Draft-Sitzung) sowie Track-/Candidate-Zugehoerigkeit und Frame-Bounds.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Mapping, Optional

from .cuts import _candidate_name, _strip_reserved_variant
from .lib.contracts import preview_name, stable_sha256
from .lib.media import _wav_layout
from .lib.pcm_track import PcmTrack
from .lib.waveform import peaks as _peaks
from .store import CLOCK, Project, StoreError

METHODS = (
    "candidates.list",
    "candidates.detail",
    "media.info",
    "media.peaks",
    "editor.save_draft",
    "editor.reset",
    "editor.get_draft",
)

_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_LIST_LIMIT = 200
_SEARCH_LIMIT = 200


# ---------------------------------------------------------------------------
# Kleine Helfer
# ---------------------------------------------------------------------------

def _uuid(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _UUID4.match(value):
        raise ValueError(code)
    return value


def _int(value: Any, code: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(code)
    return value


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fold(value: Any) -> str:
    """Suchschluessel: Unicode-casefold, NFC (macOS liefert zerlegte Umlaute)."""
    if not isinstance(value, str):
        return ""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", value).casefold())


def _file_name(artifact_path: Any) -> str:
    return artifact_path.rsplit("/", 1)[-1] if isinstance(artifact_path, str) else ""


def _clip_name(conn, candidate_id: str, artifact_path: Any) -> str:
    """Name eines Clips: seine Reservierung, wie im Export.

    Die Datei behaelt den Namen, unter dem sie gerendert wurde; er gilt nur
    noch fuer Altbestand ohne Reservierung.
    """
    try:
        return _candidate_name(conn, candidate_id)
    except ValueError:
        return _file_name(artifact_path)


def _fold_clip_name(key: Any, variant_no: Any, artifact_path: Any) -> str:
    """Suchschluessel desselben Namens aus Spaltenwerten.

    Als SQL-Funktion darf sie selbst keine Abfrage stellen, deshalb die Teile
    von ``cuts._candidate_name`` statt eines Aufrufs.
    """
    name = _file_name(artifact_path)
    if isinstance(key, str):
        extension = "flac" if name.lower().endswith(".flac") else "wav"
        try:
            name = preview_name("", _strip_reserved_variant(key, int(variant_no)),
                                int(variant_no), extension)
        except ValueError:
            pass
    return _fold(name)


def _safe_join(root: Path, relative: str) -> Path:
    """Loest einen relativen Projektpfad zu einem sicheren absoluten Pfad.

    * ``relative`` muss POSIX-artig, ohne Laufwerk, ohne ``..`` sein.
    * Ergebnis liegt unterhalb ``root`` (case-insensitiv geprueft).
    """
    if not isinstance(relative, str) or not relative:
        raise ValueError("BAD_PATH")
    if "\\" in relative or "\x00" in relative:
        raise ValueError("BAD_PATH")
    if relative.startswith("/") or re.match(r"^[A-Za-z]:", relative):
        raise ValueError("BAD_PATH")
    parts = relative.split("/")
    for part in parts:
        if not part or part in (".", ".."):
            raise ValueError("BAD_PATH")
    root_abs = Path(root).resolve()
    target = (root_abs / Path(*parts)).resolve()
    root_n = str(root_abs).casefold()
    tgt_n = str(target).casefold()
    if not (tgt_n == root_n or tgt_n.startswith(root_n + _SEP)):
        raise ValueError("BAD_PATH")
    return target


_SEP = "\\" if Path(".").resolve().drive else "/"


# ---------------------------------------------------------------------------
# Candidate-DTO
# ---------------------------------------------------------------------------

def _common_dto(conn, cand_row, rev_row, track_row, artifact_row, decision_row,
                warnings: list[str], native_artifact_id: Optional[str],
                track_rate: int, frames: int) -> dict:
    """Baut das vertragliche Candidate-DTO inkl. optionaler Zusatzfelder."""
    artifact_id = artifact_row["id"] if artifact_row else ""
    dto = {
        "candidate_id": cand_row["id"],
        "revision_id": rev_row["id"],
        "state_version": cand_row["state_version"],
        "assignment_id": cand_row["assignment_id"],
        "track_id": rev_row["track_id"],
        "start_frame": rev_row["start_frame"],
        "end_frame_exclusive": rev_row["end_frame_exclusive"],
        "frames": frames,
        "rate": track_rate,
        "name": _clip_name(conn, cand_row["id"],
                           artifact_row["relative_audio_path"] if artifact_row else None),
        "decision": (decision_row["decision"] if decision_row else "unreviewed") if (decision_row is None or decision_row["decision"] != "undone") else "unreviewed",
        "warnings": warnings,
        "artifact_id": artifact_id,
        "native_artifact_id": native_artifact_id,
        "lifecycle": cand_row["lifecycle"],
        "track_sample_rate": track_rate,
        "track_frames": frames,
        "artifact_role": artifact_row["artifact_role"] if artifact_row else None,
        "format_fingerprint": artifact_row["format_fingerprint"] if artifact_row else None,
        "audio_sha256": artifact_row["audio_hash"] if artifact_row else None,
        "sidecar_sha256": artifact_row["sidecar_hash"] if artifact_row else None,
    }
    return dto


def _artifact_for_revision(conn, revision_id: str):
    return conn.execute(
        "SELECT id, owner_type, owner_id, artifact_role, relative_audio_path, "
        "relative_sidecar_path, audio_hash, sidecar_hash, format_fingerprint "
        "FROM artifact WHERE owner_type='revision' AND owner_id=? "
        "AND artifact_role='pcm_master' AND state='published' "
        "ORDER BY created_at DESC LIMIT 1",
        (revision_id,),
    ).fetchone()


def _native_track_artifact(conn, track_id: str):
    """Dekodierte Spur des Kandidaten.

    Ueber die Track-ID, nicht ueber die Quelle: eine Datei kann mehrere
    importierte Audiospuren haben.
    """
    return conn.execute(
        "SELECT id, relative_audio_path FROM artifact "
        "WHERE owner_type='track' AND artifact_role='pcm_master' AND state='published' "
        "AND owner_id=? AND relative_audio_path IS NOT NULL "
        "ORDER BY created_at ASC LIMIT 1",
        (track_id,),
    ).fetchone()


def _decision(conn, candidate_id: str, revision_id: str):
    return conn.execute(
        "SELECT decision FROM review_decision WHERE candidate_id=? AND revision_id=? "
        "ORDER BY decision_no DESC LIMIT 1",
        (candidate_id, revision_id),
    ).fetchone()


def _qc_warnings(conn, revision_id: str, artifact_id: Optional[str]) -> list[str]:
    if artifact_id:
        rows = conn.execute(
            "SELECT code FROM qc_result WHERE revision_id=? AND artifact_id=? "
            "AND severity IN ('hard','review') ORDER BY code",
            (revision_id, artifact_id),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT code FROM qc_result WHERE revision_id=? "
            "AND severity IN ('hard','review') ORDER BY code",
            (revision_id,),
        ).fetchall()
    return [r["code"] for r in rows]


def _recipe(conn, revision_id: str) -> Optional[dict]:
    """Gespeichertes Render-Rezept einer Revision; ``None`` wenn unlesbar."""
    row = conn.execute(
        "SELECT recipe_json FROM revision WHERE id=?", (revision_id,)).fetchone()
    try:
        recipe = json.loads(row["recipe_json"]) if row is not None else None
    except (TypeError, ValueError):
        return None
    return recipe if isinstance(recipe, dict) else None


def _build_dto(conn, cand_row, rev_row) -> dict:
    track_row = conn.execute(
        "SELECT id, source_id, sample_rate, frame_count FROM track WHERE id=?",
        (rev_row["track_id"],),
    ).fetchone()
    if track_row is None:
        raise ValueError("UNKNOWN_TRACK")
    artifact_row = _artifact_for_revision(conn, rev_row["id"])
    decision_row = _decision(conn, cand_row["id"], rev_row["id"])
    warnings = _qc_warnings(conn, rev_row["id"], artifact_row["id"] if artifact_row else None)
    native = _native_track_artifact(conn, track_row["id"])
    native_id = native["id"] if native else None
    rate = int(track_row["sample_rate"])
    frames = int(track_row["frame_count"])
    dto = _common_dto(conn, cand_row, rev_row, track_row, artifact_row,
                      decision_row, warnings, native_id, rate, frames)
    recipe = _recipe(conn, rev_row["id"])
    if recipe is not None:
        dto["recipe"] = recipe
    return dto


# ---------------------------------------------------------------------------
# candidates.list
# ---------------------------------------------------------------------------

def _list(conn, q: Mapping[str, Any]) -> dict:
    limit = _int(q.get("limit", 50), "BAD_LIMIT")
    if not 1 <= limit <= _LIST_LIMIT:
        raise ValueError("BAD_LIMIT")
    offset = _int(q.get("offset", 0), "BAD_OFFSET")
    decision = q.get("decision")
    if decision is not None and decision not in ("accepted", "rejected", "deferred",
                                                 "unreviewed", "undone"):
        raise ValueError("BAD_DECISION")
    assignment_id = q.get("assignment_id")
    if assignment_id is not None:
        assignment_id = _uuid(assignment_id, "BAD_ASSIGNMENT")
    batch_id = q.get("batch_id")
    if batch_id is not None:
        batch_id = _uuid(batch_id, "BAD_BATCH")
    search = q.get("search")
    if search is not None:
        if not isinstance(search, str) or len(search.encode("utf-8")) > _SEARCH_LIMIT:
            raise ValueError("BAD_SEARCH")
        search_key = _fold(search)
    warnings_filter = q.get("warnings")
    if warnings_filter is not None and not isinstance(warnings_filter, bool):
        raise ValueError("BAD_WARNINGS")

    warn_expr = (
        "CASE WHEN EXISTS (SELECT 1 FROM qc_result q WHERE "
        "q.revision_id=c.current_revision_id AND q.severity IN ('hard','review') "
        "AND (NOT EXISTS (SELECT 1 FROM artifact ax WHERE ax.owner_type='revision' "
        "AND ax.owner_id=c.current_revision_id AND ax.artifact_role='pcm_master' "
        "AND ax.state='published') OR q.artifact_id=(SELECT ay.id FROM artifact ay "
        "WHERE ay.owner_type='revision' AND ay.owner_id=c.current_revision_id "
        "AND ay.artifact_role='pcm_master' AND ay.state='published' "
        "ORDER BY ay.created_at DESC LIMIT 1))) THEN 1 ELSE 0 END"
    )
    base_sql = (
        "SELECT c.id AS id, c.assignment_id, c.lifecycle, c.state_version, "
        "c.current_revision_id, c.variant_no, c.name_namespace, "
        + warn_expr + " AS has_warnings "
        "FROM candidate c "
        "WHERE c.current_revision_id IS NOT NULL"
    )
    clauses: list[str] = []
    args: list[Any] = []
    if assignment_id is not None:
        clauses.append("c.assignment_id=?")
        args.append(assignment_id)
    if batch_id is not None:
        # Nur Clips, die DIESER Stapel ergeben hat (wie ``batch.status``: aus
        # den Job-Checkpoints, einschliesslich wiederverwendeter Clips), nicht
        # alle Clips derselben Quellen.
        clauses.append(
            "c.id IN (SELECT CASE WHEN e.type='object' "
            "THEN json_extract(e.value,'$.candidate_id') END "
            "FROM batch_item bi JOIN job j ON j.batch_item_id=bi.id, "
            "json_each(CASE WHEN json_valid(j.checkpoint_json) "
            "THEN j.checkpoint_json ELSE '{}' END, '$.rendered') e "
            "WHERE bi.batch_id=?)"
        )
        args.append(batch_id)
    if decision is not None:
        clauses.append(
            "COALESCE(NULLIF((SELECT d.decision FROM review_decision d "
            "WHERE d.candidate_id=c.id AND d.revision_id=c.current_revision_id "
            "ORDER BY d.decision_no DESC LIMIT 1), 'undone'), 'unreviewed')=?"
        )
        args.append(decision)
    if search is not None:
        # Literale Teilstringsuche: Namen enthalten haeufig '_' und sollen
        # nicht wie LIKE-Wildcards behandelt werden. Zusaetzlich zu den
        # Kandidatennamen (Artefaktpfad) werden die Quellenangaben und ein
        # etwaiger Quellen-Alias durchsucht.
        clauses.append(
            "(INSTR(foley_fold_clip((SELECT nr.canonical_name_key FROM name_reservation nr "
            "WHERE nr.candidate_id=c.id LIMIT 1), c.variant_no, (SELECT a.relative_audio_path FROM artifact a "
            "WHERE a.owner_type='revision' AND a.owner_id=c.current_revision_id "
            "AND a.artifact_role='pcm_master' AND a.state='published' "
            "ORDER BY a.created_at DESC LIMIT 1)), ?) > 0 OR EXISTS ("
            "SELECT 1 FROM assignment sasg JOIN source ss ON ss.id=sasg.source_id "
            "LEFT JOIN source_alias sal ON sal.id=sasg.source_alias_id "
            "WHERE sasg.id=c.assignment_id AND ("
            "INSTR(foley_fold(ss.original_basename), ?) > 0 OR "
            "INSTR(foley_fold(COALESCE(sal.observed_basename, '')), ?) > 0)))"
        )
        args.extend([search_key, search_key, search_key])
        # SQLites LOWER kennt nur ASCII ("Über" != "über").
        conn.create_function("foley_fold", 1, _fold, deterministic=True)
        conn.create_function("foley_fold_clip", 3, _fold_clip_name, deterministic=True)
    if warnings_filter is not None:
        clauses.append("has_warnings=" + ("1" if warnings_filter else "0"))
    if clauses:
        base_sql += " AND " + " AND ".join(clauses)

    total = conn.execute(
        "SELECT COUNT(*) FROM (" + base_sql + ")",
        tuple(args),
    ).fetchone()[0]
    decision_expr = (
        "COALESCE(NULLIF((SELECT d.decision FROM review_decision d "
        "WHERE d.candidate_id=s.id AND d.revision_id=s.current_revision_id "
        "ORDER BY d.decision_no DESC LIMIT 1), 'undone'), 'unreviewed')"
    )
    counts = {"total": int(total), "accepted": 0, "rejected": 0,
              "deferred": 0, "unreviewed": 0, "with_warnings": 0}
    for count_row in conn.execute(
        "SELECT " + decision_expr + " AS dec, COUNT(*) AS n FROM ("
        + base_sql + ") s GROUP BY dec",
        tuple(args),
    ):
        # Die SQL-Expression liefert nur diese vier Decision-Werte.
        counts[count_row["dec"]] = int(count_row["n"])
    counts["with_warnings"] = int(conn.execute(
        "SELECT COALESCE(SUM(has_warnings),0) FROM (" + base_sql + ") s",
        tuple(args),
    ).fetchone()[0])
    rows = conn.execute(
        # Reihenfolge der Aufnahme: Quellen wie importiert, darin nach Position.
        "SELECT s.* FROM (" + base_sql + ") s "
        "LEFT JOIN assignment oa ON oa.id=s.assignment_id "
        "LEFT JOIN source os ON os.id=oa.source_id "
        "LEFT JOIN revision ore ON ore.id=s.current_revision_id "
        "ORDER BY os.import_order, oa.order_index, s.assignment_id, "
        "ore.start_frame, ore.end_frame_exclusive, s.variant_no, s.id LIMIT ? OFFSET ?",
        (*args, limit, offset),
    ).fetchall()

    items: list[dict] = []
    for row in rows:
        rev_row = conn.execute(
            "SELECT id, track_id, start_frame, end_frame_exclusive FROM revision WHERE id=?",
            (row["current_revision_id"],),
        ).fetchone()
        if rev_row is None:
            continue
        items.append(_build_dto(conn, row, rev_row))
    return {"items": items, "total": int(total), "counts": counts}


# ---------------------------------------------------------------------------
# candidates.detail
# ---------------------------------------------------------------------------

def detail(p: Project, candidate_id: str) -> dict:
    cid = _uuid(candidate_id, "BAD_CANDIDATE")
    conn = p.db
    cand = conn.execute(
        "SELECT id, assignment_id, lifecycle, state_version, current_revision_id, "
        "variant_no, name_namespace FROM candidate WHERE id=?",
        (cid,),
    ).fetchone()
    if cand is None:
        raise ValueError("UNKNOWN_CANDIDATE")
    if cand["current_revision_id"] is None:
        raise ValueError("NO_ACTIVE_REVISION")
    rev = conn.execute(
        "SELECT id, track_id, start_frame, end_frame_exclusive "
        "FROM revision WHERE id=? AND candidate_id=?",
        (cand["current_revision_id"], cid),
    ).fetchone()
    if rev is None:
        raise ValueError("REVISION_MISMATCH")
    dto = _build_dto(conn, cand, rev)
    revised = list(conn.execute(
        "SELECT id, revision_no, origin, start_frame, end_frame_exclusive "
        "FROM revision WHERE candidate_id=? ORDER BY revision_no",
        (cid,),
    ))
    dto["revisions"] = [
        {
            "revision_id": r["id"],
            "revision_no": int(r["revision_no"]),
            "origin": r["origin"],
            "start_frame": int(r["start_frame"]),
            "end_frame_exclusive": int(r["end_frame_exclusive"]),
            "current": r["id"] == cand["current_revision_id"],
            "decision": (lambda row: row[0] if row else "unreviewed")(
                conn.execute(
                    "SELECT decision FROM review_decision WHERE candidate_id=? "
                    "AND revision_id=? ORDER BY decision_no DESC LIMIT 1",
                    (cid, r["id"]),
                ).fetchone()
            ),
        } for r in revised
    ]
    return dto


# ---------------------------------------------------------------------------
# media.info / peaks
# ---------------------------------------------------------------------------

def _resolve_artifact(conn, artifact_id: str) -> dict:
    aid = _uuid(artifact_id, "BAD_ARTIFACT")
    row = conn.execute(
        "SELECT id, artifact_role, relative_audio_path, relative_sidecar_path, "
        "audio_hash, sidecar_hash, state FROM artifact WHERE id=?",
        (aid,),
    ).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_ARTIFACT")
    if row["state"] not in ("published", "pending"):
        raise ValueError("ARTIFACT_NOT_AVAILABLE")
    return dict(row)


def _media_info(p: Project, artifact_id: str) -> dict:
    info = _resolve_artifact(p.db, artifact_id)
    path = _safe_join(p.root, info["relative_audio_path"])
    if not path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    observed = stable_sha256(path)
    if observed != info["audio_hash"]:
        raise ValueError("ARTIFACT_HASH_MISMATCH")
    return {
        "artifact_id": info["id"],
        "path": str(path),
        "relative_audio_path": info["relative_audio_path"],
        "sha256": observed,
        "size_bytes": path.stat().st_size,
        "artifact_role": info["artifact_role"],
    }


def _sidecar_pcm_shape(meta: Any) -> tuple[int, int, int]:
    """Liest (rate, channels, frames) aus einem Sidecar.

    Unterstuetzt das native P1-Format (``track.{sample_rate,channels,frames}``,
    autoritativ) und das gerenderte Format-Referenz-Receipt (``trace`` bzw.
    ``output`` mit ``parent``-Verifikation). Die Frame-Anzahl entspricht dem
    tatsaechlich dekodierten PCM-Stream des Artefakts.
    """
    if not isinstance(meta, dict):
        raise ValueError("SIDECAR_INVALID")
    version = meta.get("schema_version")
    if version == "format-reference-v1":
        trace = meta.get("trace")
        if not isinstance(trace, dict):
            raise ValueError("SIDECAR_INVALID")
        output = meta.get("output")
        if not isinstance(output, dict):
            raise ValueError("SIDECAR_INVALID")
        parent = meta.get("parent")
        if not isinstance(parent, dict):
            raise ValueError("SIDECAR_INVALID")
        children: dict[str, tuple[int, int, int]] = {}
        for name, src in (("trace", trace), ("output", output)):
            r = _strict_int(src.get("sample_rate"), "SIDECAR_INVALID", minimum=1)
            c = _strict_int(src.get("channels"), "SIDECAR_INVALID", minimum=1)
            f = _strict_int(src.get("frames"), "SIDECAR_INVALID", minimum=1)
            children[name] = (r, c, f)
        if children["trace"] != children["output"]:
            raise ValueError("SIDECAR_INVALID")
        pr = _strict_int(parent.get("sample_rate"), "SIDECAR_INVALID", minimum=1)
        pc = _strict_int(parent.get("channels"), "SIDECAR_INVALID", minimum=1)
        if (pr, pc) != children["trace"][:2]:
            raise ValueError("SIDECAR_INVALID")
        return children["trace"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("SIDECAR_INVALID")
    track = meta.get("track")
    if not isinstance(track, dict):
        raise ValueError("SIDECAR_INVALID")
    r = _strict_int(track.get("sample_rate"), "SIDECAR_INVALID", minimum=1)
    c = _strict_int(track.get("channels"), "SIDECAR_INVALID", minimum=1)
    f = _strict_int(track.get("frames"), "SIDECAR_INVALID", minimum=1)
    interval = meta.get("interval")
    if not isinstance(interval, dict):
        raise ValueError("SIDECAR_INVALID")
    s = _strict_int(interval.get("start_frame"), "SIDECAR_INVALID")
    e = _strict_int(interval.get("end_frame_exclusive"), "SIDECAR_INVALID")
    if not 0 <= s < e <= f:
        raise ValueError("SIDECAR_INVALID")
    return r, c, f


def _strict_int(value: Any, code: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(code)
    return value


def _open_pcm(path: Path, start: int, end: int, expected_rate: int,
              expected_channels: int) -> PcmTrack:
    """Oeffnet ein Projekt-WAV und prueft Layout und Bereich."""
    track = PcmTrack(path)
    if track.channels != expected_channels or track.rate != expected_rate:
        raise ValueError("LAYOUT_MISMATCH")
    if end > track.frames:
        layout = _wav_layout(path)
        # Header verspricht mehr, als die Datei enthaelt: abgeschnitten.
        raise ValueError("SIZE_MISMATCH" if layout and layout["truncated"] else "BOUNDS")
    return track


def _read_pcm_view(path: Path, start: int, end: int, expected_rate: int,
                   expected_channels: int) -> Any:
    """Liest nur den angefragten Frame-Bereich als ``float64`` (frames, channels).

    PCM 16/24/32 und Float 32/64 im RIFF/RF64-Container, auch als
    WAVE_FORMAT_EXTENSIBLE (so schreibt FFmpeg alles ueber 48 kHz).
    """
    return _open_pcm(path, start, end, expected_rate, expected_channels).read(start, end)


def _plot_level(value: float) -> float:
    """Float-Quellen duerfen ueber 0 dBFS liegen; der Vertrag endet bei +/-2."""
    return max(-2.0, min(2.0, float(value)))


def _media_peaks(p: Project, q: Mapping[str, Any]) -> dict:
    info = _resolve_artifact(p.db, q.get("artifact_id"))
    path = _safe_join(p.root, info["relative_audio_path"])
    if not path.is_file():
        raise ValueError("ARTIFACT_MISSING")
    if stable_sha256(path) != info["audio_hash"]:
        raise ValueError("ARTIFACT_HASH_MISMATCH")
    start = _int(q.get("start_frame"), "BAD_START")
    end = _int(q.get("end_frame_exclusive"), "BAD_END")
    bins = _int(q.get("bins", 1024), "BAD_BINS")
    if not 1 <= bins <= 4096:
        raise ValueError("BAD_BINS")
    if not 0 <= start < end:
        raise ValueError("BAD_BOUNDS")

    # Metadaten aus Sidecar lesen (autoritativ fuer Rate/Kanaele/Frames).
    # Sidecar-Bytes sind gehasht; sowohl native P1- als auch gerenderte
    # Format-Referenz-Receipts liefern die kanonischen Felder.
    sidecar = _safe_join(p.root, info["relative_sidecar_path"])
    if not sidecar.is_file():
        raise ValueError("SIDECAR_MISSING")
    sidecar_sha = _sha_file(sidecar)
    if info["sidecar_hash"] and sidecar_sha != info["sidecar_hash"]:
        raise ValueError("SIDECAR_HASH_MISMATCH")
    try:
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("SIDECAR_INVALID") from exc
    rate, channels, frames = _sidecar_pcm_shape(meta)
    if end > frames:
        raise ValueError("BAD_BOUNDS")

    track = _open_pcm(path, start, end, rate, channels)
    # Blockweise direkt aus der Datei; Positionen liegen auf der Track-Achse.
    out = _peaks(track, start, end, bins)
    min_vals: list[float] = []
    max_vals: list[float] = []
    starts: list[int] = []
    ends: list[int] = []
    for b in out:
        starts.append(int(b["start_frame"]))
        ends.append(int(b["end_frame_exclusive"]))
        # Downmix fuer Plot-Repraesentation nur als Aggregat; Rohkanal bleibt
        # in min/max je Bin ueber *_by_channel.
        mn = b["min"]
        mx = b["max"]
        min_vals.append(_plot_level(min(mn)))
        max_vals.append(_plot_level(max(mx)))
    return {
        "artifact_id": info["id"],
        "start_frame": start,
        "end_frame_exclusive": end,
        "frames": frames,
        "rate": rate,
        "channels": channels,
        "bins": len(out),
        "min": min_vals,
        "max": max_vals,
        "bin_starts": starts,
        "bin_ends": ends,
    }


# ---------------------------------------------------------------------------
# Editor-Draft
# ---------------------------------------------------------------------------

def _get_draft(conn, *, assignment_id: str, candidate_id: Optional[str]) -> Optional[dict]:
    if candidate_id is None:
        row = conn.execute(
            "SELECT id, assignment_id, candidate_id, base_revision_id, track_id, "
            "start_frame, end_frame_exclusive, loop_json, state_version, updated_at "
            "FROM editor_draft WHERE assignment_id=? AND candidate_id IS NULL "
            "ORDER BY updated_at DESC LIMIT 1",
            (assignment_id,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT id, assignment_id, candidate_id, base_revision_id, track_id, "
            "start_frame, end_frame_exclusive, loop_json, state_version, updated_at "
            "FROM editor_draft WHERE assignment_id=? AND candidate_id=? "
            "ORDER BY updated_at DESC LIMIT 1",
            (assignment_id, candidate_id),
        ).fetchone()
    if row is None:
        return None
    return {
        "draft_id": row["id"],
        "assignment_id": row["assignment_id"],
        "candidate_id": row["candidate_id"],
        "base_revision_id": row["base_revision_id"],
        "track_id": row["track_id"],
        "start_frame": int(row["start_frame"]),
        "end_frame_exclusive": int(row["end_frame_exclusive"]),
        "loop": json.loads(row["loop_json"]) if row["loop_json"] else None,
        "state_version": int(row["state_version"]),
        "updated_at": row["updated_at"],
    }


def _validate_frames(conn, track_id: str, start: int, end: int) -> None:
    row = conn.execute(
        "SELECT frame_count FROM track WHERE id=?", (track_id,)
    ).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_TRACK")
    frames = int(row["frame_count"])
    if not 0 <= start < end <= frames:
        raise ValueError("BAD_BOUNDS")


def _save_draft(conn, q: Mapping[str, Any]) -> dict:
    assignment_id = _uuid(q.get("assignment_id"), "BAD_ASSIGNMENT")
    candidate_id = q.get("candidate_id")
    if candidate_id is not None:
        candidate_id = _uuid(candidate_id, "BAD_CANDIDATE")
    base_revision_id = q.get("base_revision_id")
    if base_revision_id is not None:
        base_revision_id = _uuid(base_revision_id, "BAD_REVISION")
    track_id = _uuid(q.get("track_id"), "BAD_TRACK")
    start = _int(q.get("start_frame"), "BAD_START")
    end = _int(q.get("end_frame_exclusive"), "BAD_END")
    expected = _int(q.get("expected_state_version", 0), "BAD_VERSION")
    loop = q.get("loop")
    if loop is not None:
        if not isinstance(loop, Mapping):
            raise ValueError("BAD_LOOP")
        loop = dict(loop)
        _canonical(loop)
    _validate_frames(conn, track_id, start, end)

    row = conn.execute(
        "SELECT id, state_version FROM assignment WHERE id=?", (assignment_id,)
    ).fetchone()
    if row is None:
        raise ValueError("UNKNOWN_ASSIGNMENT")
    if candidate_id is not None:
        cand = conn.execute(
            "SELECT assignment_id, current_revision_id FROM candidate WHERE id=?",
            (candidate_id,),
        ).fetchone()
        if cand is None:
            raise ValueError("UNKNOWN_CANDIDATE")
        if cand["assignment_id"] != assignment_id:
            raise ValueError("CANDIDATE_MISMATCH")
        if base_revision_id is not None:
            rev = conn.execute(
                "SELECT candidate_id, track_id FROM revision WHERE id=?",
                (base_revision_id,),
            ).fetchone()
            if rev is None or rev["candidate_id"] != candidate_id:
                raise ValueError("BASE_REVISION_MISMATCH")
            if rev["track_id"] != track_id:
                raise ValueError("TRACK_MISMATCH")

    existing = _get_draft(conn, assignment_id=assignment_id, candidate_id=candidate_id)
    if existing is None:
        if expected not in (0, None):
            raise ValueError("STALE_STATE_VERSION")
        did = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO editor_draft(id,assignment_id,candidate_id,base_revision_id,"
            "track_id,start_frame,end_frame_exclusive,loop_json,state_version,"
            "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (did, assignment_id, candidate_id, base_revision_id, track_id,
             start, end, _canonical(loop) if loop is not None else None,
             1, CLOCK()),
        )
        return {
            "draft_id": did,
            "assignment_id": assignment_id,
            "candidate_id": candidate_id,
            "base_revision_id": base_revision_id,
            "track_id": track_id,
            "start_frame": start,
            "end_frame_exclusive": end,
            "loop": loop,
            "state_version": 1,
        }
    if existing["state_version"] != expected:
        raise ValueError("STALE_STATE_VERSION")
    new_version = existing["state_version"] + 1
    conn.execute(
        "UPDATE editor_draft SET base_revision_id=?, track_id=?, start_frame=?, "
        "end_frame_exclusive=?, loop_json=?, state_version=?, updated_at=? "
        "WHERE id=? AND state_version=?",
        (base_revision_id, track_id, start, end,
         _canonical(loop) if loop is not None else None,
         new_version, CLOCK(), existing["draft_id"], expected),
    )
    return {
        "draft_id": existing["draft_id"],
        "assignment_id": assignment_id,
        "candidate_id": candidate_id,
        "base_revision_id": base_revision_id,
        "track_id": track_id,
        "start_frame": start,
        "end_frame_exclusive": end,
        "loop": loop,
        "state_version": new_version,
    }


def _reset_draft(conn, q: Mapping[str, Any]) -> dict:
    assignment_id = _uuid(q.get("assignment_id"), "BAD_ASSIGNMENT")
    candidate_id = q.get("candidate_id")
    if candidate_id is not None:
        candidate_id = _uuid(candidate_id, "BAD_CANDIDATE")
    expected = _int(q.get("expected_state_version"), "BAD_VERSION")
    existing = _get_draft(conn, assignment_id=assignment_id, candidate_id=candidate_id)
    if existing is None:
        raise ValueError("DRAFT_MISSING")
    if existing["state_version"] != expected:
        raise ValueError("STALE_STATE_VERSION")
    # Reset loescht die Sitzung, nicht die Revision. Kein Loeschen von Bytes.
    conn.execute("DELETE FROM editor_draft WHERE id=? AND state_version=?",
                 (existing["draft_id"], expected))
    return {"draft_id": existing["draft_id"], "deleted": True}


def _canonical(value: Any) -> str:
    def _check(v: Any) -> None:
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return
        if isinstance(v, int):
            if abs(v) > 2**63 - 1:
                raise ValueError("PAYLOAD_INT_RANGE")
            return
        if isinstance(v, float):
            if not math.isfinite(v):
                raise ValueError("PAYLOAD_NON_FINITE")
            return
        if isinstance(v, list):
            for i in v:
                _check(i)
            return
        if isinstance(v, dict):
            for k, val in v.items():
                if not isinstance(k, str):
                    raise ValueError("PAYLOAD_KEY")
                _check(val)
            return
        raise ValueError("PAYLOAD_TYPE")

    _check(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def _get_draft_q(conn, q: Mapping[str, Any]) -> dict:
    assignment_id = _uuid(q.get("assignment_id"), "BAD_ASSIGNMENT")
    candidate_id = q.get("candidate_id")
    if candidate_id is not None:
        candidate_id = _uuid(candidate_id, "BAD_CANDIDATE")
    row = _get_draft(conn, assignment_id=assignment_id, candidate_id=candidate_id)
    return {"draft": row}


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def _detail_q(p: Project, q: Mapping[str, Any]) -> dict:
    cid = q.get("candidate_id")
    if cid is None:
        raise ValueError("BAD_CANDIDATE")
    return detail(p, _uuid(cid, "BAD_CANDIDATE"))


_HANDLERS_BULK = {
    "candidates.list": _list,
    "editor.get_draft": _get_draft_q,
}


def handle(p: Project, tools: Mapping[str, str], method: str, q: Mapping[str, Any]) -> dict:
    if method not in METHODS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")

    if method == "candidates.list":
        with p.transaction() as conn:
            return _list(conn, q)
    if method == "candidates.detail":
        return _detail_q(p, q)
    if method == "media.info":
        return _media_info(p, q.get("artifact_id"))
    if method == "media.peaks":
        with p.transaction() as conn:
            return _media_peaks(p, q)
    if method in ("editor.save_draft", "editor.reset"):
        token = q.get("mutation_token")
        params = {k: v for k, v in q.items() if k != "mutation_token"}
        fn = (lambda: _save_draft(p.db, params)) if method == "editor.save_draft" \
            else (lambda: _reset_draft(p.db, params))
        return p.mutate(method, token if isinstance(token, str) else "", params, fn)
    if method == "editor.get_draft":
        with p.transaction() as conn:
            return _get_draft_q(conn, q)
    raise ValueError("UNKNOWN_METHOD")


__all__ = ["METHODS", "handle", "detail"]
