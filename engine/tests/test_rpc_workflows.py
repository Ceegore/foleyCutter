"""RPC-Workflow-Tests gegen den echten Controller-Subprozess (stdio JSONL).

Nutzt dieselbe ``workdir``/``media``-Fixture wie ``test_rpc_product`` (realer
Controller, reales Projekt, echter Impuls-MKV). Keine Mocks, keine Patches am
Produkt. Jeder Test debuggbar ueber den vollstaendigen RPC-Antworterahmen.
"""

from __future__ import annotations

import hashlib
import json
import uuid

import pytest

from test_rpc_product import RATE, ControllerProcess, _load_tools  # noqa: F401
from test_rpc_product import _make_mkv, _prepare_mkv, media, workdir  # noqa: F401


def _parse_and_commit(ctl: ControllerProcess, doc: str, token: str) -> tuple[dict, dict]:
    parse = ctl.ok("request.parse", {"json": doc})
    commit = ctl.ok("request.commit", {
        "json": doc,
        "expected_catalog_hash": parse["catalog_hash"],
        "mutation_token": token,
    })
    return parse, commit


def _commit_cut(ctl: ControllerProcess, track: dict, start: int, end: int,
                mode: str) -> dict:
    return ctl.ok("editor.commit", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "start_frame": start, "end_frame_exclusive": end,
        "base_name": "Impuls", "mode": mode, "prefix": None,
        "mutation_token": "cut-" + uuid.uuid4().hex,
    })


def test_request_catalog_commit_idempotent_and_replay_across_reopen(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "WF"})
    doc = json.dumps({"schema_version": 1, "requests": [
        {"id": "PK-DOOR", "filename": "wooden_door_close.wav", "expected_count": 2},
        {"id": "PK-WIND", "filename": "wind_loop.wav"},
    ]})
    token = "req-" + uuid.uuid4().hex
    parse, commit = _parse_and_commit(ctl, doc, token)
    assert len(parse["rows"]) == 2
    assert {c["external_key"] for c in commit["changed"]} == {"PK-DOOR", "PK-WIND"}
    assert all(c["revision"] == 1 and c["changed"] for c in commit["changed"])

    listing = ctl.ok("request.list", {"limit": 10, "offset": 0})
    assert listing["total"] == 2
    assert listing["catalog_hash"] == commit["catalog_hash"]
    assert parse["catalog_hash"] != listing["catalog_hash"]
    door = next(i for i in listing["items"] if i["external_key"] == "PK-DOOR")
    assert door["expected_count"] == 2 and door["missing"] == 2
    assert door["surplus"] == 0

    # Fehlende Warnungs-Bestaetigung bei Warnungen wird abgelehnt.
    warn_doc = json.dumps({"schema_version": 1, "requests": [
        {"id": "PK-W", "filename": "w.wav", "unknown_field": 1},
    ]})
    warn_parse = ctl.ok("request.parse", {"json": warn_doc})
    assert warn_parse["warnings"]
    bad = ctl.request("request.commit", {
        "json": warn_doc, "expected_catalog_hash": warn_parse["catalog_hash"],
        "mutation_token": "warn-" + uuid.uuid4().hex,
    })
    assert bad["error"]["code"] == "IMPORT_WARNINGS_REQUIRE_CONFIRMATION"

    # Schliessen und Oeffnen -> derselbe Token liefert dasselbe Receipt (Replay).
    closed = ctl.ok("project.close", {})
    assert closed["closed"] is True
    reopened = ctl.ok("project.open", {"root": str(workdir["project"])})
    assert reopened["project_id"] == closed["project_id"]

    replay = ctl.ok("request.commit", {
        "json": doc, "expected_catalog_hash": parse["catalog_hash"],
        "mutation_token": token,
    })
    assert replay == commit

    # Derselbe Token mit anderem Payload -> conflict, keine Aenderung.
    other_doc = json.dumps({"schema_version": 1, "requests": [
        {"id": "PK-DOOR", "filename": "wooden_door_close.wav", "expected_count": 5},
    ]})
    other_parse = ctl.ok("request.parse", {"json": other_doc})
    conflict = ctl.request("request.commit", {
        "json": other_doc, "expected_catalog_hash": other_parse["catalog_hash"],
        "mutation_token": token,
    })
    err = conflict.get("error") or {}
    assert err.get("code") == "RECEIPT_CONFLICT"
    after = ctl.ok("request.list", {"limit": 10, "offset": 0})
    assert after["catalog_hash"] == commit["catalog_hash"]

    # Echter zwischenzeitlicher Erfolg: neuer Auftrag aendert den Katalog.
    other_commit = ctl.ok("request.commit", {
        "json": other_doc, "expected_catalog_hash": other_parse["catalog_hash"],
        "mutation_token": "other-" + uuid.uuid4().hex,
    })
    assert other_commit["changed"][0]["changed"] is True
    assert other_commit["changed"][0]["revision"] == 2
    changed_listing = ctl.ok("request.list", {"limit": 10, "offset": 0})
    assert changed_listing["catalog_hash"] == other_commit["catalog_hash"]

    # Veraltete Preview (andere Eingabe, frischer Token) -> stale, keine
    # Aenderung am Katalog.
    stale = ctl.request("request.commit", {
        "json": doc, "expected_catalog_hash": parse["catalog_hash"],
        "mutation_token": "stale-" + uuid.uuid4().hex,
    })
    assert stale["error"]["code"] == "STALE_REQUEST_CATALOG"
    assert ctl.ok("request.list", {"limit": 10, "offset": 0})["catalog_hash"] == (
        other_commit["catalog_hash"])


