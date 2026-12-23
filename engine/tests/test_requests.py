"""Unit-Tests fuer den Request-/Mapping-/Naming-Dienst (P2b/P2c).

Deckt Positiv- und Negativpfade ab: strikter JSON, TXT-Parser, AST-Wrapping,
Revisions-Idempotenz, CAS bei Katalog, Mapping-Prioritaeten, Bulk-Rollback,
Namens-Preview/Apply mit CAS und Artefakt-Lock. Reale SQLite-Datei.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path

from foley_engine import requests as req
from foley_engine import store as _store


# ---------------------------------------------------------------------------
# Fixtures: DB + minimale Stammfelder ohne echtes Media
# ---------------------------------------------------------------------------

def _bootstrap_project(tmp: Path) -> _store.Project:
    root = tmp / "proj"
    root.mkdir()
    p = _store.Project.create(root, name="req-test")
    _ensure_request_columns(p)
    return p


def _ensure_request_columns(p: _store.Project) -> None:
    # Spalten werden nun durch die additive Migration im Store angelegt;
    # der Aufruf bleibt als No-op-Vertrag fuer bestehende Tests.
    return None


def _seed_source(p: _store.Project, sha: str, basename: str,
                 order: int = 0) -> tuple[str, str, str]:
    sid = str(uuid.uuid4())
    aid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO source(id, project_id, sha256, original_basename, mode, "
        "local_ref, size_bytes, import_order, status, probe_json, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,datetime('now'))",
        (sid, p.id, sha, basename, "copy", "sources/" + sid + "/original.wav",
         1024, order, "copied", None),
    )
    p.db.execute(
        "INSERT INTO source_alias(id, source_id, observed_basename, "
        "authorized_local_ref, alias_key, import_order, created_at) "
        "VALUES(?,?,?,?,?,?,datetime('now'))",
        (aid, sid, basename, None, basename.casefold(), order),
    )
    return sid, aid, sha


def _seed_assignment(p: _store.Project, sid: str, aid: str,
                     order: int = 0) -> str:
    asg = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO assignment(id, project_id, source_id, source_alias_id, "
        "request_id, stream_index, logical_key, override_json, order_index, "
        "state_version, exception_code, created_at) "
        "VALUES(?,?,?,?,NULL,0,?,NULL,?,0,NULL,datetime('now'))",
        (asg, p.id, sid, aid, "src:" + sid + ":0:" + aid, order),
    )
    return asg


def _sha(seed: int) -> str:
    import hashlib
    return hashlib.sha256(str(seed).encode()).hexdigest()


def _code(exc: Exception) -> str:
    """Stabiler Fehlercode; der Text daneben ist fuer Menschen."""
    return getattr(exc, "code", None) or str(exc)


def _valid_doc(rows: list[dict]) -> str:
    return json.dumps({"schema_version": 1, "requests": rows})


class RequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.p = _bootstrap_project(self.tmp)
        self.tools: dict[str, str] = {}

    def tearDown(self) -> None:
        try:
            self.p.close()
        finally:
            self._tmp.cleanup()

    # -- Parser ----------------------------------------------------------

    def test_parse_structured_file_name_wins(self) -> None:
        doc = _valid_doc([{
            "id": "PK-SFX-001",
            "filename": "wooden_door_close.wav",
            "expected_count": 5,
            "prompt": "Filename: door.wav",
        }])
        out = req.handle(self.p, self.tools, "request.parse", {"json": doc})
        self.assertEqual(out["source"], "json")
        row = out["rows"][0]
        self.assertEqual(row["external_key"], "PK-SFX-001")
        self.assertEqual(row["expected_count"], 5)
        # Mastervertrag: bekannte Medienendung exakt entfernen (Stamm),
        # daher "wooden_door_close" statt "wooden_door_close_wav".
        self.assertEqual(row["base_name"], "wooden_door_close")
        self.assertTrue(any("STRUCTURED_NAME_OVERRIDES_HINT" == w
                            for w in out["warnings"]))

    def test_parse_rejects_zero_expected_count(self) -> None:
        doc = _valid_doc([{"id": "X1", "filename": "x.wav",
                            "expected_count": 0}])
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "request.parse", {"json": doc})
        self.assertEqual(_code(ctx.exception), "BAD_EXPECTED_COUNT")

    def test_parse_rejects_traversal(self) -> None:
        doc = _valid_doc([{"id": "X1", "filename": "../hit.wav"}])
        with self.assertRaises(ValueError):
            req.handle(self.p, self.tools, "request.parse", {"json": doc})

    def test_parse_rejects_windows_reserved(self) -> None:
        doc = _valid_doc([{"id": "X1", "filename": "CON.wav"}])
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "request.parse", {"json": doc})
        self.assertEqual(_code(ctx.exception), "UNSAFE_NAME")

    def test_parse_txt_single_request(self) -> None:
        raw = "ID: PK-1\nDateiname: `Tür schließen.wav`\nSoll: 3\n"
        out = req.handle(self.p, self.tools, "request.parse", {"json": raw})
        self.assertEqual(out["source"], "txt")
        self.assertEqual(out["rows"][0]["expected_count"], 3)

    def test_parse_rejects_prompt_without_filename(self) -> None:
        doc = _valid_doc([{"id": "X1"}])
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "request.parse", {"json": doc})
        self.assertEqual(_code(ctx.exception), "NAME_REQUIRED")

    def test_parse_ast_wrapped_requests(self) -> None:
        ast = {"kind": "requests", "warnings": ["TABLE_OK"],
               "document": {"schema_version": 1, "requests": [
                   {"id": "PK2", "filename": "hit.wav"}
               ]}}
        out = req.handle(self.p, self.tools, "request.parse", {"input": ast})
        self.assertEqual(out["rows"][0]["external_key"], "PK2")
        self.assertIn("TABLE_OK", out["warnings"])

    def test_parse_ast_raw_json_block(self) -> None:
        raw = _valid_doc([{"id": "PK3", "filename": "wind.wav"}])
        out = req.handle(self.p, self.tools, "request.parse",
                         {"input": {"kind": "json", "raw": raw}})
        self.assertEqual(out["source"], "json")
        self.assertEqual(out["rows"][0]["external_key"], "PK3")

    def test_parse_ast_raw_json_invalid(self) -> None:
        with self.assertRaises(ValueError):
            req.handle(self.p, self.tools, "request.parse",
                       {"input": {"kind": "json", "raw": "{not"}})

    # -- Commit / Revision ----------------------------------------------

    def test_commit_creates_revision_and_is_idempotent(self) -> None:
        doc = _valid_doc([{"id": "PK-SFX", "filename": "wood.wav",
                            "expected_count": 2}])
        preview = req.handle(self.p, self.tools, "request.parse", {"json": doc})
        out = req.handle(self.p, self.tools, "request.commit", {
            "json": doc, "expected_catalog_hash": preview["catalog_hash"],
            "mutation_token": "tok-1",
        })
        self.assertEqual(len(out["changed"]), 1)
        self.assertTrue(out["changed"][0]["changed"])
        rev1 = out["changed"][0]["revision"]
        self.assertEqual(rev1, 1)

        preview2 = req.handle(self.p, self.tools, "request.parse", {"json": doc})
        out2 = req.handle(self.p, self.tools, "request.commit", {
            "json": doc, "expected_catalog_hash": preview2["catalog_hash"],
            "mutation_token": "tok-2",
        })
        self.assertEqual(out2["changed"][0]["revision"], 1)
        self.assertFalse(out2["changed"][0]["changed"])

        # Aenderung -> neue Revision, alte bleibt erhalten.
        doc2 = _valid_doc([{"id": "PK-SFX", "filename": "wood.wav",
                             "expected_count": 3}])
        preview3 = req.handle(self.p, self.tools, "request.parse", {"json": doc2})
        out3 = req.handle(self.p, self.tools, "request.commit", {
            "json": doc2, "expected_catalog_hash": preview3["catalog_hash"],
            "mutation_token": "tok-3",
        })
        self.assertEqual(out3["changed"][0]["revision"], 2)
        rows = self.p.db.execute(
            "SELECT revision FROM request WHERE external_key='PK-SFX' "
            "ORDER BY revision"
        ).fetchall()
        self.assertEqual([r["revision"] for r in rows], [1, 2])

    def test_commit_stale_catalog_rejected(self) -> None:
        doc = _valid_doc([{"id": "PKX", "filename": "x.wav"}])
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "request.commit", {
                "json": doc, "expected_catalog_hash": "0" * 64,
                "mutation_token": "tok-stale",
            })
        self.assertEqual(_code(ctx.exception), "STALE_REQUEST_CATALOG")

    def test_commit_warning_ack_required(self) -> None:
        doc = _valid_doc([{"id": "PKX", "filename": "x.wav",
                            "unknown": "value"}])
        preview = req.handle(self.p, self.tools, "request.parse", {"json": doc})
        self.assertTrue(preview["warnings"])
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "request.commit", {
                "json": doc, "expected_catalog_hash": preview["catalog_hash"],
                "mutation_token": "tok-1",
            })
        self.assertEqual(_code(ctx.exception),
                         "IMPORT_WARNINGS_REQUIRE_CONFIRMATION")

    # -- Mapping / Request.Assign ---------------------------------------

    def _seed_request(self, key: str, base: str, expected: int = 2) -> dict:
        doc = _valid_doc([{"id": key, "filename": base + ".wav",
                            "expected_count": expected,
                            "source_names": [base + ".wav"]}])
        preview = req.handle(self.p, self.tools, "request.parse", {"json": doc})
        req.handle(self.p, self.tools, "request.commit", {
            "json": doc, "expected_catalog_hash": preview["catalog_hash"],
            "mutation_token": "seed-" + key,
            "confirmed_warnings": True,  # gleicher Stamm ist hier Absicht
        })
        return preview

    def test_assign_source_name_priority(self) -> None:
        self._seed_request("PK-SFX", "wooden")
        sid, aid, _sha256 = _seed_source(self.p, _sha(1), "wooden.wav")
        asg = _seed_assignment(self.p, sid, aid)

        # Preview ermitteln (interner Snapshot).
        listing = req.handle(self.p, self.tools, "request.list", {})
        preview = req._preview_payload(self.p)  # noqa: SLF001 - Kontrakt
        self.assertEqual(preview["rows"][0]["rule"], "source_name")
        self.assertEqual(preview["rows"][0]["status"], "matched")
        # request.list liefert den autoritativen Preview-Hash und den
        # Assignment-Zustand fuer die UI-Zuordnung (B16).
        self.assertEqual(listing["preview_hash"], preview["preview_hash"])
        self.assertEqual(listing["mapping"][0]["assignment_id"], asg)
        # Der eindeutige Treffer ist bereits gespeichert (Version 0 -> 1).
        self.assertEqual(listing["mapping"][0]["state_version"], 1)
        self.assertTrue(listing["mapping"][0]["applied"])

        out = req.handle(self.p, self.tools, "request.assign", {
            "alias_id": aid, "request_external_key": "PK-SFX",
            "expected_state_version": listing["mapping"][0]["state_version"],
            "preview_hash": listing["preview_hash"],
            "mutation_token": "assign-1",
        })
        self.assertEqual(out["assignment_id"], asg)
        row = self.p.db.execute(
            "SELECT request_id, request_generation FROM assignment WHERE id=?",
            (asg,),
        ).fetchone()
        self.assertIsNotNone(row["request_id"])
        self.assertEqual(row["request_generation"], 1)

    def test_assign_stale_preview_rejected(self) -> None:
        self._seed_request("PK-SFX", "wooden")
        sid, aid, _ = _seed_source(self.p, _sha(2), "wooden.wav")
        _seed_assignment(self.p, sid, aid)
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "request.assign", {
                "alias_id": aid, "request_external_key": "PK-SFX",
                "expected_state_version": 0,
                "preview_hash": "f" * 64,
                "mutation_token": "assign-stale",
            })
        self.assertEqual(_code(ctx.exception), "STALE_MAPPING_PREVIEW")

    def test_manual_assign_resolves_ambiguous_and_is_visible(self) -> None:
        self._seed_request("PK-A", "door")
        self._seed_request("PK-B", "door")
        sid, aid, _ = _seed_source(self.p, _sha(3), "door.wav")
        asg = _seed_assignment(self.p, sid, aid)
        preview = req._preview_payload(self.p)
        self.assertEqual(preview["rows"][0]["status"], "ambiguous")
        listing = req.handle(self.p, self.tools, "request.list", {})
        # Explizite Nutzerzuordnung muss den automatischen Vorschlag ersetzen
        # (Masterplan: explizit > Source-Name > Stamm > ungeloest).
        req.handle(self.p, self.tools, "request.assign", {
            "alias_id": aid, "request_external_key": "PK-A",
            "expected_state_version": listing["mapping"][0]["state_version"],
            "preview_hash": listing["preview_hash"],
            "mutation_token": "assign-amb",
        })
        request_id = self.p.db.execute(
            "SELECT id FROM request WHERE external_key='PK-A' "
            "ORDER BY revision DESC LIMIT 1").fetchone()["id"]
        row = self.p.db.execute(
            "SELECT request_id FROM assignment WHERE id=?", (asg,)).fetchone()
        self.assertEqual(row["request_id"], request_id)
        after = req.handle(self.p, self.tools, "request.list", {})
        mapped = after["mapping"][0]
        self.assertEqual(mapped["rule"], "manual")
        self.assertEqual(mapped["status"], "matched")
        self.assertEqual(mapped["request_external_key"], "PK-A")
        self.assertEqual(mapped["request_id"], request_id)
        self.assertEqual(mapped["state_version"], 1)
        self.assertEqual(mapped["assignment_id"], asg)
        self.assertNotEqual(after["preview_hash"], listing["preview_hash"])

        # Bewusste Aufhebung bleibt ein manueller Zustand (kein Rueckfall auf
        # die automatische Mehrdeutigkeit).
        req.handle(self.p, self.tools, "request.assign", {
            "alias_id": aid, "request_external_key": None,
            "expected_state_version": mapped["state_version"],
            "preview_hash": after["preview_hash"],
            "mutation_token": "unassign-manual",
        })
        cleared = req.handle(self.p, self.tools, "request.list", {})
        self.assertIsNone(cleared["mapping"][0]["request_external_key"])
        self.assertEqual(cleared["mapping"][0]["status"], "unassigned")
        self.assertEqual(cleared["mapping"][0]["state_version"], 2)

    def test_manual_assign_overrides_auto_suggestion(self) -> None:
        self._seed_request("PK-A", "door")
        self._seed_request("PK-B", "other")
        sid, aid, _ = _seed_source(self.p, _sha(4), "door.wav")
        _seed_assignment(self.p, sid, aid)
        listing = req.handle(self.p, self.tools, "request.list", {})
        self.assertEqual(listing["mapping"][0]["request_external_key"], "PK-A")
        self.assertEqual(listing["mapping"][0]["rule"], "source_name")
        req.handle(self.p, self.tools, "request.assign", {
            "alias_id": aid, "request_external_key": "PK-B",
            "expected_state_version": listing["mapping"][0]["state_version"],
            "preview_hash": listing["preview_hash"],
            "mutation_token": "assign-override",
        })
        after = req.handle(self.p, self.tools, "request.list", {})
        mapped = after["mapping"][0]
        self.assertEqual(mapped["rule"], "manual")
        self.assertEqual(mapped["status"], "matched")
        self.assertEqual(mapped["request_external_key"], "PK-B")

    def test_bulk_assign_atomic(self) -> None:
        self._seed_request("PK", "one")
        self._seed_request("PK2", "two")
        sid1, aid1, _ = _seed_source(self.p, _sha(10), "one.wav", order=0)
        _seed_assignment(self.p, sid1, aid1, order=0)
        sid2, aid2, _ = _seed_source(self.p, _sha(11), "two.wav", order=1)
        asg2 = _seed_assignment(self.p, sid2, aid2, order=1)
        preview = req._preview_payload(self.p)
        # Konflikt in Zeile 2 -> vollstaendiger Rollback.
        items = [
            {"alias_id": aid1, "request_external_key": "PK",
             "expected_state_version": 0},
            {"alias_id": aid2, "request_external_key": "PK2",
             "expected_state_version": 99},
        ]
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "request.bulk_assign", {
                "items": items, "preview_hash": preview["preview_hash"],
                "mutation_token": "bulk-1",
            })
        self.assertEqual(_code(ctx.exception), "STALE_REVISION")
        rows = self.p.db.execute(
            "SELECT request_id FROM assignment ORDER BY order_index"
        ).fetchall()
        self.assertEqual([r["request_id"] for r in rows], [None, None])

        # Erfolgreicher Bulk.
        items[1]["expected_state_version"] = 0
        out = req.handle(self.p, self.tools, "request.bulk_assign", {
            "items": items, "preview_hash": preview["preview_hash"],
            "mutation_token": "bulk-2",
        })
        self.assertEqual(out["count"], 2)
        row2 = self.p.db.execute(
            "SELECT request_id FROM assignment WHERE id=?", (asg2,)
        ).fetchone()
        self.assertIsNotNone(row2["request_id"])

    # -- Naming / Counts -------------------------------------------------

    def _seed_candidate(self, asg: str, stem_key: str, variant_no: int = 1) -> str:
        cid = str(uuid.uuid4())
        self.p.db.execute(
            "INSERT INTO candidate(id, assignment_id, name_namespace, variant_no, "
            "current_revision_id, lifecycle, state_version, created_at) "
            "VALUES(?,?,?,?,NULL,'active',0,datetime('now'))",
            (cid, asg, "ns", variant_no),
        )
        self.p.db.execute(
            "INSERT INTO name_reservation(id, namespace, variant_no, candidate_id, "
            "canonical_name_key, created_at) VALUES(?,?,?,?,?,datetime('now'))",
            (str(uuid.uuid4()), "ns", variant_no, cid, stem_key),
        )
        return cid

    def test_naming_preview_and_apply_stable_numbers(self) -> None:
        self._seed_request("PK", "wood")
        sid, aid, _ = _seed_source(self.p, _sha(20), "wood.wav")
        asg = _seed_assignment(self.p, sid, aid)
        cid = self._seed_candidate(asg, "wood_v001")

        preview = req.handle(self.p, self.tools, "naming.preview",
                             {"prefix": "PK_SFX"})
        self.assertEqual(preview["items"][0]["candidate_id"], cid)
        # Variantensuffix darf nicht verdoppelt werden (B21).
        self.assertEqual(preview["items"][0]["proposed_name"],
                         "pk_sfx_wood_v001.wav")
        self.assertFalse(preview["items"][0]["locked"])

        # Falsche state_version -> CAS.
        with self.assertRaises(ValueError) as ctx:
            req.handle(self.p, self.tools, "naming.apply", {
                "preview_hash": preview["preview_hash"],
                "items": [{
                    "candidate_id": cid, "expected_state_version": 99,
                    "proposed_name": preview["items"][0]["proposed_name"],
                }],
                "mutation_token": "name-1",
            })
        self.assertEqual(_code(ctx.exception), "STALE_NAME")

        out = req.handle(self.p, self.tools, "naming.apply", {
            "preview_hash": preview["preview_hash"],
            "items": [{
                "candidate_id": cid, "expected_state_version": 0,
                "proposed_name": preview["items"][0]["proposed_name"],
            }],
            "mutation_token": "name-2",
        })
        self.assertEqual(out["count"], 1)
        row = self.p.db.execute(
            "SELECT canonical_name_key FROM name_reservation WHERE candidate_id=?",
            (cid,),
        ).fetchone()
        self.assertEqual(row["canonical_name_key"], "pk_sfx_wood_v001")

    def test_published_artifact_does_not_block_rename(self) -> None:
        self._seed_request("PK", "wood")
        sid, aid, _ = _seed_source(self.p, _sha(21), "wood.wav")
        asg = _seed_assignment(self.p, sid, aid)
        cid = self._seed_candidate(asg, "wood_v001")
        # Publiziertes Revisionsartefakt.
        rev = str(uuid.uuid4())
        self.p.db.execute("PRAGMA defer_foreign_keys=ON")
        self.p.db.execute(
            "INSERT INTO track(id, source_id, parent_track_id, artifact_id, "
            "sample_rate, channel_count, channel_layout, frame_count, "
            "stream_index, axis_mapping_json, created_at) "
            "VALUES(?,?,NULL,NULL,48000,1,'mono',4800,0,NULL,datetime('now'))",
            (str(uuid.uuid4()), sid),
        )
        trk = self.p.db.execute(
            "SELECT id FROM track WHERE source_id=?", (sid,)
        ).fetchone()["id"]
        self.p.db.execute(
            "INSERT INTO revision(id, candidate_id, revision_no, parent_revision_id, "
            "track_id, start_frame, end_frame_exclusive, recipe_json, recipe_hash, "
            "origin, created_at) VALUES(?,?,1,NULL,?,0,100,'{}',?, 'editor', "
            "datetime('now'))",
            (rev, cid, trk, "0" * 64),
        )
        self.p.db.execute(
            "UPDATE candidate SET current_revision_id=? WHERE id=?", (rev, cid)
        )
        self.p.db.execute(
            "INSERT INTO artifact(id, owner_type, owner_id, artifact_role, "
            "format_fingerprint, relative_audio_path, relative_sidecar_path, "
            "audio_hash, sidecar_hash, size_bytes, tech_json, state, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))",
            (str(uuid.uuid4()), "revision", rev, "pcm_master", "f" * 32,
             "artifacts/a.flac", "artifacts/a.flac.provenance.json",
             "a" * 64, "b" * 64, 100, "{}", "published"),
        )
        preview = req.handle(self.p, self.tools, "naming.preview",
                             {"prefix": "PK", "candidate_ids": [cid]})
        # Jeder Clip hat ein Artefakt; der Name steckt in der Reservierung.
        # Die Endung folgt dem tatsaechlichen Format (B21/B22).
        self.assertFalse(preview["items"][0]["locked"])
        self.assertEqual(preview["items"][0]["proposed_name"], "pk_wood_v001.flac")
        req.handle(self.p, self.tools, "naming.apply", {
            "preview_hash": preview["preview_hash"],
            "items": [{
                "candidate_id": cid, "expected_state_version": 0,
                "proposed_name": preview["items"][0]["proposed_name"],
            }],
            "mutation_token": "name-published",
        })
        self.assertEqual(self.p.db.execute(
            "SELECT canonical_name_key FROM name_reservation WHERE candidate_id=?",
            (cid,)).fetchone()[0], "pk_wood_v001")

    def test_naming_preview_paginates_above_200(self) -> None:
        _sid, aid, _ = _seed_source(self.p, _sha(22), "many.wav")
        asg = _seed_assignment(self.p, _sid, aid)
        for variant in range(1, 202):
            self._seed_candidate(asg, f"many_v{variant:03d}", variant)
        page1 = req.handle(self.p, self.tools, "naming.preview", {
            "prefix": "BULK", "limit": 200, "offset": 0})
        self.assertEqual(page1["total"], 201)
        self.assertEqual(len(page1["items"]), 200)
        self.assertEqual(page1["limit"], 200)
        self.assertEqual(page1["offset"], 0)
        page2 = req.handle(self.p, self.tools, "naming.preview", {
            "prefix": "BULK", "limit": 200, "offset": 200})
        self.assertEqual(page2["total"], 201)
        self.assertEqual(len(page2["items"]), 1)
        self.assertEqual(page2["offset"], 200)
        self.assertNotEqual(page1["preview_hash"], page2["preview_hash"])

    def test_request_list_unknown_target_null(self) -> None:
        doc = _valid_doc([{"id": "PK-L", "filename": "x.wav"}])
        preview = req.handle(self.p, self.tools, "request.parse", {"json": doc})
        req.handle(self.p, self.tools, "request.commit", {
            "json": doc, "expected_catalog_hash": preview["catalog_hash"],
            "mutation_token": "seed-list",
        })
        out = req.handle(self.p, self.tools, "request.list", {})
        self.assertEqual(out["items"][0]["expected_count"], None)
        self.assertIsNone(out["items"][0]["missing"])
        self.assertIsNone(out["items"][0]["surplus"])

    def test_pagination_stable(self) -> None:
        for k in ("PKA", "PKB", "PKC"):
            doc = _valid_doc([{"id": k, "filename": k.lower() + ".wav"}])
            preview = req.handle(self.p, self.tools, "request.parse",
                                 {"json": doc})
            req.handle(self.p, self.tools, "request.commit", {
                "json": doc, "expected_catalog_hash": preview["catalog_hash"],
                "mutation_token": "seed-" + k,
            })
        page1 = req.handle(self.p, self.tools, "request.list",
                           {"limit": 2, "offset": 0})
        page2 = req.handle(self.p, self.tools, "request.list",
                           {"limit": 2, "offset": 2})
        self.assertEqual(len(page1["items"]), 2)
        self.assertEqual(len(page2["items"]), 1)
        self.assertEqual(page1["total"], 3)
        self.assertEqual([i["external_key"] for i in page1["items"]],
                         ["PKA", "PKB"])


if __name__ == "__main__":
    unittest.main()
