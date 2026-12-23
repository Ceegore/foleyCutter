"""Compact, high-coverage integration tests for the export/delta pipeline.

One real synthetic import + one editor cut + one explicit acceptance run in
``setUpClass`` on a shared project; every test case then uses distinct target
directories so the shared baseline is never polluted between methods.

The real vertical helpers (``test_vertical._Base``) provide ingest, editor
and review. Export is driven through the authoritative
``foley_engine.delivery`` pipeline (real DB, manifest, ledger).

Covered: preview read-only, folder + ZIP verified, tamper detection (audio,
sidecar, ZIP member), stale preview, delta (new/no_changes/conflict),
receipt replay + conflict, DB-free verify, deterministic recovery adoption
and abandon via simulated crash (ledger demotion with rehashed digest).
"""

from __future__ import annotations

import json
import shutil
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

import jsonschema

from test_vertical import RATE, _Base

from foley_engine import delivery, review
from foley_engine.ledger import _canonical
from foley_engine.lib.contracts import sha256_file
from foley_engine.manifest import MANIFEST_NAME, audio_sidecar_name
from foley_engine.store import StoreError


class TestExportPipeline(_Base):
    """One real accepted candidate shared by all cases; isolated targets."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        # A real TestCase instance owns the throwaway project so that its
        # registered cleanups (project close + tmp removal) run at class end.
        # Every test shares this instance's project/tools but never its
        # per-test target directory.
        shared = cls()
        _Base.setUp(shared)
        cls.addClassCleanup(shared.doCleanups)
        shared._import()
        dto = shared._editor_commit(
            base_name="Shared", start=int(RATE * 0.05), end=int(RATE * 0.35),
        )
        shared._accept(dto, dto["warnings"])
        cls._shared = shared
        cls._shared_detail = shared._detail(dto["candidate_id"])
        cls._shared_revision = dto["revision_id"]

    # -- per-test instance --------------------------------------------------

    def setUp(self) -> None:
        # Reuse the shared project's tools/base; only the target directory is
        # per-test so the shared baseline is never polluted between methods.
        self._base = self._shared._base
        self.project = self._shared.project
        self._target_dir = self._base / ("tgt-" + uuid.uuid4().hex[:8])
        self._target_dir.mkdir()
        self._candidate = self._shared_detail

    def _s(self) -> tuple:
        return (self._shared.project, self._shared.tools, self._candidate)

    def _preview(self, *, kind: str = "folder", mode: str = "delta") -> dict:
        p, t, c = self._s()
        return delivery.handle(p, t, "export.preview", {
            "candidate_ids": [c["candidate_id"]],
            "target": str(self._target_dir),
            "kind": kind,
            "mode": mode,
        })

    def _start(self, preview: dict, *, kind: str = "folder", mode: str = "delta",
               token: str | None = None) -> dict:
        p, t, c = self._s()
        return delivery.handle(p, t, "export.start", {
            "candidate_ids": [c["candidate_id"]],
            "target": str(self._target_dir),
            "kind": kind,
            "mode": mode,
            "preview_hash": preview["preview_hash"],
            "mutation_token": token or ("exp-" + uuid.uuid4().hex),
        })

    def _export_folder(self, mode: str = "delta") -> tuple[dict, Path, str]:
        p, t, _c = self._s()
        preview = self._preview(kind="folder", mode=mode)
        self.assertEqual(preview["count"], 1, preview)
        result = self._start(preview, kind="folder", mode=mode)
        self.assertTrue(result["verified"])
        return result, self._target_dir / result["name"], result["run_id"]

    def _export_zip(self, mode: str = "full") -> tuple[dict, Path]:
        preview = self._preview(kind="zip", mode=mode)
        self.assertEqual(preview["count"], 1, preview)
        result = self._start(preview, kind="zip", mode=mode)
        self.assertTrue(result["verified"])
        return result, self._target_dir / result["name"]

    # -- happy path + DB-free verification ----------------------------------

    def test_preview_is_read_only(self) -> None:
        preview = self._preview()
        self.assertEqual(preview["blocked"], [])
        self.assertEqual(len(preview["items"]), 1)
        item = preview["items"][0]
        self.assertEqual(len(item["audio_sha256"]), 64)
        self.assertEqual(len(item["sidecar_sha256"]), 64)
        self.assertEqual(len(item["stable_fingerprint"]), 64)
        self.assertEqual(item["candidate_id"], self._candidate["candidate_id"])
        self.assertEqual(sorted(p.name for p in self._target_dir.iterdir()), [])
        self.assertNotIn(str(self._target_dir), preview["logical_target_id"])

    def test_folder_export_and_dbfree_verify(self) -> None:
        _result, run_dir, _run = self._export_folder()
        self.assertTrue(run_dir.is_dir())
        manifest = json.loads((run_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
        entry = manifest["entries"][0]
        audio = run_dir / entry["name"]
        sidecar = run_dir / audio_sidecar_name(entry["name"])
        self.assertEqual(sha256_file(audio), entry["audio_sha256"])
        self.assertEqual(sha256_file(sidecar), entry["sidecar_sha256"])
        report = delivery.verify_export(run_dir)
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["path_type"], "folder")
        self.assertEqual(report["entries"], 1)
        # DB-free: re-running with a closed-path copy still verifies.
        copy = self._base / "verify-copy"
        shutil.copytree(run_dir, copy)
        self.assertEqual(delivery.verify_export(copy)["status"], "ok")

    def test_zip_export_verifies_members(self) -> None:
        _result, zip_path = self._export_zip()
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
            self.assertIsNone(zf.testzip())
        self.assertIn(MANIFEST_NAME, names)
        self.assertIn(self._candidate["name"], names)
        self.assertIn(audio_sidecar_name(self._candidate["name"]), names)
        report = delivery.verify_export(zip_path)
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["path_type"], "zip")

    def test_zip_export_honors_requested_name(self) -> None:
        p, t, c = self._s()
        name = "Mein Export.zip"
        preview = delivery.handle(p, t, "export.preview", {
            "candidate_ids": [c["candidate_id"]],
            "target": str(self._target_dir),
            "kind": "zip",
            "mode": "full",
            "zip_name": name,
        })
        self.assertEqual(preview["would_create"], name)
        result = delivery.handle(p, t, "export.start", {
            "candidate_ids": [c["candidate_id"]],
            "target": str(self._target_dir),
            "kind": "zip",
            "mode": "full",
            "zip_name": name,
            "preview_hash": preview["preview_hash"],
            "mutation_token": "exp-" + uuid.uuid4().hex,
        })
        self.assertEqual(result["name"], name)
        self.assertTrue((self._target_dir / name).is_file())
        self.assertEqual(delivery.verify_export(self._target_dir / name)["status"], "ok")

    def test_contract_accepts_large_export_selection(self) -> None:
        repo = Path(__file__).resolve().parents[2]
        contract = json.loads(
            (repo / "engine" / "contracts" / "rpc.json").read_text(encoding="utf-8"))
        schema = contract["export.preview"]["params"]
        ids = [str(uuid.uuid4()) for _ in range(10_000)]
        payload = {"candidate_ids": ids, "target": str(self._target_dir),
                   "kind": "folder", "mode": "full"}
        validator = jsonschema.Draft202012Validator(schema)
        self.assertEqual([e.message for e in validator.iter_errors(payload)], [])
        payload["candidate_ids"] = [str(uuid.uuid4()) for _ in range(10_001)]
        self.assertTrue(list(validator.iter_errors(payload)))

    def test_recover_without_pending_intent_returns_contract_shape(self) -> None:
        p, t, _c = self._s()
        out = delivery.handle(p, t, "export.recover", {
            "target": str(self._target_dir),
            "kind": "folder",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertEqual(out["action"], "finish")
        self.assertEqual(out["status"], "no_changes")
        self.assertFalse(out["recovered"])
        self.assertIsNone(out["run_id"])
        self.assertEqual(out["entries"], 0)

    def test_full_export_after_baseline_is_complete(self) -> None:
        """Ein Voll-Export darf trotz Baseline alle Auswahl erneut liefern."""
        first, first_dir, _run = self._export_folder(mode="full")
        self.assertTrue(first["verified"])
        self.assertTrue(first_dir.is_dir())
        again = self._preview(kind="folder", mode="full")
        self.assertEqual(again["count"], 1, again)
        self.assertEqual(again["unchanged_count"], 0, again)
        self.assertEqual(again["items"][0]["action"], "new", again)
        second = self._start(again, kind="folder", mode="full")
        self.assertTrue(second["verified"], second)
        self.assertEqual(second["count"], 1)
        self.assertNotEqual(second["name"], first["name"])
        second_dir = self._target_dir / second["name"]
        self.assertTrue(second_dir.is_dir())
        self.assertTrue(first_dir.is_dir())
        # Delta gegen die aktuelle Baseline bleibt ein No-op.
        delta = self._preview(kind="folder", mode="delta")
        self.assertEqual(delta["count"], 0, delta)
        self.assertEqual(self._start(delta, kind="folder", mode="delta")["status"],
                         "no_changes")

    def test_full_zip_after_baseline_is_complete(self) -> None:
        first, first_zip = self._export_zip(mode="full")
        self.assertTrue(first["verified"])
        self.assertTrue(first_zip.is_file())
        again = self._preview(kind="zip", mode="full")
        self.assertEqual(again["count"], 1, again)
        self.assertEqual(again["unchanged_count"], 0, again)
        self.assertEqual(again["items"][0]["action"], "new", again)
        second = self._start(again, kind="zip", mode="full")
        self.assertTrue(second["verified"], second)
        self.assertEqual(second["count"], 1)
        self.assertNotEqual(second["name"], first["name"])
        self.assertTrue((self._target_dir / second["name"]).is_file())

    # -- tamper detection ---------------------------------------------------

    def test_tamper_audio_digest_detected(self) -> None:
        _result, run_dir, _run = self._export_folder()
        audio = run_dir / self._candidate["name"]
        data = bytearray(audio.read_bytes())
        data[-128] ^= 0x01
        audio.write_bytes(bytes(data))
        report = delivery.verify_export(run_dir)
        self.assertEqual(report["status"], "invalid")
        self.assertIn("hash_mismatch", [i["code"] for i in report["issues"]])

    def test_tamper_sidecar_detected(self) -> None:
        _result, run_dir, _run = self._export_folder()
        sidecar = run_dir / audio_sidecar_name(self._candidate["name"])
        sidecar.write_bytes(sidecar.read_bytes() + b"\n")
        report = delivery.verify_export(run_dir)
        self.assertEqual(report["status"], "invalid")
        codes = {i["code"] for i in report["issues"]}
        self.assertTrue(codes & {"hash_mismatch", "size_mismatch"}, codes)

    def test_tamper_zip_member_detected(self) -> None:
        _result, zip_path = self._export_zip()
        name = self._candidate["name"]
        tmp = zip_path.with_suffix(".tmp")
        with zipfile.ZipFile(zip_path) as src, \
                zipfile.ZipFile(tmp, "x", zipfile.ZIP_STORED, allowZip64=True) as dst:
            for info in src.infolist():
                data = src.read(info.filename)
                if info.filename == name:
                    data = data[:-1] + bytes([data[-1] ^ 0xFF])
                dst.writestr(info.filename, data)
        tmp.replace(zip_path)
        report = delivery.verify_export(zip_path)
        self.assertEqual(report["status"], "invalid")
        self.assertIn("hash_mismatch", [i["code"] for i in report["issues"]])

    # -- preview staleness --------------------------------------------------

    def test_stale_preview_hash_rejected(self) -> None:
        preview = self._preview()
        self.assertEqual(preview["count"], 1)
        p, t, c = self._s()
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(p, t, "export.start", {
                "candidate_ids": [c["candidate_id"]],
                "target": str(self._target_dir),
                "kind": "folder",
                "mode": "delta",
                "preview_hash": "0" * 64,
                "mutation_token": "exp-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "STALE_PREVIEW")
        self.assertEqual(sorted(p.name for p in self._target_dir.iterdir()), [])

    # -- delta lifecycle ----------------------------------------------------

    def test_delta_new_then_no_changes_then_conflict(self) -> None:
        result, run_dir, _run = self._export_folder(mode="delta")
        self.assertTrue(result["verified"])
        again = self._preview(mode="delta")
        self.assertEqual(again["count"], 0)
        self.assertEqual(again["unchanged_count"], 1)
        self.assertEqual(self._start(again, mode="delta")["status"], "no_changes")
        # Tamper the published file -> conflict blocks further delta exports.
        published = run_dir / self._candidate["name"]
        data = bytearray(published.read_bytes())
        data[-128] ^= 0xFF
        published.write_bytes(bytes(data))
        blocked = self._preview(mode="delta")
        self.assertEqual(blocked["count"], 0)
        codes = {r["code"] for b in blocked["blocked"] for r in b.get("reasons", [])}
        self.assertIn("baseline_conflict", codes)

    # -- receipt replay / conflict -----------------------------------------

    def test_receipt_replay_and_conflict(self) -> None:
        p, t, c = self._s()
        preview = self._preview()
        token = "exp-" + uuid.uuid4().hex
        first = self._start(preview, token=token)
        second = self._start(preview, token=token)
        self.assertEqual(first, second)
        with self.assertRaises(StoreError) as ctx:
            delivery.handle(p, t, "export.start", {
                "candidate_ids": [c["candidate_id"]],
                "target": str(self._target_dir),
                "kind": "zip",
                "mode": "delta",
                "preview_hash": preview["preview_hash"],
                "mutation_token": token,
            })
        self.assertEqual(ctx.exception.code, "RECEIPT_CONFLICT")

    # -- deterministic recovery via simulated crash ------------------------

    def _demote(self, project, run_id: str) -> None:
        """Simulate a crash between publication and ledger commit: drop the
        baseline rows for this run, reset the run state to ``prepared`` and
        rehash the payload digest so ledger decoding stays consistent."""
        with project.transaction():
            project.db.execute("DELETE FROM delivery_baseline WHERE run_id=?", (run_id,))
            row = project.db.execute(
                "SELECT payload_json FROM delivery_run WHERE id=?", (run_id,),
            ).fetchone()
            payload = json.loads(row["payload_json"])
            payload["state"] = "prepared"
            raw = _canonical(payload)
            from hashlib import sha256
            project.db.execute(
                "UPDATE delivery_run SET state='prepared',payload_json=?,payload_digest=? "
                "WHERE id=?",
                (raw, sha256(raw.encode("utf-8")).hexdigest(), run_id),
            )
            project.db.execute(
                "DELETE FROM mutation_receipt WHERE method IN "
                "('export.start','export.start.commit')",
            )

    def _crash_before_publish(self, *, kind: str = "folder", mode: str = "full") -> dict:
        preview = self._preview(kind=kind, mode=mode)
        with patch.object(delivery, "_publish_no_replace",
                          side_effect=RuntimeError("SIMULATED_CRASH")):
            with self.assertRaises(RuntimeError):
                self._start(preview, kind=kind, mode=mode)
        return preview

    def test_export_status_reports_pending_folder_staging(self) -> None:
        p, t, _c = self._s()
        clean = delivery.handle(p, t, "export.status", {
            "target": str(self._target_dir), "kind": "folder",
        })
        self.assertFalse(clean["pending"], clean)
        self.assertIsNone(clean["run_id"], clean)
        self.assertEqual(clean["kind"], "folder")
        self._crash_before_publish(kind="folder")
        found = delivery.handle(p, t, "export.status", {
            "target": str(self._target_dir), "kind": "folder",
        })
        self.assertTrue(found["pending"], found)
        self.assertEqual(found["state"], "prepared", found)
        self.assertTrue(found["run_id"], found)
        other_kind = delivery.handle(p, t, "export.status", {
            "target": str(self._target_dir), "kind": "zip",
        })
        self.assertFalse(other_kind["pending"], other_kind)
        rolled = delivery.handle(p, t, "export.recover", {
            "target": str(self._target_dir), "kind": "folder",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertEqual(rolled["action"], "rollback", rolled)
        after = delivery.handle(p, t, "export.status", {
            "target": str(self._target_dir), "kind": "folder",
        })
        self.assertFalse(after["pending"], after)
        self.assertIsNone(after["run_id"], after)

    def test_recovery_publishes_verified_folder_staging(self) -> None:
        p, t, _c = self._s()
        self._crash_before_publish(kind="folder")
        self.assertTrue(list(self._target_dir.glob(".foley-staging-*")))
        out = delivery.handle(p, t, "export.recover", {
            "target": str(self._target_dir), "kind": "folder",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertTrue(out["recovered"], out)
        self.assertEqual(out["action"], "finish", out)
        self.assertEqual(out["status"], "ok", out)
        finals = [x for x in self._target_dir.iterdir()
                  if x.is_dir() and x.name.startswith("foley-export-")]
        self.assertEqual(len(finals), 1)
        self.assertFalse(list(self._target_dir.glob(".foley-staging-*")))
        self.assertEqual(delivery.verify_export(finals[0])["status"], "ok")
        after = self._preview(kind="folder", mode="delta")
        self.assertEqual(after["count"], 0, after)
        self.assertEqual(after["unchanged_count"], 1, after)

    def test_recovery_publishes_verified_zip_staging(self) -> None:
        p, t, _c = self._s()
        self._crash_before_publish(kind="zip")
        self.assertTrue(list(self._target_dir.glob(".foley-staging-*")))
        out = delivery.handle(p, t, "export.recover", {
            "target": str(self._target_dir), "kind": "zip",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertTrue(out["recovered"], out)
        self.assertEqual(out["action"], "finish", out)
        self.assertEqual(out["status"], "ok", out)
        finals = [x for x in self._target_dir.iterdir()
                  if x.is_file() and x.suffix.lower() == ".zip"]
        self.assertEqual(len(finals), 1)
        self.assertFalse(list(self._target_dir.glob(".foley-staging-*")))
        self.assertEqual(delivery.verify_export(finals[0])["status"], "ok")

    def test_recovery_rolls_back_verified_staging(self) -> None:
        p, t, _c = self._s()
        self._crash_before_publish(kind="folder")
        out = delivery.handle(p, t, "export.recover", {
            "target": str(self._target_dir), "kind": "folder",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertTrue(out["recovered"], out)
        self.assertEqual(out["action"], "rollback", out)
        self.assertEqual(out["status"], "ok", out)
        self.assertFalse(list(self._target_dir.glob(".foley-staging-*")))
        self.assertEqual([x for x in self._target_dir.iterdir()
                          if x.is_dir() and x.name.startswith("foley-export-")], [])
        after = self._preview(kind="folder", mode="full")
        self.assertEqual(after["count"], 1, after)

    def test_recovery_adopts_published_folder(self) -> None:
        _result, run_dir, run_id = self._export_folder(mode="delta")
        self._demote(self._shared.project, run_id)
        # A pending intent blocks a new start (not the read-only preview).
        with self.assertRaises(delivery.ExportError) as ctx:
            self._start(self._preview(), mode="delta")
        self.assertEqual(ctx.exception.code, "DELIVERY_PENDING")
        outcome = delivery.recover_target(self._shared.project, self._target_dir, "folder")
        self.assertEqual(outcome["action"], "adopt_historical", outcome)
        self.assertEqual(outcome["run_id"], run_id)
        self.assertEqual(delivery.verify_export(run_dir)["status"], "ok")
        finished = delivery.handle(self._shared.project, self._shared.tools,
                                   "export.recover", {
            "target": str(self._target_dir),
            "kind": "folder",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertEqual(finished["action"], "finish", finished)
        self.assertTrue(finished["recovered"])
        self.assertEqual(finished["status"], "ok")
        self.assertGreaterEqual(finished["entries"], 1)
        self.assertEqual(finished["run_id"], run_id)
        self.assertEqual(delivery.verify_export(run_dir)["status"], "ok")
        # After adoption the published bytes are recorded as baseline again.
        token = delivery._target_token(self._target_dir)
        row = self._shared.project.db.execute(
            "SELECT id FROM delivery_target WHERE project_id=? AND canonical_root_ref=? "
            "AND kind='folder'",
            (self._shared.project.id, token),
        ).fetchone()
        self.assertIsNotNone(row)
        baseline = self._shared.project.db.execute(
            "SELECT run_id FROM delivery_baseline WHERE target_id=? AND candidate_id=?",
            (row["id"], self._candidate["candidate_id"]),
        ).fetchone()
        self.assertIsNotNone(baseline)
        self.assertEqual(baseline["run_id"], run_id)

    def test_recovery_divergent_member_is_conflict(self) -> None:
        _result, run_dir, run_id = self._export_folder(mode="delta")
        self._demote(self._shared.project, run_id)
        audio = run_dir / self._candidate["name"]
        data = bytearray(audio.read_bytes())
        data[-128] ^= 0x01
        audio.write_bytes(bytes(data))
        outcome = delivery.recover_target(self._shared.project, self._target_dir, "folder")
        self.assertEqual(outcome["action"], "conflict", outcome)
        self.assertEqual(outcome["run_id"], run_id)
        self.assertEqual(audio.read_bytes()[-128], data[-128])
        # The public recover must not adopt or delete a conflicting run.
        kept = delivery.handle(self._shared.project, self._shared.tools,
                               "export.recover", {
            "target": str(self._target_dir),
            "kind": "folder",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertEqual(kept["action"], "finish", kept)
        self.assertFalse(kept["recovered"])
        self.assertEqual(kept["status"], "invalid")
        self.assertEqual(kept["run_id"], run_id)
        self.assertTrue(audio.is_file())
        self.assertEqual(audio.read_bytes()[-128], data[-128])

    def test_recovery_absent_final_is_abandonable(self) -> None:
        _result, run_dir, run_id = self._export_folder(mode="delta")
        shutil.rmtree(run_dir)
        self._demote(self._shared.project, run_id)
        outcome = delivery.recover_target(self._shared.project, self._target_dir, "folder")
        self.assertEqual(outcome["action"], "abandon", outcome)
        self.assertEqual(outcome["run_id"], run_id)
        rolled = delivery.handle(self._shared.project, self._shared.tools,
                                 "export.recover", {
            "target": str(self._target_dir),
            "kind": "folder",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertEqual(rolled["action"], "rollback", rolled)
        self.assertTrue(rolled["recovered"])
        self.assertEqual(rolled["status"], "ok")
        self.assertEqual(rolled["run_id"], run_id)
        state = self._shared.project.db.execute(
            "SELECT state FROM delivery_run WHERE id=?", (run_id,),
        ).fetchone()
        self.assertIsNotNone(state)
        self.assertEqual(state["state"], "abandoned")


class TestRecoveryAuthorization(_Base):
    """Isolierter Guard-Test: Aenderung der Freigabe nach einem Absturz."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        shared = cls()
        _Base.setUp(shared)
        cls.addClassCleanup(shared.doCleanups)
        shared._import()
        dto = shared._editor_commit(
            base_name="RecoveryAuth", start=int(RATE * 0.05),
            end=int(RATE * 0.35),
        )
        shared._accept(dto, dto["warnings"])
        cls._shared = shared
        cls._detail = shared._detail(dto["candidate_id"])

    def setUp(self) -> None:
        self._base = self._shared._base
        self.project = self._shared.project
        self.tools = self._shared.tools
        self._target_dir = self._base / ("auth-" + uuid.uuid4().hex[:8])
        self._target_dir.mkdir()
        self._candidate = self._detail

    def test_recovery_requires_current_authorization(self) -> None:
        cid = self._candidate["candidate_id"]
        preview = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [cid],
            "target": str(self._target_dir),
            "kind": "folder",
            "mode": "full",
        })
        self.assertEqual(preview["count"], 1, preview)
        with patch.object(delivery, "_publish_no_replace",
                          side_effect=RuntimeError("SIMULATED_CRASH")):
            with self.assertRaises(RuntimeError):
                delivery.handle(self.project, self.tools, "export.start", {
                    "candidate_ids": [cid],
                    "target": str(self._target_dir),
                    "kind": "folder",
                    "mode": "full",
                    "preview_hash": preview["preview_hash"],
                    "mutation_token": "run-" + uuid.uuid4().hex,
                })
        row = self.project.db.execute(
            "SELECT current_revision_id, state_version FROM candidate WHERE id=?",
            (cid,),
        ).fetchone()
        review.handle(self.project, self.tools, "review.set", {
            "candidate_id": cid,
            "revision_id": row["current_revision_id"],
            "expected_state_version": int(row["state_version"]),
            "decision": "rejected",
            "ack": [],
            "mutation_token": "rev-" + uuid.uuid4().hex,
        })
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(self.project, self.tools, "export.recover", {
                "target": str(self._target_dir),
                "kind": "folder",
                "action": "finish",
                "mutation_token": "rec-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "AUTHORIZATION_STALE")
        self.assertTrue(list(self._target_dir.glob(".foley-staging-*")))
        self.assertEqual(
            [x for x in self._target_dir.iterdir()
             if x.is_dir() and x.name.startswith("foley-export-")],
            [],
        )
        run = self.project.db.execute(
            "SELECT id, state FROM delivery_run ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        self.assertEqual(run["state"], "prepared")
        rolled = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(self._target_dir),
            "kind": "folder",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        self.assertEqual(rolled["action"], "rollback", rolled)
        self.assertTrue(rolled["recovered"], rolled)
        self.assertEqual(rolled["status"], "ok", rolled)
        self.assertFalse(list(self._target_dir.glob(".foley-staging-*")))
        state = self.project.db.execute(
            "SELECT state FROM delivery_run WHERE id=?", (run["id"],),
        ).fetchone()
        self.assertEqual(state["state"], "abandoned")


if __name__ == "__main__":
    unittest.main()