def test_settings_roundtrip_and_keymap_conflicts(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "WF"})
    before = ctl.ok("settings.get", {"scope": "app"})
    assert before["values"] == {}

    token = "set-" + uuid.uuid4().hex
    entries = [{"key": "audio.preview_gain", "value": "-3.0"},
               {"key": "ui.theme", "value": "dunkel"}]
    set_out = ctl.ok("settings.set", {
        "scope": "app", "entries": entries, "mutation_token": token,
    })
    assert set_out["scope"] == "app"
    assert set_out["updated"] == ["audio.preview_gain", "ui.theme"]

    got = ctl.ok("settings.get", {"scope": "app", "keys": ["ui.theme"]})
    assert got["values"] == {"ui.theme": "dunkel"}

    # Replay mit gleichem Token -> identisches Ergebnis; anderer Payload -> conflict.
    again = ctl.ok("settings.set", {
        "scope": "app", "entries": entries, "mutation_token": token,
    })
    assert again == set_out
    conflict = ctl.request("settings.set", {
        "scope": "app",
        "entries": [{"key": "ui.theme", "value": "hell"}],
        "mutation_token": token,
    })
    assert "error" in conflict
    assert ctl.ok("settings.get", {"scope": "app", "keys": ["ui.theme"]})["values"] == {
        "ui.theme": "dunkel"}

    # Keymap: Konflikt zwischen ueberlappenden Kontexten (global vs review).
    ok_bindings = [
        {"context": "review", "code": "KeyA", "modifiers": [], "action": "accept"},
        {"context": "review", "code": "KeyD", "modifiers": [], "action": "reject"},
        {"context": "editor", "code": "KeyA", "modifiers": [], "action": "accept"},
    ]
    valid = ctl.ok("keymap.validate", {"bindings": ok_bindings})
    assert valid["valid"] is True and valid["code"] is None
    assert valid["bindings"][0]["key"] == "KeyA"

    clash = ctl.ok("keymap.validate", {"bindings": [
        {"context": "global", "code": "Space", "modifiers": [], "action": "play_pause"},
        {"context": "review", "code": "Space", "modifiers": [], "action": "stop"},
    ]})
    assert clash["valid"] is False and clash["code"] == "SHORTCUT_CONFLICT"

    reserved = ctl.ok("keymap.validate", {"bindings": [
        {"context": "global", "code": "KeyS", "modifiers": ["Ctrl"], "action": "close"},
    ]})
    assert reserved["valid"] is False and reserved["code"] == "RESERVED_SHORTCUT"

    # Fehlgeschlagene Validierung aendert nichts.
    assert ctl.ok("settings.get", {"scope": "app", "keys": ["ui.theme"]})["values"] == {
        "ui.theme": "dunkel"}


