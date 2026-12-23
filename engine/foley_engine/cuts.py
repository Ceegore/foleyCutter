"""Editor-Cut und Proposal-Lebenszyklus (P1c/P3c/P6b).

Auftrag:
  * ``cut`` erzeugt/aktualisiert eine ``candidate`` plus erste Revision und
    bei neuen Candidates eine ``pending`` Proposal, alternativ eine Proposal
    fuer einen bestehenden Kandidaten ohne den aktiven Stand zu wechseln.
  * ``proposal.list`` listet Proposals eines Kandidaten (oder eines
    Assignments), inklusive aktueller Revision.
  * ``proposal.adopt`` aktiviert eine Proposal-Revision transaktional mit
    CAS auf ``state_version`` und ``base_revision_id``. Adoption und optionale
    Reviewentscheidung (``decision=accepted`` mit ACKs) im selben Commit.
  * ``proposal.dismiss`` setzt Proposal ``dismissed`` und Version++ ohne
    aktive Revision zu wechseln.

Strikt: nur DB-Schreibzugriffe in ``p.mutate``; Dateisystemarbeit vorher.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Mapping, Optional

from . import rendering
from .lib import media as lib_media
from .lib import render_media
from .lib.contracts import (
    canonical_hash,
    interval as contract_interval,
    normalize_token,
    preview_name,
    safe_token,
    sha256_file,
    strict_json,
)

_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_ORIGIN = {"auto", "editor", "ml", "loop", "import", "reanalyze", "manual"}
_MODE_DEFAULT = "new"

METHODS = (
    "editor.commit",
    "proposal.list",
    "proposal.adopt",
    "proposal.dismiss",
)


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------

def _is_uuid(value: Any) -> bool:
    return isinstance(value, str) and bool(_UUID4.match(value))


def _now_sql() -> str:
    return "datetime('now')"


def _dumps(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("JSON_INVALID") from exc


def _loads(raw: Any) -> Any:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("DB_JSON_INVALID")
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise ValueError("DB_JSON_INVALID") from exc


def _winner_decision(conn: Any, candidate_id: str, revision_id: str) -> tuple[str, Optional[str]]:
    """Neueste Entscheidung genau fuer (candidate, revision) - nicht geerbt."""
    row = conn.execute(
        "SELECT id, decision FROM review_decision WHERE candidate_id=? AND revision_id=? "
        "ORDER BY decision_no DESC LIMIT 1",
        (candidate_id, revision_id),
    ).fetchone()
    if row is None:
        return "unreviewed", None
    dec = row["decision"]
    if dec == "undone":
        return "unreviewed", row["id"]
    if dec not in ("accepted", "rejected", "deferred"):
        return "unreviewed", row["id"]
    if dec == "deferred":
        return "unreviewed", row["id"]
    return dec, row["id"]


def _warnings_for_revision(conn: Any, revision_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT code FROM qc_result WHERE revision_id=? AND severity IN ('hard','review') "
        "ORDER BY code",
        (revision_id,),
    ).fetchall()
    out: list[str] = []
    for row in rows:
        code = row["code"]
        if isinstance(code, str) and code and code not in out:
            out.append(code)
    return out


def _candidate_dto(conn: Any, candidate_row: Any, revision_row: Any,
                   artifact_id: Optional[str] = None,
                   proposal_id: Optional[str] = None) -> dict[str, Any]:
    if candidate_row is None or revision_row is None:
        raise ValueError("INVALID_CANDIDATE")
    decision, _ = _winner_decision(conn, candidate_row["id"], revision_row["id"])
    warnings = _warnings_for_revision(conn, revision_row["id"])
    track = conn.execute(
        "SELECT id, sample_rate, frame_count FROM track WHERE id=?",
        (revision_row["track_id"],),
    ).fetchone()
    if track is None:
        raise ValueError("TRACK_NOT_FOUND")
    name_key = _candidate_name(conn, candidate_row["id"])
    return {
        "candidate_id": candidate_row["id"],
        "revision_id": revision_row["id"],
        "state_version": int(candidate_row["state_version"]),
        "assignment_id": candidate_row["assignment_id"],
        "track_id": revision_row["track_id"],
        "start_frame": int(revision_row["start_frame"]),
        "end_frame_exclusive": int(revision_row["end_frame_exclusive"]),
        "frames": int(track["frame_count"]),
        "rate": int(track["sample_rate"]),
        "name": name_key,
        "decision": decision,
        "warnings": warnings,
        "artifact_id": artifact_id,
        "proposal_id": proposal_id,
    }


def _strip_reserved_variant(stem: str, variant_no: int) -> str:
    """Entfernt den bereits im Reservierungsschluessel enthaltenen Suffix.

    ``name_reservation.canonical_name_key`` traegt den Variantensuffix; der
    gemeinsame ``preview_name`` haengt ihn erneut an. Beide Aufrufer muessen
    daher denselben Basisstamm verwenden, sonst entsteht ``..._v001_v001``.
    """
    suffix = f"_v{variant_no:03d}"
    return stem[: -len(suffix)] if stem.endswith(suffix) else stem


def _candidate_name(conn: Any, candidate_id: str) -> str:
    row = conn.execute(
        "SELECT name_namespace, variant_no FROM candidate WHERE id=?",
        (candidate_id,),
    ).fetchone()
    if row is None:
        raise ValueError("CANDIDATE_NOT_FOUND")
    stem_row = conn.execute(
        "SELECT canonical_name_key FROM name_reservation WHERE candidate_id=? LIMIT 1",
        (candidate_id,),
    ).fetchone()
    if stem_row is None:
        raise ValueError("NAME_RESERVATION_MISSING")
    # Der Name eines Clips ist seine Reservierung (Stamm + ``_vNNN``) plus das
    # Format der aktuellen Revision. Die Datei im Artefaktordner behaelt den
    # Namen, unter dem sie gerendert wurde (er steckt im Receipt-Fingerprint);
    # fuer Liste und Export zaehlt aber die Reservierung, damit eine spaetere
    # Umbenennung ueberhaupt wirken kann. Ohne Umbenennung sind beide gleich.
    art = conn.execute(
        "SELECT a.relative_audio_path FROM candidate c "
        "JOIN artifact a ON a.owner_type='revision' AND a.owner_id=c.current_revision_id "
        "WHERE c.id=? AND a.state='published' AND a.artifact_role='pcm_master' LIMIT 1",
        (candidate_id,),
    ).fetchone()
    extension = "wav"
    if art is not None and isinstance(art["relative_audio_path"], str) \
            and art["relative_audio_path"].lower().endswith(".flac"):
        extension = "flac"
    variant_no = int(row["variant_no"])
    stem = _strip_reserved_variant(stem_row["canonical_name_key"], variant_no)
    return preview_name("", stem, variant_no, extension)


# ---------------------------------------------------------------------------
# Parameter-Validierung
# ---------------------------------------------------------------------------

def _require_uuid(params: Mapping[str, Any], key: str) -> str:
    value = params.get(key)
    if not _is_uuid(value):
        raise ValueError("BAD_" + key.upper())
    return value


def _require_int(params: Mapping[str, Any], key: str, *, minimum: int = 0) -> int:
    value = params.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError("BAD_" + key.upper())
    return value


# ---------------------------------------------------------------------------
# Track-/Assignment-Kontext fuer cut
# ---------------------------------------------------------------------------

def _load_track_context(conn: Any, track_id: str, assignment_id: str) -> dict[str, Any]:
    if not _is_uuid(track_id):
        raise ValueError("BAD_TRACK_ID")
    if not _is_uuid(assignment_id):
        raise ValueError("BAD_ASSIGNMENT_ID")
    row = conn.execute(
        "SELECT id, source_id, parent_track_id, artifact_id, sample_rate, "
        "channel_count, channel_layout, frame_count, stream_index "
        "FROM track WHERE id=?",
        (track_id,),
    ).fetchone()
    if row is None:
        raise ValueError("TRACK_NOT_FOUND")
    asg = conn.execute(
        "SELECT id, project_id, source_id, source_alias_id, request_id, "
        "exception_code FROM assignment WHERE id=?",
        (assignment_id,),
    ).fetchone()
    if asg is None:
        raise ValueError("ASSIGNMENT_NOT_FOUND")
    if asg["source_id"] != row["source_id"] and row["parent_track_id"] is None:
        # Direct-track muss zur Source der Assignment gehoeren (Roottrack).
        raise ValueError("TRACK_NOT_ASSIGNED")
    return {
        "track_id": row["id"],
        "assignment_id": asg["id"],
        "source_id": row["source_id"],
        "project_id": asg["project_id"],
        "artifact_id": row["artifact_id"],
        "sample_rate": int(row["sample_rate"]),
        "channel_count": int(row["channel_count"]),
        "frame_count": int(row["frame_count"]),
        "stream_index": int(row["stream_index"]),
    }


# ---------------------------------------------------------------------------
# editor.commit / cut
# ---------------------------------------------------------------------------

def cut(p: Any, tools: Mapping[str, str], q: Mapping[str, Any]) -> dict[str, Any]:
    """Erzeugt eine Revision und ggf. Proposal.

    ``q`` (Pflicht): assignment_id, track_id, start_frame, end_frame_exclusive,
    mutation_token. Optional: candidate_id, base_revision_id,
    expected_state_version, mode, recipe, prefix, base_name, origin.
    """
    if not isinstance(q, Mapping):
        raise ValueError("BAD_QUERY")
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    assignment_id = _require_uuid(q, "assignment_id")
    track_id = _require_uuid(q, "track_id")
    start = _require_int(q, "start_frame", minimum=0)
    end = _require_int(q, "end_frame_exclusive", minimum=0)
    recipe = rendering.recipe_from_params(q.get("recipe"))
    origin = q.get("origin", "editor")
    if origin not in _ORIGIN:
        raise ValueError("BAD_ORIGIN")
    mode = q.get("mode", _MODE_DEFAULT)
    if mode not in ("new", "existing"):
        raise ValueError("BAD_MODE")

    prefix = q.get("prefix")
    if prefix is not None and not isinstance(prefix, str):
        raise ValueError("BAD_PREFIX")
    base_name = q.get("base_name")
    if base_name is not None and not isinstance(base_name, str):
        raise ValueError("BAD_BASE_NAME")

    candidate_id = q.get("candidate_id")
    if candidate_id is not None and not _is_uuid(candidate_id):
        raise ValueError("BAD_CANDIDATE_ID")
    base_revision_id = q.get("base_revision_id")
    if base_revision_id is not None and not _is_uuid(base_revision_id):
        raise ValueError("BAD_BASE_REVISION_ID")
    expected_state_version = q.get("expected_state_version")
    if expected_state_version is not None:
        if not isinstance(expected_state_version, int) or isinstance(expected_state_version, bool) \
                or expected_state_version < 0:
            raise ValueError("BAD_EXPECTED_STATE_VERSION")

    if mode == "new" and candidate_id is not None:
        raise ValueError("MODE_CONFLICT")
    if mode == "existing" and candidate_id is None:
        raise ValueError("CANDIDATE_REQUIRED")

    # Kontext lesen.
    conn = p.db
    ctx = _load_track_context(conn, track_id, assignment_id)
    if not (0 <= start < end <= ctx["frame_count"]):
        raise ValueError("INVALID_BOUNDS")

    parent = rendering._load_track_parent(p, track_id)  # noqa: SLF001 - intern

    # Namensplanung.
    if candidate_id is None:
        if not base_name:
            base_name = _default_base_name(conn, assignment_id)
        if not base_name:
            raise ValueError("BAD_BASE_NAME")
        namespace = _namespace_for_assignment(conn, assignment_id)
        # Deterministische Reservierungs-Pruefung im Read-Kontext.
        variant, filename, stem = rendering.choose_reserved_name(
            conn,
            namespace=namespace,
            prefix=prefix,
            base=base_name,
            container=recipe["container"],
            candidate_id=None,
        )
        target_candidate_id = str(uuid.uuid4())
        target_revision_no = 1
        is_new_candidate = True
    else:
        row = conn.execute(
            "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
            "lifecycle, state_version FROM candidate WHERE id=?",
            (candidate_id,),
        ).fetchone()
        if row is None:
            raise ValueError("CANDIDATE_NOT_FOUND")
        if row["assignment_id"] != assignment_id:
            raise ValueError("CANDIDATE_ASSIGNMENT_MISMATCH")
        if row["lifecycle"] != "active":
            raise ValueError("CANDIDATE_RETIRED")
        if expected_state_version is not None and int(row["state_version"]) != expected_state_version:
            raise ValueError("STALE_REVISION")
        if base_revision_id is not None:
            if row["current_revision_id"] != base_revision_id:
                raise ValueError("STALE_REVISION")
        stem_row = conn.execute(
            "SELECT canonical_name_key FROM name_reservation WHERE candidate_id=? LIMIT 1",
            (candidate_id,),
        ).fetchone()
        if stem_row is None:
            raise ValueError("NAME_RESERVATION_MISSING")
        stem = _strip_reserved_variant(stem_row["canonical_name_key"],
                                       int(row["variant_no"]))
        variant = int(row["variant_no"])
        filename = preview_name("", stem, variant, recipe["container"])
        namespace = row["name_namespace"]
        target_candidate_id = candidate_id
        nxt = conn.execute(
            "SELECT COALESCE(MAX(revision_no),0)+1 AS n FROM revision WHERE candidate_id=?",
            (candidate_id,),
        ).fetchone()
        target_revision_no = int(nxt["n"]) if nxt is not None else 1
        is_new_candidate = False

    # Namenskollision im Ziel-Format (Fallback auf Abweichungspruefung).
    suffix = _format_suffix(recipe)
    if not filename.endswith(suffix):
        # WAV/FLAC-Identitaet: gleicher Stem, aber Formatname reserviert.
        filename = filename[: -len(".wav" if filename.endswith(".wav") else ".flac")] + suffix

    # Datei erzeugen ausserhalb Transaktion.
    artifact_id = str(uuid.uuid4())
    try:
        staging = rendering.materialize_render(
            p,
            tools,
            track=parent,
            recipe=recipe,
            interval_start=start,
            interval_end=end,
            filename=filename,
            artifact_id=artifact_id,
        )
    except ValueError:
        raise

    if not staging or not staging.get("verification", {}).get("recipe_replay") == "pass":
        raise ValueError("RENDER_VERIFY_FAILED")

    format_receipt = staging["format_receipt"]
    tech = {
        "track_id": track_id,
        "assignment_id": assignment_id,
        "recipe": format_receipt["recipe"],
        "trace": format_receipt["trace"],
        "output": format_receipt["output"],
        "encoding": format_receipt["encoding"],
        "tools": format_receipt["tools"],
        "parent": format_receipt["parent"],
    }
    source_info = {
        "assignment_id": assignment_id,
        "source_sha256": format_receipt["parent"].get("source_sha256"),
        "source_original_basename": format_receipt["parent"].get("source_basename"),
    }

    result: dict[str, Any] = {}
    persist_state: dict[str, Any] = {"staging": staging, "tech": tech}

    def _apply() -> Mapping[str, Any]:
        conn2 = p.db
        if conn2.in_transaction is False:  # pragma: no cover - mutate beginnt Tx
            raise ValueError("TRANSACTION_REQUIRED")
        ctx2 = _load_track_context(conn2, track_id, assignment_id)
        if (start, end) > (ctx2["frame_count"], ctx2["frame_count"]) or end > ctx2["frame_count"]:
            raise ValueError("STALE_REVISION")

        if is_new_candidate:
            conn2.execute(
                "INSERT INTO candidate(id, assignment_id, name_namespace, variant_no, "
                "current_revision_id, lifecycle, state_version, created_at) "
                "VALUES(?,?,?,?,NULL,'active',0,datetime('now'))",
                (target_candidate_id, assignment_id, namespace, variant),
            )
            conn2.execute(
                "INSERT INTO name_reservation(id, namespace, variant_no, candidate_id, "
                "canonical_name_key, created_at) VALUES(?,?,?,?,?,datetime('now'))",
                (str(uuid.uuid4()), namespace, variant, target_candidate_id,
                 _reservation_stem(stem, variant)),
            )
        else:
            row = conn2.execute(
                "SELECT state_version, current_revision_id, lifecycle FROM candidate WHERE id=?",
                (target_candidate_id,),
            ).fetchone()
            if row is None or row["lifecycle"] != "active":
                raise ValueError("STALE_REVISION")
            if expected_state_version is not None and int(row["state_version"]) != expected_state_version:
                raise ValueError("STALE_REVISION")
            if base_revision_id is not None and row["current_revision_id"] != base_revision_id:
                raise ValueError("STALE_REVISION")

        recipe_hash = canonical_hash({"version": "recipe_v1", "recipe": dict(recipe)})
        revision_id = str(uuid.uuid4())
        parent_revision_id = base_revision_id
        conn2.execute(
            "INSERT INTO revision(id, candidate_id, revision_no, parent_revision_id, track_id, "
            "start_frame, end_frame_exclusive, recipe_json, recipe_hash, origin, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,datetime('now'))",
            (
                revision_id,
                target_candidate_id,
                target_revision_no,
                parent_revision_id,
                track_id,
                start,
                end,
                _dumps(recipe),
                recipe_hash,
                origin,
            ),
        )

        art = rendering.persist_render_artifact(
            conn2,
            p,
            artifact_id=artifact_id,
            owner_type="revision",
            owner_id=revision_id,
            track_id=track_id,
            staging=persist_state["staging"],
            tech=persist_state["tech"],
            source=source_info,
        )

        for code, severity in rendering.render_qc(format_receipt["trace"]):
            conn2.execute(
                "INSERT INTO qc_result(id, revision_id, artifact_id, stage, profile_hash, "
                "engine_hash, severity, code, metrics_json, checked_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,datetime('now'))",
                (
                    str(uuid.uuid4()),
                    revision_id,
                    art["artifact_id"],
                    "render",
                    format_receipt["trace"]["recipe_hash"],
                    canonical_hash(format_receipt["tools"]),
                    severity,
                    code,
                    _dumps({"source": "render_trace"}),
                ),
            )

        proposal_id: Optional[str] = None
        if is_new_candidate:
            proposal_id = str(uuid.uuid4())
            conn2.execute(
                "INSERT INTO proposal(id, candidate_id, revision_id, base_revision_id, "
                "state, state_version, created_at) "
                "VALUES(?,?,?,?,? ,0,datetime('now'))",
                (proposal_id, target_candidate_id, revision_id, None, "pending"),
            )
            conn2.execute(
                "UPDATE candidate SET current_revision_id=?, state_version=state_version+1 "
                "WHERE id=?",
                (revision_id, target_candidate_id),
            )
        else:
            proposal_id = str(uuid.uuid4())
            base = base_revision_id
            conn2.execute(
                "INSERT INTO proposal(id, candidate_id, revision_id, base_revision_id, "
                "state, state_version, created_at) "
                "VALUES(?,?,?,?,'ready',0,datetime('now'))",
                (proposal_id, target_candidate_id, revision_id, base),
            )
            conn2.execute(
                "UPDATE candidate SET state_version=state_version+1 WHERE id=?",
                (target_candidate_id,),
            )

        cand = conn2.execute(
            "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
            "lifecycle, state_version FROM candidate WHERE id=?",
            (target_candidate_id,),
        ).fetchone()
        rev = conn2.execute(
            "SELECT id, track_id, start_frame, end_frame_exclusive FROM revision WHERE id=?",
            (revision_id,),
        ).fetchone()
        dto = _candidate_dto(conn2, cand, rev, artifact_id=artifact_id, proposal_id=proposal_id)
        result["dto"] = dto
        return {
            "candidate_id": dto["candidate_id"],
            "revision_id": dto["revision_id"],
            "proposal_id": dto["proposal_id"],
            "artifact_id": dto["artifact_id"],
            "state_version": dto["state_version"],
        }

    response = p.mutate("editor.commit", token, _strip_token(q), _apply)
    # Bei einem Replay wird ``_apply`` nicht aufgerufen, result bleibt leer.
    dto = result.get("dto")
    if dto is None:
        dto = _fresh_dto_after_replay(p, response)
    return dto


def _reservation_stem(stem: str, variant_no: int) -> str:
    # Reservierungsschluessel enthaelt Variante, damit Kollisionen pro
    # Kandidat sauber bleiben; ``preview_name`` ergaenzt Suffix noch einmal.
    return f"{stem}_v{variant_no:03d}"


def _fresh_dto_after_replay(p: Any, response: Mapping[str, Any]) -> dict[str, Any]:
    conn = p.db
    rev = conn.execute(
        "SELECT id, track_id, start_frame, end_frame_exclusive, candidate_id "
        "FROM revision WHERE id=?",
        (response["revision_id"],),
    ).fetchone()
    if rev is None:
        raise ValueError("REVISION_MISSING")
    cand = conn.execute(
        "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
        "lifecycle, state_version FROM candidate WHERE id=?",
        (response["candidate_id"],),
    ).fetchone()
    return _candidate_dto(conn, cand, rev, artifact_id=response.get("artifact_id"),
                          proposal_id=response.get("proposal_id"))


def _strip_token(q: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in q.items() if k != "mutation_token"}


def _format_suffix(recipe: Mapping[str, Any]) -> str:
    return "." + recipe["container"]


def _default_base_name(conn: Any, assignment_id: str) -> Optional[str]:
    """Fallback-Basisname, wenn der Nutzer kein ``base_name`` geliefert hat.

    Reihenfolge: ``request.base_name`` der zugeordneten Anfrage, sonst
    ``source_alias.observed_basename`` oder ``source.original_basename``.
    Werte werden ueber ``contracts.safe_token`` gesaeubert (Basisname ohne
    bekannte Medienendung). Ein Dateiname wie ``take..2.wav`` oder ``ドア.wav``
    ist eine gueltige Quelle und darf den Schnitt nicht scheitern lassen:
    unsichere Zeichen werden ersetzt; bleibt nichts Verwertbares uebrig, heisst
    der Clip ``clip_<Quell-ID>``.
    """
    row = conn.execute(
        "SELECT request_id, source_id, source_alias_id FROM assignment WHERE id=?",
        (assignment_id,),
    ).fetchone()
    if row is None:
        raise ValueError("ASSIGNMENT_NOT_FOUND")
    if row["request_id"]:
        req = conn.execute(
            "SELECT base_name FROM request WHERE id=?",
            (row["request_id"],),
        ).fetchone()
        if req is not None and isinstance(req["base_name"], str) and req["base_name"].strip():
            named = safe_token(req["base_name"])
            if named:
                return named
    if row["source_alias_id"]:
        alias = conn.execute(
            "SELECT observed_basename FROM source_alias WHERE id=?",
            (row["source_alias_id"],),
        ).fetchone()
        if alias is not None and isinstance(alias["observed_basename"], str) \
                and alias["observed_basename"].strip():
            named = safe_token(alias["observed_basename"])
            if named:
                return named
    src = conn.execute(
        "SELECT original_basename FROM source WHERE id=?",
        (row["source_id"],),
    ).fetchone()
    if src is not None and isinstance(src["original_basename"], str) \
            and src["original_basename"].strip():
        named = safe_token(src["original_basename"])
        if named:
            return named
    return "clip_" + str(row["source_id"]).replace("-", "")[:8]


def _namespace_for_assignment(conn: Any, assignment_id: str) -> str:
    row = conn.execute(
        "SELECT request_id FROM assignment WHERE id=?",
        (assignment_id,),
    ).fetchone()
    if row is None:
        raise ValueError("ASSIGNMENT_NOT_FOUND")
    if row["request_id"]:
        req = conn.execute(
            "SELECT project_id, external_key FROM request WHERE id=?",
            (row["request_id"],),
        ).fetchone()
        if req is None:
            raise ValueError("REQUEST_MISSING")
        return "req:" + req["project_id"] + ":" + req["external_key"]
    return "asg:" + assignment_id


# ---------------------------------------------------------------------------
# proposal.list
# ---------------------------------------------------------------------------

def list_proposals(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(q, Mapping):
        raise ValueError("BAD_QUERY")
    candidate_id = _require_uuid(q, "candidate_id")
    conn = p.db
    rows = conn.execute(
        "SELECT p.id, p.candidate_id, p.revision_id, p.base_revision_id, p.state, "
        "p.state_version, r.revision_no, r.start_frame, r.end_frame_exclusive, r.track_id, "
        "a.id AS artifact_id "
        "FROM proposal p JOIN revision r ON r.id=p.revision_id "
        "LEFT JOIN artifact a ON a.owner_type='revision' AND a.owner_id=r.id "
        "WHERE p.candidate_id=? ORDER BY r.revision_no DESC, p.created_at DESC",
        (candidate_id,),
    ).fetchall()
    cand = conn.execute(
        "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
        "lifecycle, state_version FROM candidate WHERE id=?",
        (candidate_id,),
    ).fetchone()
    if cand is None:
        raise ValueError("CANDIDATE_NOT_FOUND")
    out = []
    for row in rows:
        rev = conn.execute(
            "SELECT id, track_id, start_frame, end_frame_exclusive FROM revision WHERE id=?",
            (row["revision_id"],),
        ).fetchone()
        dto = _candidate_dto(conn, cand, rev, artifact_id=row["artifact_id"],
                             proposal_id=row["id"])
        dto["proposal_state"] = row["state"]
        dto["revision_no"] = int(row["revision_no"])
        dto["base_revision_id"] = row["base_revision_id"]
        dto["is_current"] = (cand["current_revision_id"] == row["revision_id"])
        out.append(dto)
    return {
        "candidate_id": candidate_id,
        "current_revision_id": cand["current_revision_id"],
        "state_version": int(cand["state_version"]),
        "proposals": out,
    }


# ---------------------------------------------------------------------------
# proposal.adopt
# ---------------------------------------------------------------------------

def adopt_proposal(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(q, Mapping):
        raise ValueError("BAD_QUERY")
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    proposal_id = _require_uuid(q, "proposal_id")
    expected_state_version = _require_int(q, "expected_state_version", minimum=0)
    decision = q.get("decision")
    if decision is not None and decision not in ("accepted", "rejected", "deferred"):
        raise ValueError("BAD_DECISION")
    ack = q.get("ack", [])
    if not isinstance(ack, list) or any(not isinstance(x, str) for x in ack):
        raise ValueError("BAD_ACK")
    accept_warnings = sorted(set(ack))

    result: dict[str, Any] = {}
    def _apply() -> Mapping[str, Any]:
        conn = p.db
        prop = conn.execute(
            "SELECT id, candidate_id, revision_id, base_revision_id, state, state_version "
            "FROM proposal WHERE id=?",
            (proposal_id,),
        ).fetchone()
        if prop is None:
            raise ValueError("PROPOSAL_NOT_FOUND")
        if prop["state"] not in ("pending", "ready"):
            raise ValueError("PROPOSAL_STATE")
        cand = conn.execute(
            "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
            "lifecycle, state_version FROM candidate WHERE id=?",
            (prop["candidate_id"],),
        ).fetchone()
        if cand is None:
            raise ValueError("CANDIDATE_NOT_FOUND")
        if cand["lifecycle"] != "active":
            raise ValueError("CANDIDATE_RETIRED")
        if int(cand["state_version"]) != expected_state_version:
            raise ValueError("STALE_REVISION")
        if prop["base_revision_id"] and cand["current_revision_id"] != prop["base_revision_id"]:
            raise ValueError("STALE_REVISION")

        rev = conn.execute(
            "SELECT id, revision_no, track_id, start_frame, end_frame_exclusive FROM revision WHERE id=?",
            (prop["revision_id"],),
        ).fetchone()
        if rev is None:
            raise ValueError("REVISION_MISSING")

        # Render-/QC-Pruefung fuer die Proposal-Revision.
        art = conn.execute(
            "SELECT id FROM artifact WHERE owner_type='revision' AND owner_id=? AND state='published'",
            (prop["revision_id"],),
        ).fetchone()
        if art is None:
            raise ValueError("RENDER_MISSING")
        hard = conn.execute(
            "SELECT code FROM qc_result WHERE revision_id=? AND severity='hard'",
            (prop["revision_id"],),
        ).fetchall()
        if hard:
            raise ValueError("QC_HARD_BLOCK")
        review_codes = {row["code"] for row in conn.execute(
            "SELECT code FROM qc_result WHERE revision_id=? AND severity='review'",
            (prop["revision_id"],),
        ).fetchall()}
        missing = sorted(review_codes - set(accept_warnings))
        if decision == "accepted" and missing:
            raise ValueError("ACK_REQUIRED")

        conn.execute(
            "UPDATE candidate SET current_revision_id=?, state_version=state_version+1 WHERE id=?",
            (prop["revision_id"], prop["candidate_id"]),
        )
        conn.execute(
            "UPDATE proposal SET state='adopted', state_version=state_version+1 WHERE id=?",
            (proposal_id,),
        )
        # Konkurrierende Proposals des gleichen Kandidaten -> stale.
        conn.execute(
            "UPDATE proposal SET state='stale', state_version=state_version+1 "
            "WHERE candidate_id=? AND id<>? AND state IN ('pending','ready')",
            (prop["candidate_id"], proposal_id),
        )

        decision_id: Optional[str] = None
        if decision is not None:
            decision_no = conn.execute(
                "SELECT COALESCE(MAX(decision_no),0)+1 AS n FROM review_decision WHERE candidate_id=?",
                (prop["candidate_id"],),
            ).fetchone()["n"]
            decision_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO review_decision(id, candidate_id, revision_id, decision_no, "
                "decision, acknowledged_warning_ids_json, created_at) "
                "VALUES(?,?,?,?,?,?,datetime('now'))",
                (
                    decision_id,
                    prop["candidate_id"],
                    prop["revision_id"],
                    int(decision_no),
                    decision,
                    _dumps(accept_warnings),
                ),
            )

        cand2 = conn.execute(
            "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
            "lifecycle, state_version FROM candidate WHERE id=?",
            (prop["candidate_id"],),
        ).fetchone()
        dto = _candidate_dto(conn, cand2, rev, artifact_id=art["id"], proposal_id=proposal_id)
        result["dto"] = dto
        result["decision_id"] = decision_id
        return {
            "candidate_id": dto["candidate_id"],
            "revision_id": dto["revision_id"],
            "proposal_id": proposal_id,
            "artifact_id": dto["artifact_id"],
            "state_version": dto["state_version"],
            "decision_id": decision_id,
        }

    response = p.mutate("proposal.adopt", token, _strip_token(q), _apply)
    dto = result.get("dto") or _fresh_dto_after_replay(p, response)
    if result.get("decision_id") is not None:
        dto["decision_id"] = result["decision_id"]
    return dto


# ---------------------------------------------------------------------------
# proposal.dismiss
# ---------------------------------------------------------------------------

def dismiss_proposal(p: Any, q: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(q, Mapping):
        raise ValueError("BAD_QUERY")
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    proposal_id = _require_uuid(q, "proposal_id")
    expected_state_version = _require_int(q, "expected_state_version", minimum=0)
    result: dict[str, Any] = {}

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        prop = conn.execute(
            "SELECT id, candidate_id, revision_id, state FROM proposal WHERE id=?",
            (proposal_id,),
        ).fetchone()
        if prop is None:
            raise ValueError("PROPOSAL_NOT_FOUND")
        if prop["state"] not in ("pending", "ready"):
            raise ValueError("PROPOSAL_STATE")
        cand = conn.execute(
            "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
            "lifecycle, state_version FROM candidate WHERE id=?",
            (prop["candidate_id"],),
        ).fetchone()
        if cand is None:
            raise ValueError("CANDIDATE_NOT_FOUND")
        if int(cand["state_version"]) != expected_state_version:
            raise ValueError("STALE_REVISION")
        conn.execute(
            "UPDATE proposal SET state='dismissed', state_version=state_version+1 WHERE id=?",
            (proposal_id,),
        )
        conn.execute(
            "UPDATE candidate SET state_version=state_version+1 WHERE id=?",
            (prop["candidate_id"],),
        )
        rev = conn.execute(
            "SELECT id, track_id, start_frame, end_frame_exclusive FROM revision WHERE id=?",
            (prop["revision_id"],),
        ).fetchone()
        if rev is None:
            raise ValueError("REVISION_MISSING")
        art = conn.execute(
            "SELECT id FROM artifact WHERE owner_type='revision' AND owner_id=? "
            "ORDER BY rowid LIMIT 1",
            (prop["revision_id"],),
        ).fetchone()
        artifact_id = art["id"] if art is not None else None
        cand2 = conn.execute(
            "SELECT id, assignment_id, name_namespace, variant_no, current_revision_id, "
            "lifecycle, state_version FROM candidate WHERE id=?",
            (prop["candidate_id"],),
        ).fetchone()
        dto = _candidate_dto(conn, cand2, rev, artifact_id=artifact_id,
                             proposal_id=proposal_id)
        result["dto"] = dto
        return {
            "candidate_id": dto["candidate_id"],
            "revision_id": dto["revision_id"],
            "proposal_id": proposal_id,
            "artifact_id": artifact_id,
            "state_version": dto["state_version"],
        }

    response = p.mutate("proposal.dismiss", token, _strip_token(q), _apply)
    dto = result.get("dto") or _fresh_dto_after_replay(p, response)
    if dto.get("artifact_id") is None:
        art = p.db.execute(
            "SELECT id FROM artifact WHERE owner_type='revision' AND owner_id=? "
            "ORDER BY rowid LIMIT 1",
            (dto["revision_id"],),
        ).fetchone()
        if art is not None:
            dto["artifact_id"] = art["id"]
    return dto


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

def handle(p: Any, tools: Mapping[str, str], method: str, q: Mapping[str, Any]) -> dict[str, Any]:
    if method == "editor.commit":
        return cut(p, tools, q)
    if method == "proposal.list":
        return list_proposals(p, q)
    if method == "proposal.adopt":
        return adopt_proposal(p, q)
    if method == "proposal.dismiss":
        return dismiss_proposal(p, q)
    raise ValueError("UNKNOWN_METHOD")


__all__ = ["METHODS", "handle", "cut", "list_proposals",
           "adopt_proposal", "dismiss_proposal"]
