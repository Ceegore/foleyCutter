"""Verwalteter Zielordner (managed) – vertikale Integrationstests.

Echte Pipeline: import -> editor.commit -> review.set -> export.preview /
export.start mit ``kind="managed"`` und ``work_root``. Kein Mocking.
"""

from __future__ import annotations

import json
import uuid
import unittest
from pathlib import Path
from unittest.mock import patch

import jsonschema

from test_vertical import _Base, RATE

from foley_engine import cuts, delivery, export_managed, review  # noqa: E402
from foley_engine.manifest import MANIFEST_NAME, audio_sidecar_name  # noqa: E402
from foley_engine.lib.contracts import sha256_file  # noqa: E402


def _assert_rpc_result(method: str, payload: dict) -> None:
    repo = Path(__file__).resolve().parents[2]
    contract = json.loads(
        (repo / "engine" / "contracts" / "rpc.json").read_text(encoding="utf-8"))
    errors = list(jsonschema.Draft202012Validator(
        contract[method]["result"]).iter_errors(payload))
    assert not errors, [error.message for error in errors]


class TestManagedExport(_Base):
    def _accepted(self) -> dict:
        imp = self._import()
        self.assertEqual(imp.get("errors", []), [])
        dto = self._editor_commit(base_name="Klang",
                                  start=int(RATE * 0.05),
                                  end=int(RATE * 0.35))
        accepted = self._accept(dto, dto["warnings"])
        self.assertEqual(accepted["decision"], "accepted")
        return self._detail(dto["candidate_id"])

    def _roots(self, tag: str) -> tuple[Path, Path]:
        target = self._base / f"managed-{tag}"
        work = self._base / f"work-{tag}"
        target.mkdir()
        work.mkdir()
        return target, work

    def _preview(self, cid: str, target: Path, work: Path, *, mode: str = "delta") -> dict:
        return delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": [cid],
            "target": str(target),
            "work_root": str(work),
            "kind": "managed",
            "mode": mode,
        })

    def _start(self, cid: str, target: Path, work: Path, phash: str,
               *, mode: str = "delta") -> dict:
        return delivery.handle(self.project, self.tools, "export.start", {
            "candidate_ids": [cid],
            "target": str(target),
            "work_root": str(work),
            "kind": "managed",
            "mode": mode,
            "preview_hash": phash,
            "mutation_token": "exp-" + uuid.uuid4().hex,
        })

    def _managed_baseline_with_changed_revision(self, tag: str) -> tuple[str, Path, Path, dict]:
        first = self._accepted()
        cid = first["candidate_id"]
        target, work = self._roots(tag)
        first_pv = self._preview(cid, target, work, mode="full")
        self._start(cid, target, work, first_pv["preview_hash"], mode="full")
        prop = self._editor_commit(
            base_name="Klang", start=int(RATE * 0.10), end=int(RATE * 0.40),
            mode="existing", candidate_id=cid,
            base_revision_id=first["revision_id"],
            expected_state_version=first["state_version"],
        )
        listing = cuts.handle(self.project, self.tools, "proposal.list", {
            "candidate_id": cid,
        })
        prop_row = next(p for p in listing["proposals"]
                        if p["revision_id"] == prop["revision_id"])
        cuts.handle(self.project, self.tools, "proposal.adopt", {
            "proposal_id": prop_row["proposal_id"],
            "expected_state_version": listing["state_version"],
            "decision": "accepted",
            "ack": sorted(prop_row.get("warnings") or []),
            "mutation_token": "adopt-" + uuid.uuid4().hex,
        })
        second_pv = self._preview(cid, target, work, mode="delta")
        self.assertEqual(second_pv["count"], 1, second_pv)
        return cid, target, work, second_pv

    def test_finish_after_full_publish_commits_changed_pair(self) -> None:
        cid, target, work, pv = self._managed_baseline_with_changed_revision(
            "finish-full-changed")
        original = export_managed._publish

        def publish_then_crash(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("SIMULATED_CRASH_AFTER_PUBLISH")

        with patch.object(export_managed, "_publish", side_effect=publish_then_crash):
            with self.assertRaises(RuntimeError):
                self._start(cid, target, work, pv["preview_hash"], mode="delta")
        finished = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", finished)
        self.assertTrue(finished["recovered"], finished)
        self.assertEqual(finished["action"], "finish", finished)
        self.assertEqual(finished["status"], "ok", finished)
        status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target), "work_root": str(work), "kind": "managed",
        })
        self.assertFalse(status["pending"], status)
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)

    def test_finish_after_crash_before_publish_commits_changed_pair(self) -> None:
        cid, target, work, pv = self._managed_baseline_with_changed_revision(
            "finish-before-changed")
        original_manifest = (target / MANIFEST_NAME).read_bytes()
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH_BEFORE_PUBLISH")):
            with self.assertRaises(RuntimeError):
                self._start(cid, target, work, pv["preview_hash"], mode="delta")
        self.assertEqual((target / MANIFEST_NAME).read_bytes(), original_manifest)
        finished = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", finished)
        self.assertTrue(finished["recovered"], finished)
        self.assertEqual(finished["action"], "finish", finished)
        self.assertEqual(finished["status"], "ok", finished)
        self.assertNotEqual((target / MANIFEST_NAME).read_bytes(), original_manifest)
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)

    def test_rollback_keeps_missing_baseline_pair_missing(self) -> None:
        dto = self._accepted()
        cid = dto["candidate_id"]
        target, work = self._roots("rollback-missing-baseline")
        pv1 = self._preview(cid, target, work, mode="full")
        self._start(cid, target, work, pv1["preview_hash"], mode="full")
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        name = manifest["entries"][0]["name"]
        sidecar = audio_sidecar_name(name)
        (target / name).unlink()
        (target / sidecar).unlink()
        old_manifest = (target / MANIFEST_NAME).read_bytes()
        pv2 = self._preview(cid, target, work, mode="delta")
        self.assertEqual(pv2["count"], 1, pv2)
        self.assertEqual(pv2["items"][0]["before"]["state"], "missing", pv2)
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH_BEFORE_PUBLISH")):
            with self.assertRaises(RuntimeError):
                self._start(cid, target, work, pv2["preview_hash"], mode="delta")
        rolled = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", rolled)
        self.assertEqual(rolled["action"], "rollback", rolled)
        self.assertTrue(rolled["recovered"], rolled)
        self.assertEqual(rolled["status"], "ok", rolled)
        self.assertFalse((target / name).exists())
        self.assertFalse((target / sidecar).exists())
        self.assertEqual((target / MANIFEST_NAME).read_bytes(), old_manifest)

    def test_finish_allows_unchanged_baseline_entry(self) -> None:
        first = self._accepted()
        target, work = self._roots("finish-unchanged-entry")
        first_pv = self._preview(first["candidate_id"], target, work, mode="full")
        self._start(first["candidate_id"], target, work, first_pv["preview_hash"], mode="full")
        old_files = sorted(p.name for p in target.iterdir())
        second = self._accepted()
        ids = [first["candidate_id"], second["candidate_id"]]
        pv = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": ids, "target": str(target), "work_root": str(work),
            "kind": "managed", "mode": "delta",
        })
        self.assertEqual(pv["unchanged_count"], 1, pv)
        self.assertGreaterEqual(pv["count"], 1, pv)
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH_BEFORE_PUBLISH")):
            with self.assertRaises(RuntimeError):
                delivery.handle(self.project, self.tools, "export.start", {
                    "candidate_ids": ids, "target": str(target),
                    "work_root": str(work), "kind": "managed", "mode": "delta",
                    "preview_hash": pv["preview_hash"],
                    "mutation_token": "exp-" + uuid.uuid4().hex,
                })
        finished = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", finished)
        self.assertTrue(finished["recovered"], finished)
        self.assertEqual(finished["action"], "finish", finished)
        self.assertEqual(finished["status"], "ok", finished)
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(manifest["entries"]), 1)
        after_files = sorted(p.name for p in target.iterdir())
        for name in old_files:
            self.assertIn(name, after_files)
        self.assertGreater(len(after_files), len(old_files))
        status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target), "work_root": str(work), "kind": "managed",
        })
        self.assertFalse(status["pending"], status)

    def _partial_publish_changed_pair_fixture(self, tag: str):
        cid, target, work, pv = self._managed_baseline_with_changed_revision(tag)
        calls = {"n": 0}
        original = export_managed._publish_no_replace

        def fail_on_second(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("SIMULATED_DISK_FULL")
            return original(src, dst)

        with patch.object(export_managed, "_publish_no_replace", side_effect=fail_on_second):
            with self.assertRaises(delivery.ExportError) as ctx:
                self._start(cid, target, work, pv["preview_hash"], mode="delta")
        self.assertEqual(ctx.exception.code, "PUBLISH_FAILED")
        self.assertEqual(calls["n"], 2)
        return cid, target, work

    def test_finish_completes_partial_publish_of_changed_pair(self) -> None:
        cid, target, work = self._partial_publish_changed_pair_fixture("partial-finish")
        status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target), "work_root": str(work), "kind": "managed",
        })
        self.assertTrue(status["pending"], status)
        finished = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", finished)
        self.assertTrue(finished["recovered"], finished)
        self.assertEqual(finished["action"], "finish", finished)
        self.assertEqual(finished["status"], "ok", finished)
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)
        for entry in manifest["entries"]:
            self.assertTrue((target / entry["name"]).is_file())
            self.assertTrue((target / audio_sidecar_name(entry["name"])).is_file())
        self.assertFalse((target / (manifest["entries"][0]["name"] + ".missing")).exists())

    def test_rollback_restores_partial_publish_of_changed_pair(self) -> None:
        cid, target, work = self._partial_publish_changed_pair_fixture("partial-rollback")
        status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target), "work_root": str(work), "kind": "managed",
        })
        self.assertTrue(status["pending"], status)
        rolled = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", rolled)
        self.assertTrue(rolled["recovered"], rolled)
        self.assertEqual(rolled["action"], "rollback", rolled)
        self.assertEqual(rolled["status"], "ok", rolled)
        # Die zuvor exportierte, unveraenderte Variante ist wiederhergestellt.
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)
        for entry in manifest["entries"]:
            self.assertTrue((target / entry["name"]).is_file())
            self.assertTrue((target / audio_sidecar_name(entry["name"])).is_file())

    def test_finish_rejects_foreign_target_manifest(self) -> None:
        cid, target, work, pv = self._managed_baseline_with_changed_revision(
            "finish-foreign-manifest")
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH_BEFORE_PUBLISH")):
            with self.assertRaises(RuntimeError):
                self._start(cid, target, work, pv["preview_hash"], mode="delta")
        foreign = b'{"foreign":true}\n'
        (target / MANIFEST_NAME).write_bytes(foreign)
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(self.project, self.tools, "export.recover", {
                "target": str(target), "work_root": str(work), "kind": "managed",
                "action": "finish",
                "mutation_token": "rec-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "FOREIGN_BYTES")
        self.assertEqual((target / MANIFEST_NAME).read_bytes(), foreign)
        status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target), "work_root": str(work), "kind": "managed",
        })
        self.assertTrue(status["pending"], status)

    def test_finish_rejects_changed_managed_authorization(self) -> None:
        first = self._accepted()
        second = self._accepted()
        target, work = self._roots("finish-auth-change")
        ids = [first["candidate_id"], second["candidate_id"]]
        pv = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": ids, "target": str(target), "work_root": str(work),
            "kind": "managed", "mode": "full",
        })
        self.assertGreaterEqual(pv["count"], 1, pv)
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH_BEFORE_PUBLISH")):
            with self.assertRaises(RuntimeError):
                delivery.handle(self.project, self.tools, "export.start", {
                    "candidate_ids": ids, "target": str(target),
                    "work_root": str(work), "kind": "managed", "mode": "full",
                    "preview_hash": pv["preview_hash"],
                    "mutation_token": "exp-" + uuid.uuid4().hex,
                })
        row = self.project.db.execute(
            "SELECT current_revision_id, state_version FROM candidate WHERE id=?",
            (second["candidate_id"],),
        ).fetchone()
        review.handle(self.project, self.tools, "review.set", {
            "candidate_id": second["candidate_id"],
            "revision_id": row["current_revision_id"],
            "expected_state_version": int(row["state_version"]),
            "decision": "rejected",
            "ack": [],
            "mutation_token": "rev-" + uuid.uuid4().hex,
        })
        with self.assertRaises(delivery.ExportError) as ctx:
            delivery.handle(self.project, self.tools, "export.recover", {
                "target": str(target), "work_root": str(work), "kind": "managed",
                "action": "finish",
                "mutation_token": "rec-" + uuid.uuid4().hex,
            })
        self.assertEqual(ctx.exception.code, "AUTHORIZATION_STALE")
        status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target), "work_root": str(work), "kind": "managed",
        })
        self.assertTrue(status["pending"], status)

    def test_managed_initial_publish_then_unchanged_delta(self) -> None:
        dto = self._accepted()
        cid = dto["candidate_id"]
        target, work = self._roots("happy")

        pv = self._preview(cid, target, work)
        _assert_rpc_result("export.preview", pv)
        self.assertEqual(pv["kind"], "managed")
        self.assertEqual(len(pv["items"]), 1)
        item = pv["items"][0]
        self.assertEqual(item["action"], "new")
        self.assertIsNone(item["before"])
        self.assertEqual(pv["count"], 1)
        self.assertEqual(pv["blocked"], [])
        self.assertIsNone(pv["would_create"])

        res = self._start(cid, target, work, pv["preview_hash"])
        _assert_rpc_result("export.start", res)
        self.assertTrue(res["verified"])
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["status"], "ok")

        live_audio = target / item["name"]
        live_side = target / audio_sidecar_name(item["name"])
        self.assertTrue(live_audio.is_file())
        self.assertTrue(live_side.is_file())
        self.assertEqual(sha256_file(live_audio), item["audio_sha256"])
        self.assertEqual(sha256_file(live_side), item["sidecar_sha256"])
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)
        self.assertEqual(manifest["entries"][0]["name"], item["name"])

        # Zweiter Lauf: identische Bytes -> keine sichtbare Aenderung.
        pv2 = self._preview(cid, target, work)
        self.assertEqual(pv2["count"], 0)
        self.assertEqual(pv2["unchanged_count"], 1)
        self.assertEqual(pv2["blocked"], [])
        res2 = self._start(cid, target, work, pv2["preview_hash"])
        _assert_rpc_result("export.start", res2)
        self.assertTrue(res2["verified"])
        self.assertEqual(res2["count"], 0)
        self.assertEqual(res2["status"], "no_changes")
        self.assertEqual(sha256_file(live_audio), item["audio_sha256"])
        self.assertEqual(sha256_file(live_side), item["sidecar_sha256"])

    def test_recovery_finishes_interrupted_managed_publish(self) -> None:
        dto = self._accepted()
        cid = dto["candidate_id"]
        target, work = self._roots("recover-finish")
        pv = self._preview(cid, target, work, mode="full")
        self.assertEqual(pv["count"], 1, pv)
        # Absturz unmittelbar nach der Intent-/Staging-Vorbereitung, bevor
        # sichtbare Dateien veroeffentlicht werden.
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH")):
            with self.assertRaises(RuntimeError):
                self._start(cid, target, work, pv["preview_hash"], mode="full")
        self.assertFalse((target / MANIFEST_NAME).exists())
        pending_status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target),
            "work_root": str(work),
            "kind": "managed",
        })
        _assert_rpc_result("export.status", pending_status)
        self.assertTrue(pending_status["pending"], pending_status)
        self.assertEqual(pending_status["state"], "publishing", pending_status)
        self.assertTrue(pending_status["run_id"], pending_status)
        recovered = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target),
            "work_root": str(work),
            "kind": "managed",
            "action": "finish",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", recovered)
        self.assertTrue(recovered["recovered"], recovered)
        self.assertEqual(recovered["action"], "finish", recovered)
        self.assertEqual(recovered["status"], "ok", recovered)
        self.assertEqual(recovered["entries"], 1, recovered)
        self.assertTrue((target / MANIFEST_NAME).is_file())
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)
        # Die wiederhergestellte Lieferung ist Baseline; Delta meldet no-op.
        after = self._preview(cid, target, work, mode="delta")
        self.assertEqual(after["count"], 0, after)
        self.assertEqual(after["unchanged_count"], 1, after)
        finished_status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target),
            "work_root": str(work),
            "kind": "managed",
        })
        _assert_rpc_result("export.status", finished_status)
        self.assertFalse(finished_status["pending"], finished_status)
        self.assertIsNone(finished_status["run_id"], finished_status)

    def test_recovery_rolls_back_interrupted_managed_publish(self) -> None:
        dto = self._accepted()
        cid = dto["candidate_id"]
        target, work = self._roots("recover-rollback")
        pv = self._preview(cid, target, work, mode="full")
        self.assertEqual(pv["count"], 1, pv)
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH")):
            with self.assertRaises(RuntimeError):
                self._start(cid, target, work, pv["preview_hash"], mode="full")
        self.assertFalse((target / MANIFEST_NAME).exists())
        recovered = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target),
            "work_root": str(work),
            "kind": "managed",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", recovered)
        self.assertTrue(recovered["recovered"], recovered)
        self.assertEqual(recovered["action"], "rollback", recovered)
        self.assertEqual(recovered["status"], "ok", recovered)
        self.assertFalse((target / MANIFEST_NAME).exists())
        after = self._preview(cid, target, work, mode="full")
        self.assertEqual(after["count"], 1, after)

    def test_rollback_after_full_publish_restores_old_manifest(self) -> None:
        first = self._accepted()
        target, work = self._roots("rollback-old-manifest")
        first_pv = self._preview(first["candidate_id"], target, work, mode="full")
        first_result = self._start(first["candidate_id"], target, work,
                                   first_pv["preview_hash"], mode="full")
        _assert_rpc_result("export.start", first_result)
        old_manifest = (target / MANIFEST_NAME).read_bytes()
        old_files = sorted(p.name for p in target.iterdir())

        second = self._accepted()
        ids = [first["candidate_id"], second["candidate_id"]]
        second_pv = delivery.handle(self.project, self.tools, "export.preview", {
            "candidate_ids": ids, "target": str(target), "work_root": str(work),
            "kind": "managed", "mode": "full",
        })
        self.assertGreaterEqual(second_pv["count"], 1, second_pv)
        original = export_managed._publish

        def publish_then_crash(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("SIMULATED_CRASH_AFTER_PUBLISH")

        with patch.object(export_managed, "_publish", side_effect=publish_then_crash):
            with self.assertRaises(RuntimeError):
                delivery.handle(self.project, self.tools, "export.start", {
                    "candidate_ids": ids, "target": str(target),
                    "work_root": str(work), "kind": "managed", "mode": "full",
                    "preview_hash": second_pv["preview_hash"],
                    "mutation_token": "exp-" + uuid.uuid4().hex,
                })
        self.assertTrue((target / MANIFEST_NAME).is_file())
        self.assertNotEqual((target / MANIFEST_NAME).read_bytes(), old_manifest)
        status = delivery.handle(self.project, self.tools, "export.status", {
            "target": str(target), "work_root": str(work), "kind": "managed",
        })
        _assert_rpc_result("export.status", status)
        self.assertTrue(status["pending"], status)
        rolled = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", rolled)
        self.assertEqual(rolled["action"], "rollback", rolled)
        self.assertTrue(rolled["recovered"], rolled)
        self.assertEqual(rolled["status"], "ok", rolled)
        self.assertEqual((target / MANIFEST_NAME).read_bytes(), old_manifest)
        self.assertEqual(sorted(p.name for p in target.iterdir()), old_files)

    def test_rollback_before_visible_publish_keeps_changed_old_pair(self) -> None:
        first = self._accepted()
        cid = first["candidate_id"]
        target, work = self._roots("rollback-before-publish")
        first_pv = self._preview(cid, target, work, mode="full")
        self._start(cid, target, work, first_pv["preview_hash"], mode="full")
        old_manifest = (target / MANIFEST_NAME).read_bytes()
        old_files = sorted(x.name for x in target.iterdir())
        # Neue aktive Revision mit anderem Ausschnitt: Das vorhandene Paar
        # wird dadurch changed und im naechsten Lauf mit `before` erfasst.
        prop = self._editor_commit(
            base_name="Klang", start=int(RATE * 0.10), end=int(RATE * 0.40),
            mode="existing", candidate_id=cid,
            base_revision_id=first["revision_id"],
            expected_state_version=first["state_version"],
        )
        listing = cuts.handle(self.project, self.tools, "proposal.list", {
            "candidate_id": cid,
        })
        prop_row = next(p for p in listing["proposals"]
                        if p["revision_id"] == prop["revision_id"])
        adopted = cuts.handle(self.project, self.tools, "proposal.adopt", {
            "proposal_id": prop_row["proposal_id"],
            "expected_state_version": listing["state_version"],
            "decision": "accepted",
            "ack": sorted(prop_row.get("warnings") or []),
            "mutation_token": "adopt-" + uuid.uuid4().hex,
        })
        self.assertEqual(adopted["decision"], "accepted", adopted)
        second_pv = self._preview(cid, target, work, mode="delta")
        self.assertEqual(second_pv["count"], 1, second_pv)
        with patch.object(export_managed, "_publish",
                          side_effect=RuntimeError("SIMULATED_CRASH_BEFORE_PUBLISH")):
            with self.assertRaises(RuntimeError):
                self._start(cid, target, work, second_pv["preview_hash"], mode="delta")
        self.assertEqual(sorted(x.name for x in target.iterdir()), old_files)
        rolled = delivery.handle(self.project, self.tools, "export.recover", {
            "target": str(target), "work_root": str(work), "kind": "managed",
            "action": "rollback",
            "mutation_token": "rec-" + uuid.uuid4().hex,
        })
        _assert_rpc_result("export.recover", rolled)
        self.assertEqual(rolled["action"], "rollback", rolled)
        self.assertTrue(rolled["recovered"], rolled)
        self.assertEqual(rolled["status"], "ok", rolled)
        self.assertEqual(sorted(x.name for x in target.iterdir()), old_files)
        self.assertEqual((target / MANIFEST_NAME).read_bytes(), old_manifest)

    def test_full_without_changes_is_allowed(self) -> None:
        dto = self._accepted()
        cid = dto["candidate_id"]
        target, work = self._roots("full-nochanges")
        pv = self._preview(cid, target, work, mode="full")
        self.assertEqual(pv["count"], 1, pv)
        first = self._start(cid, target, work, pv["preview_hash"], mode="full")
        self.assertTrue(first["verified"], first)
        # Ein erneuter bewusst vollstaendiger Managed-Export darf ohne
        # Aenderungen nicht als Fehler enden; der Bestand bleibt unveraendert.
        pv2 = self._preview(cid, target, work, mode="full")
        self.assertEqual(pv2["count"], 0, pv2)
        self.assertEqual(pv2["unchanged_count"], 1, pv2)
        again = self._start(cid, target, work, pv2["preview_hash"], mode="full")
        self.assertTrue(again["verified"], again)
        self.assertEqual(again["status"], "no_changes", again)

    def test_foreign_bytes_block_preview(self) -> None:
        dto = self._accepted()
        target, work = self._roots("foreign")
        cid = dto["candidate_id"]
        # Erst ermitteln, welchen Zielnamen das Delta anlegen wuerde, dann dort
        # eine kollidierende fremde Datei platzieren (nicht im Ledger-Baseline).
        probe = self._preview(cid, target, work)
        self.assertEqual(len(probe["items"]), 1)
        dest_name = probe["items"][0]["name"]
        foreign = target / dest_name
        foreign.write_bytes(b"not-managed-audio")
        pv = self._preview(cid, target, work)
        self.assertEqual(pv["count"], 0)
        self.assertEqual(pv["eligible_count"], 0)
        self.assertEqual(len(pv["items"]), 1)
        self.assertEqual(pv["items"][0]["candidate_id"], cid)
        reasons = {r["code"] for b in pv["blocked"]
                   if b.get("candidate_id") == cid for r in b["reasons"]}
        self.assertTrue(reasons, pv["blocked"])
        self.assertIn("foreign_target_file", reasons)
        with self.assertRaises(delivery.ExportError) as ctx:
            self._start(cid, target, work, pv["preview_hash"])
        self.assertEqual(ctx.exception.code, "NOTHING_TO_EXPORT")
        self.assertEqual(foreign.read_bytes(), b"not-managed-audio")
        self.assertFalse((target / MANIFEST_NAME).exists())


if __name__ == "__main__":
    unittest.main()