def test_separator_gate_and_calibration_review_first(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "WF"})

    status = ctl.ok("separator.status", {})
    assert status["feature"] == "source_separation"
    assert status["available"] is False
    assert status["state"] == "not_available"
    assert status["registry_entries"] == []
    assert status["reason"] == "NO_APPROVED_MODEL_REGISTRY_ENTRY"

    cal = ctl.ok("calibration.status", {})
    assert cal["state"] == "not_available"
    assert cal["review_first"] is True
    assert cal["auto_export"] is False
    assert cal["certificate"] is None
    assert cal["reason"] == "NO_CALIBRATION_EVIDENCE"

    # Unbekannter Profilhash -> dieselbe fail-closed Antwort, nie Auto-Export.
    h = hashlib.sha256(b"unbekannt").hexdigest()
    cal2 = ctl.ok("calibration.status", {"profile_hash": h})
    assert cal2["auto_export"] is False and cal2["review_first"] is True

    # Falsch geformter Hash wird als Parameterfehler abgewiesen.
    bad = ctl.request("calibration.status", {"profile_hash": "nicht-hex"})
    assert bad["error"]["code"] == "BAD_PARAMS"


def test_import_editor_draft_reset_commit_proposal_dismiss(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    media = workdir["media"]
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "WF"})
    imp = ctl.ok("import.commit", {
        "paths": [str(media)], "copy_mode": "copy", "recurse": False,
        "mutation_token": "imp-" + uuid.uuid4().hex,
    })
    assert not imp["errors"], imp
    track = imp["items"][0]
    start, end = int(RATE * 0.05), int(RATE * 0.35)

    # Draft speichern und zuruecklesen (eigenes Draft-Scope, Version 1).
    draft = ctl.ok("editor.save_draft", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "start_frame": start, "end_frame_exclusive": end,
        "expected_state_version": 0, "mutation_token": "dr-" + uuid.uuid4().hex,
    })
    assert draft["start_frame"] == start and draft["state_version"] == 1
    got = ctl.ok("editor.get_draft", {"assignment_id": track["assignment_id"]})
    assert got["draft"] is not None and got["draft"]["draft_id"] == draft["draft_id"]

    # Veraltete Version -> Konflikt, kein stilles Ueberschreiben.
    stale = ctl.request("editor.save_draft", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "start_frame": start, "end_frame_exclusive": end,
        "expected_state_version": 0, "mutation_token": "dr2-" + uuid.uuid4().hex,
    })
    assert stale["error"]["code"] == "STALE_STATE_VERSION"

    reset = ctl.ok("editor.reset", {
        "assignment_id": track["assignment_id"], "expected_state_version": 1,
        "mutation_token": "rst-" + uuid.uuid4().hex,
    })
    assert reset["draft_id"] == draft["draft_id"] and reset["deleted"] is True
    assert ctl.ok("editor.get_draft", {"assignment_id": track["assignment_id"]})["draft"] is None

    # Neuer Kandidat entsteht aus editor.commit (erste Revision wird aktiv).
    dto = _commit_cut(ctl, track, start, end, "new")
    assert dto["candidate_id"] and dto["revision_id"] and dto["artifact_id"]
    assert dto["decision"] == "unreviewed"

    # Zweite Revision als Proposal; aktive Revision bleibt unveraendert.
    prop = ctl.ok("editor.commit", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "candidate_id": dto["candidate_id"], "base_revision_id": dto["revision_id"],
        "expected_state_version": dto["state_version"], "mode": "existing",
        "start_frame": start, "end_frame_exclusive": int(RATE * 0.20),
        "mutation_token": "cut2-" + uuid.uuid4().hex,
    })
    assert prop["revision_id"] != dto["revision_id"]
    assert prop["decision"] == "unreviewed"  # keine geerbte Annahme
    proposals = ctl.ok("proposal.list", {"candidate_id": dto["candidate_id"]})
    assert proposals["current_revision_id"] == dto["revision_id"]
    assert any(p["proposal_id"] == prop["proposal_id"] for p in proposals["proposals"])

    # Stale-Base wird bei Adoption abgelehnt.
    stale_adopt = ctl.request("proposal.adopt", {
        "proposal_id": prop["proposal_id"], "expected_state_version": 10 ** 6,
        "mutation_token": "adopt-stale-" + uuid.uuid4().hex,
    })
    assert stale_adopt["error"]["code"] == "STALE_REVISION"
    assert ctl.ok("proposal.list", {"candidate_id": dto["candidate_id"]})[
        "current_revision_id"] == dto["revision_id"]

    # Dismiss aendert den aktiven Stand nicht.
    dismissed = ctl.ok("proposal.dismiss", {
        "proposal_id": prop["proposal_id"], "expected_state_version": prop["state_version"],
        "mutation_token": "dism-" + uuid.uuid4().hex,
    })
    assert dismissed["candidate_id"] == dto["candidate_id"]
    after = ctl.ok("proposal.list", {"candidate_id": dto["candidate_id"]})
    assert after["current_revision_id"] == dto["revision_id"]
    dismissed_row = next(p for p in after["proposals"] if p["proposal_id"] == prop["proposal_id"])
    assert dismissed_row["proposal_state"] == "dismissed"


def test_proposal_adopt_switches_current_revision(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    media = workdir["media"]
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "WF"})
    imp = ctl.ok("import.commit", {
        "paths": [str(media)], "copy_mode": "copy", "recurse": False,
        "mutation_token": "imp-" + uuid.uuid4().hex,
    })
    track = imp["items"][0]
    start, end = int(RATE * 0.05), int(RATE * 0.35)
    dto = _commit_cut(ctl, track, start, end, "new")
    prop = ctl.ok("editor.commit", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "candidate_id": dto["candidate_id"], "base_revision_id": dto["revision_id"],
        "expected_state_version": dto["state_version"], "mode": "existing",
        "start_frame": int(RATE * 0.05), "end_frame_exclusive": int(RATE * 0.25),
        "mutation_token": "cut2-" + uuid.uuid4().hex,
    })
    listing = ctl.ok("proposal.list", {"candidate_id": dto["candidate_id"]})
    adopted = ctl.ok("proposal.adopt", {
        "proposal_id": prop["proposal_id"],
        "expected_state_version": listing["state_version"],
        "mutation_token": "adopt-" + uuid.uuid4().hex,
    })
    assert adopted["candidate_id"] == dto["candidate_id"]
    assert adopted["revision_id"] == prop["revision_id"]
    # Auch bei einer neuen Revision bleibt der reservierte Name ohne doppelten
    # Variantensuffix erhalten.
    assert adopted["name"] == dto["name"]
    after = ctl.ok("proposal.list", {"candidate_id": dto["candidate_id"]})
    assert after["current_revision_id"] == prop["revision_id"]
    assert after["state_version"] == adopted["state_version"]

    # Zweiter Vorschlag mit expliziter Entscheidung ("Übernehmen & akzeptieren").
    # Die Antwort enthält decision_id und muss weiterhin das Kandidaten-DTO
    # erfüllen.
    current = ctl.ok("candidates.detail", {"candidate_id": dto["candidate_id"]})
    prop2 = ctl.ok("editor.commit", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "candidate_id": current["candidate_id"], "base_revision_id": current["revision_id"],
        "expected_state_version": current["state_version"], "mode": "existing",
        "start_frame": int(RATE * 0.06), "end_frame_exclusive": int(RATE * 0.20),
        "mutation_token": "cut3-" + uuid.uuid4().hex,
    })
    listing2 = ctl.ok("proposal.list", {"candidate_id": dto["candidate_id"]})
    prop2_dto = next(p for p in listing2["proposals"]
                     if p["proposal_id"] == prop2["proposal_id"])
    adopted2 = ctl.ok("proposal.adopt", {
        "proposal_id": prop2["proposal_id"],
        "expected_state_version": listing2["state_version"],
        "decision": "accepted",
        "ack": sorted(prop2_dto["warnings"]),
        "mutation_token": "adopt2-" + uuid.uuid4().hex,
    })
    assert adopted2["candidate_id"] == dto["candidate_id"]
    assert adopted2["decision"] == "accepted"
    assert isinstance(adopted2.get("decision_id"), str)
    after2 = ctl.ok("proposal.list", {"candidate_id": dto["candidate_id"]})
    assert after2["state_version"] == adopted2["state_version"]


def test_bulk_review_on_two_rendered_candidates_and_undo(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    media = workdir["media"]
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "WF"})
    imp = ctl.ok("import.commit", {
        "paths": [str(media)], "copy_mode": "copy", "recurse": False,
        "mutation_token": "imp-" + uuid.uuid4().hex,
    })
    track = imp["items"][0]
    a = _commit_cut(ctl, track, int(RATE * 0.05), int(RATE * 0.20), "new")
    b = _commit_cut(ctl, track, int(RATE * 0.35), int(RATE * 0.60), "new")
    assert a["candidate_id"] != b["candidate_id"]

    items = []
    for d in (a, b):
        info = ctl.ok("candidates.detail", {"candidate_id": d["candidate_id"]})
        items.append({
            "candidate_id": d["candidate_id"], "revision_id": d["revision_id"],
            "expected_state_version": info["state_version"],
            "decision": "accepted", "ack": sorted(info["warnings"]),
        })
    bulk = ctl.ok("review.bulk", {
        "kind": "review.bulk", "items": items,
        "mutation_token": "bulk-" + uuid.uuid4().hex,
    })
    assert bulk["counts"] == {"applied": 2, "skipped": 0, "conflict": 0, "total": 2}
    assert bulk["action_id"] and len(bulk["applied_ids"]) == 2

    for d in (a, b):
        det = ctl.ok("candidates.detail", {"candidate_id": d["candidate_id"]})
        assert det["decision"] == "accepted"

    # Einzelnes Undo der ersten Entscheidung aendert nur diesen Kandidaten.
    det_a = ctl.ok("candidates.detail", {"candidate_id": a["candidate_id"]})
    undo = ctl.ok("review.undo", {
        "action_id": bulk["action_id"], "candidate_id": a["candidate_id"],
        "expected_state_version": det_a["state_version"],
        "mutation_token": "undo-" + uuid.uuid4().hex,
    })
    assert undo["decision"] == "undone"
    assert undo["previous_decision"] == "accepted"
    det_a2 = ctl.ok("candidates.detail", {"candidate_id": a["candidate_id"]})
    assert det_a2["decision"] == "unreviewed"
    det_b2 = ctl.ok("candidates.detail", {"candidate_id": b["candidate_id"]})
    assert det_b2["decision"] == "accepted"

    # Wiederholte Review-Runde: Bulk auf einen zuvor per Undo
    # zurueckgenommenen Kandidaten. Die Undo-Antwort muss den Vorzustand als
    # gueltiges RPC-Enum (unreviewed, nicht undone) ausweisen.
    det_a_before = ctl.ok("candidates.detail", {"candidate_id": a["candidate_id"]})
    bulk2 = ctl.ok("review.bulk", {
        "kind": "review.bulk", "items": [{
            "candidate_id": a["candidate_id"], "revision_id": a["revision_id"],
            "expected_state_version": det_a_before["state_version"],
            "decision": "rejected",
        }],
        "mutation_token": "bulk2-" + uuid.uuid4().hex,
    })
    det_a_after = ctl.ok("candidates.detail", {"candidate_id": a["candidate_id"]})
    undo_round2 = ctl.ok("review.undo", {
        "action_id": bulk2["action_id"], "candidate_id": a["candidate_id"],
        "expected_state_version": det_a_after["state_version"],
        "mutation_token": "undo-round2-" + uuid.uuid4().hex,
    })
    assert undo_round2["previous_decision"] == "rejected"
    assert undo_round2["prior_before_decision"] == "unreviewed"

    # Zweites Undo mit alter Version -> CAS-Konflikt, kein Doppel-Undo.
    again = ctl.request("review.undo", {
        "action_id": bulk["action_id"], "candidate_id": a["candidate_id"],
        "expected_state_version": det_a["state_version"],
        "mutation_token": "undo2-" + uuid.uuid4().hex,
    })
    assert "error" in again
    assert again["error"]["code"] in (
        "STALE_STATE_VERSION", "STALE_REVISION", "ACTION_NOT_FOR_CANDIDATE",
        "STATE_VERSION_CONFLICT")
    audit = ctl.ok("review.action", {"action_id": bulk["action_id"], "limit": 200})
    assert audit["total"] == 2 and audit["kind"] == "review.bulk"

    # Harte Ablehnung: unbekannte Kand-ID -> stabiler Fehlercode.
    unknown = ctl.request("review.undo", {
        "action_id": bulk["action_id"], "candidate_id": str(uuid.uuid4()),
        "expected_state_version": 0, "mutation_token": "undo3-" + uuid.uuid4().hex,
    })
    assert unknown["error"]["code"] in ("ACTION_NOT_FOR_CANDIDATE", "UNKNOWN_CANDIDATE")

    # B42: "deferred" ist ein gueltiger Revisionsstatus. candidates.detail
    # validiert revisions[].decision gegen das RPC-Enum und muss auch nach
    # einem Zurueckstellen erfolgreich antworten (die UI nutzt den Aufruf u. a.
    # vor review.undo).
    det_b_now = ctl.ok("candidates.detail", {"candidate_id": b["candidate_id"]})
    deferred = ctl.ok("review.set", {
        "candidate_id": b["candidate_id"], "revision_id": b["revision_id"],
        "expected_state_version": det_b_now["state_version"],
        "decision": "deferred", "ack": sorted(det_b_now["warnings"]),
        "mutation_token": "defer-" + uuid.uuid4().hex,
    })
    assert deferred["decision"] == "deferred"
    det_b_deferred = ctl.ok("candidates.detail", {"candidate_id": b["candidate_id"]})
    assert det_b_deferred["decision"] == "deferred"
    assert any(r["decision"] == "deferred" for r in det_b_deferred["revisions"])


def test_editor_commit_rejects_invalid_bounds(workdir: dict) -> None:
    ctl: ControllerProcess = workdir["ctl"]
    media = workdir["media"]
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "WF"})
    imp = ctl.ok("import.commit", {
        "paths": [str(media)], "copy_mode": "copy", "recurse": False,
        "mutation_token": "imp-" + uuid.uuid4().hex,
    })
    track = imp["items"][0]
    for start, end in ((100, 100), (200, 100)):
        bad = ctl.request("editor.commit", {
            "assignment_id": track["assignment_id"], "track_id": track["track_id"],
            "start_frame": start, "end_frame_exclusive": end,
            "base_name": "Impuls", "mode": "new", "prefix": None,
            "mutation_token": "bad-" + uuid.uuid4().hex,
        })
        assert "error" in bad, (start, end)
    over = ctl.request("editor.commit", {
        "assignment_id": track["assignment_id"], "track_id": track["track_id"],
        "start_frame": 0, "end_frame_exclusive": track["frames"] + 1,
        "base_name": "Impuls", "mode": "new", "prefix": None,
        "mutation_token": "over-" + uuid.uuid4().hex,
    })
    assert over["error"]["code"] in ("INVALID_BOUNDS", "BAD_PARAMS")
    assert ctl.ok("tracks.list", {"limit": 10, "offset": 0})["items"]
