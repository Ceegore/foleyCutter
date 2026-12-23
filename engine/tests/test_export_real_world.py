"""Export unter Alltagsbedingungen: echte Handler, echte Dateien, echtes FFmpeg.

Ein Projekt mit drei angenommenen Clips; jeder Test nutzt eigene Zielordner und
stellt geaenderte Entscheidungen und Namen wieder her. Gemockt wird nur, was
sich nicht herbeifuehren laesst (Absturz, volle Platte, Zeitpunkt einer fremden
Datei).
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
import time
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

import jsonschema

from test_vertical import RATE, _Base

from foley_engine import cuts, delivery, export_managed, ledger, rendering, requests, review
from foley_engine.lib import render_media, rpc
from foley_engine.manifest import MANIFEST_NAME, audio_sidecar_name
from foley_engine.store import StoreError

CONTRACT = json.loads((Path(__file__).resolve().parents[1] / "contracts" / "rpc.json")
                      .read_text(encoding="utf-8"))
CRASH = RuntimeError("SIMULATED_CRASH")


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


class _Exports(_Base):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        shared = cls()
        _Base.setUp(shared)
        cls.addClassCleanup(shared.doCleanups)
        shared._import()
        cls._shared = shared
        cls.ids = []
        for name, start, end in cls.CLIPS:
            dto = shared._editor_commit(base_name=name, start=int(RATE * start),
                                        end=int(RATE * end))
            shared._accept(dto, dto["warnings"])
            cls.ids.append(dto["candidate_id"])

    CLIPS: tuple = ()

    def setUp(self) -> None:
        self._base = self._shared._base
        self.project = self._shared.project
        self.names = [self._detail(c)["name"] for c in self.ids]

    def folder(self, tag: str = "t") -> Path:
        path = self._base / f"{tag}-{uuid.uuid4().hex[:8]}"
        path.mkdir()
        return path

    def call(self, method: str, **q) -> dict:
        params = {k: str(v) if isinstance(v, Path) else v for k, v in q.items()}
        kind = params.get("kind")
        jsonschema.Draft202012Validator(CONTRACT[method]["params"]).validate(params)
        result = delivery.handle(self.project, self.tools, method, params)
        jsonschema.Draft202012Validator(CONTRACT[method]["result"]).validate(result)
        self.assertIn(kind, (None, result.get("kind", kind)))
        return result

    def preview(self, ids: list[str], target: Path, kind: str = "folder",
                mode: str = "full", **q) -> dict:
        return self.call("export.preview", candidate_ids=ids, target=target, kind=kind,
                         mode=mode, **q)

    def start(self, pv: dict, ids: list[str], target: Path, kind: str = "folder",
              mode: str = "full", **q) -> dict:
        return self.call("export.start", candidate_ids=ids, target=target, kind=kind,
                         mode=mode, preview_hash=pv["preview_hash"],
                         mutation_token=uuid.uuid4().hex, **q)

    def export(self, ids: list[str], target: Path, kind: str = "folder",
               mode: str = "full", **q) -> dict:
        return self.start(self.preview(ids, target, kind, mode, **q), ids, target, kind,
                          mode, **q)

    def status(self, target: Path, kind: str) -> dict:
        return self.call("export.status", target=target, kind=kind)

    def recover(self, target: Path, kind: str, action: str) -> dict:
        return self.call("export.recover", target=target, kind=kind, action=action,
                         mutation_token=uuid.uuid4().hex)

    def fails(self, code: str, call, *args, **kw) -> delivery.ExportError:
        with self.assertRaises(delivery.ExportError) as ctx:
            call(*args, **kw)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def crash(self, module, name: str, call, *args, after: bool = False, **kw) -> None:
        real = getattr(module, name)

        def boom(*a, **k):
            if after:
                real(*a, **k)
            raise CRASH

        with patch.object(module, name, boom), self.assertRaises(RuntimeError):
            call(*args, **kw)

    def decide(self, cid: str, decision: str) -> None:
        dto = self._detail(cid)
        review.handle(self.project, self.tools, "review.set", {
            "candidate_id": cid, "revision_id": dto["revision_id"],
            "expected_state_version": dto["state_version"], "decision": decision,
            "ack": dto["warnings"] if decision == "accepted" else [],
            "mutation_token": uuid.uuid4().hex})

    @contextlib.contextmanager
    def rejected(self, cid: str):
        self.decide(cid, "rejected")
        try:
            yield
        finally:
            self.decide(cid, "accepted")

    def rename(self, cid: str, stem: str) -> str:
        pv = requests.handle(self.project, self.tools, "naming.preview", {
            "renames": [{"candidate_id": cid, "base_stem": stem}]})
        item, = pv["items"]
        requests.handle(self.project, self.tools, "naming.apply", {
            "preview_hash": pv["preview_hash"], "mutation_token": uuid.uuid4().hex,
            "items": [{"candidate_id": cid, "proposed_name": item["proposed_name"],
                       "expected_state_version": self._detail(cid)["state_version"]}]})
        return cuts._candidate_name(self.project.db, cid)

    @contextlib.contextmanager
    def renamed(self, cid: str, stem: str):
        old = cuts._candidate_name(self.project.db, cid).rsplit("_v", 1)[0]
        try:
            yield self.rename(cid, stem)
        finally:
            self.rename(cid, old)

    def assert_target(self, target: Path, names: list[str], *extra: str) -> None:
        """Files, manifest and verification all describe exactly ``names``."""
        wanted = {n for name in names for n in (name, audio_sidecar_name(name))}
        self.assertEqual(set(_tree(target)), wanted | {MANIFEST_NAME} | set(extra))
        manifest = json.loads((target / MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual(sorted(e["name"] for e in manifest["entries"]), sorted(names))
        report = self.call("export.verify", path=target)
        self.assertEqual((report["status"], report["issues"]), ("ok", []))


class TestManagedTarget(_Exports):
    CLIPS = (("alpha", 0.05, 0.30), ("beta", 0.35, 0.60), ("gamma", 0.65, 0.90))

    def setUp(self) -> None:
        super().setUp()
        self.t, self.w = self.folder("target"), self.folder("work")
        self.q = {"kind": "managed", "work_root": self.w}

    def go(self, ids: list[str], **q) -> dict:
        return self.export(ids, self.t, **{**self.q, **q})

    def look(self, ids: list[str], **q) -> dict:
        return self.preview(ids, self.t, **{**self.q, **q})

    def actions(self, pv: dict) -> dict[str, str]:
        return {i["candidate_id"]: i["action"] for i in pv["items"]}

    # -- 1: foreign files ---------------------------------------------------

    def test_foreign_file_blocks_only_its_own_clip(self) -> None:
        a, b, _c = self.ids
        foreign = self.t / self.names[0]
        foreign.write_bytes(b"FOREIGN")
        pv = self.look([a, b])
        self.assertEqual((pv["count"], len(pv["blocked"])), (1, 1))
        result = self.start(pv, [a, b], self.t, **self.q)
        self.assertEqual((result["status"], result["count"]), ("ok", 1))
        self.assertEqual(foreign.read_bytes(), b"FOREIGN")
        self.assertFalse(self.status(self.t, "managed")["pending"])
        self.assert_target(self.t, [self.names[1]], self.names[0])
        foreign.unlink()
        self.assertEqual(self.go([a, b])["count"], 1)
        self.assert_target(self.t, self.names[:2])

    def test_rollback_leaves_foreign_file_and_frees_target(self) -> None:
        a, b, _c = self.ids
        pv = self.look([a, b])
        self.crash(export_managed, "_publish", self.start, pv, [a, b], self.t, **self.q)
        foreign = self.t / self.names[0]
        foreign.write_bytes(b"FOREIGN")
        self.fails("FOREIGN_BYTES", self.recover, self.t, "managed", "finish")
        self.assertTrue(self.status(self.t, "managed")["pending"])
        rolled = self.recover(self.t, "managed", "rollback")
        self.assertEqual((rolled["status"], rolled["foreign"]), ("ok", [self.names[0]]))
        self.assertEqual(_tree(self.t), {self.names[0]: b"FOREIGN"})
        self.assertFalse(self.status(self.t, "managed")["pending"])
        self.assertEqual(self.go([b])["count"], 1)

    def test_foreign_file_appearing_before_intent_leaves_no_trace(self) -> None:
        real = export_managed._backup_old

        def late(*args):
            (self.t / self.names[0]).write_bytes(b"FOREIGN")
            return real(*args)

        with patch.object(export_managed, "_backup_old", late):
            self.fails("FOREIGN_BYTES", self.go, self.ids)
        self.assertFalse(self.status(self.t, "managed")["pending"])
        self.assertEqual(_tree(self.w), {})
        self.assertEqual(_tree(self.t), {self.names[0]: b"FOREIGN"})

    def test_foreign_manifest_is_never_moved(self) -> None:
        (self.t / MANIFEST_NAME).write_bytes(b'{"game": 1}')
        pv = self.look(self.ids)
        self.assertEqual([x["code"] for x in pv["problems"]], ["MANIFEST_FOREIGN"])
        self.fails("MANIFEST_FOREIGN", self.start, pv, self.ids, self.t, **self.q)
        self.assertEqual(_tree(self.t), {MANIFEST_NAME: b'{"game": 1}'})

    # -- 2: withdrawn / renamed ----------------------------------------------

    def test_rejected_clip_is_withdrawn(self) -> None:
        a, b, _c = self.ids
        self.go([a, b])
        old = (self.t / self.names[1]).read_bytes()
        with self.rejected(b):
            # The UI sends accepted clips only; sending B as well changes nothing.
            for ids in ([a], [a, b]):
                pv = self.look(ids)
                self.assertEqual(self.actions(pv), {a: "unchanged", b: "withdrawn"})
                self.assertEqual((pv["count"], pv["withdrawn_count"], pv["blocked"]), (1, 1, []))
            result = self.start(pv, [a, b], self.t, **self.q)
            self.assertEqual((result["status"], result["count"], result["withdrawn"]),
                             ("ok", 0, 1))
            self.assert_target(self.t, [self.names[0]])
            self.assertIn(old, _tree(self.w).values())
            self.assertEqual(self.go([a])["status"], "no_changes")
        self.assertEqual(self.go([a, b])["count"], 1)
        self.assert_target(self.t, self.names[:2])

    def test_last_clip_can_be_withdrawn_with_empty_selection(self) -> None:
        a = self.ids[0]
        self.go([a])
        with self.rejected(a):
            self.assertEqual(self.go([])["withdrawn"], 1)
            self.assert_target(self.t, [])
            self.assertEqual(self.go([])["status"], "no_changes")
        self.fails("BAD_SELECTION", self.preview, [], self.folder())

    def test_withdrawal_rolls_back_and_finishes(self) -> None:
        a, b, _c = self.ids
        self.go([a, b])
        before = _tree(self.t)
        with self.rejected(b):
            self.crash(export_managed, "_publish", self.go, [a], after=True)
            self.assertNotEqual(_tree(self.t), before)
            rolled = self.recover(self.t, "managed", "rollback")
            self.assertEqual((rolled["foreign"], rolled["not_restored"]), ([], []))
            self.assertEqual(_tree(self.t), before)
            self.crash(export_managed, "_publish", self.go, [a])
            self.assertEqual(self.recover(self.t, "managed", "finish")["status"], "ok")
            self.assert_target(self.t, [self.names[0]])
            self.assertEqual(self.go([a])["status"], "no_changes")

    def test_finish_refuses_withdrawal_after_new_approval(self) -> None:
        a, b, _c = self.ids
        self.go([a, b])
        with self.rejected(b):
            self.crash(export_managed, "_publish", self.go, [a])
        self.fails("AUTHORIZATION_STALE", self.recover, self.t, "managed", "finish")
        self.recover(self.t, "managed", "rollback")
        self.assert_target(self.t, self.names[:2])

    def test_rename_takes_effect_and_retires_old_name(self) -> None:
        a, b, _c = self.ids
        self.go([a, b])
        audio = (self.t / self.names[0]).read_bytes()
        with self.renamed(a, "door_slam") as new:
            self.assertTrue(new.startswith("door_slam_v"))
            self.assertEqual(self.actions(self.look([a, b])), {a: "renamed", b: "unchanged"})
            self.assertEqual(self.go([a, b])["count"], 1)
            self.assert_target(self.t, [new, self.names[1]])
            self.assertEqual((self.t / new).read_bytes(), audio)
            for kind in ("folder", "zip"):
                plain = self.folder(kind)
                done = plain / self.export([a], plain, kind)["name"]
                self.assertEqual(delivery.verify_export(done)["status"], "ok")
                members = set(zipfile.ZipFile(done).namelist()) if kind == "zip" \
                    else set(_tree(done))
                self.assertEqual(members, {new, audio_sidecar_name(new), MANIFEST_NAME})

    def test_swapped_names_and_interruptions(self) -> None:
        a, b, _c = self.ids
        self.go([a, b])
        before = _tree(self.t)
        swap = {a: self.names[1], b: self.names[0]}
        with patch.object(delivery, "_export_name", lambda _p, cid: swap[cid]):
            real = export_managed._publish_no_replace
            calls = []

            def third(src, dst):
                calls.append(dst)
                if len(calls) == 3:
                    raise CRASH
                return real(src, dst)

            for action in ("rollback", "finish"):
                calls.clear()
                with patch.object(export_managed, "_publish_no_replace", third), \
                        self.assertRaises(RuntimeError):
                    self.go([a, b])
                result = self.recover(self.t, "managed", action)
                self.assertEqual((result["status"], result["foreign"]), ("ok", []))
                if action == "rollback":
                    self.assertEqual(_tree(self.t), before)
            self.assert_target(self.t, self.names[:2])
            self.assertEqual((self.t / self.names[1]).read_bytes(), before[self.names[0]])
            self.assertEqual(self.go([a, b])["status"], "no_changes")

    # -- 4: manifest ----------------------------------------------------------

    def test_manifest_describes_whole_stock(self) -> None:
        a, b, c = self.ids
        self.go([a, b])
        self.assertEqual(self.go([c])["count"], 1)
        self.assert_target(self.t, self.names)

    def test_lost_or_outdated_manifest_is_rewritten(self) -> None:
        self.go(self.ids)
        path = self.t / MANIFEST_NAME
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["entries"] = doc["entries"][:1]  # as written by earlier versions
        for damage, state in ((lambda: path.write_text(json.dumps(doc)), "outdated"),
                              (path.unlink, "missing")):
            damage()
            pv = self.look(self.ids)
            self.assertEqual((pv["count"], pv["manifest_state"]), (0, state))
            result = self.start(pv, self.ids, self.t, **self.q)
            self.assertEqual((result["status"], result["count"]), ("ok", 0))
            self.assert_target(self.t, self.names)

    # -- 8: work root ---------------------------------------------------------

    def test_other_or_no_work_root_keeps_the_target(self) -> None:
        a, b, c = self.ids
        self.go([a])
        pv = self.look([a], work_root=self.folder("work2"))
        self.assertEqual((self.actions(pv), pv["blocked"]), ({a: "unchanged"}, []))
        self.go([a, b], work_root=self.folder("work3"))
        # Omitted: the last one used for this target is taken.
        pv = self.preview(self.ids, self.t, "managed")
        self.assertTrue(pv["work_root_remembered"])
        self.assertEqual(self.start(pv, self.ids, self.t, "managed")["count"], 1)
        self.assert_target(self.t, self.names)
        self.assertTrue(self.status(self.t, "managed")["work_root_remembered"])
        fresh = self.folder("fresh")
        self.fails("BAD_WORK_ROOT", self.start, self.preview([c], fresh, "managed"),
                   [c], fresh, "managed")

    def test_target_stored_under_old_identity_is_taken_over(self) -> None:
        a, b, _c = self.ids
        self.go([a])
        old = export_managed._target_token(self.t, self.w)
        with self.project.transaction():
            self.project.db.execute(
                "UPDATE delivery_target SET canonical_root_ref=? WHERE canonical_root_ref=?",
                (old, export_managed._target_token(self.t)))
        self.assertEqual(self.actions(self.look([a, b])), {a: "unchanged", b: "new"})
        self.go([a, b])
        self.assert_target(self.t, self.names[:2])
        rows = self.project.db.execute(
            "SELECT COUNT(*) FROM delivery_target WHERE canonical_root_ref IN (?,?)",
            (old, export_managed._target_token(self.t))).fetchone()
        self.assertEqual(rows[0], 1)

    def test_recovery_uses_the_interrupted_runs_work_root(self) -> None:
        self.crash(export_managed, "_publish", self.go, self.ids[:1])
        result = self.call("export.recover", kind="managed", target=self.t,
                           work_root=self.folder("work2"), action="finish",
                           mutation_token=uuid.uuid4().hex)
        self.assertEqual(result["status"], "ok")
        self.assert_target(self.t, self.names[:1])

    # -- 9: missing halves ------------------------------------------------------

    def test_missing_half_is_repaired(self) -> None:
        a, b, _c = self.ids
        self.go([a, b])
        for gone in (audio_sidecar_name(self.names[0]), self.names[0]):
            (self.t / gone).unlink()
            damaged = _tree(self.t)
            pv = self.look([a, b])
            self.assertEqual(self.actions(pv), {a: "changed", b: "unchanged"})
            self.assertEqual(pv["items"][0]["before"]["state"], "partial")
            self.crash(export_managed, "_publish", self.go, [a, b], after=True)
            self.recover(self.t, "managed", "rollback")
            self.assertEqual(_tree(self.t), damaged)
            self.assertEqual(self.go([a, b])["count"], 1)
            self.assert_target(self.t, self.names[:2])

    def test_edited_file_blocks_only_its_clip(self) -> None:
        a, b, c = self.ids
        self.go([a, b])
        (self.t / self.names[0]).write_bytes(b"edited in the DAW")
        pv = self.look(self.ids)
        self.assertEqual([x["reasons"][0]["code"] for x in pv["blocked"]],
                         ["foreign_or_changed"])
        self.assertEqual(self.start(pv, self.ids, self.t, **self.q)["count"], 1)
        self.assertEqual((self.t / self.names[0]).read_bytes(), b"edited in the DAW")
        self.assertFalse(self.status(self.t, "managed")["pending"])

    # -- 10: locked file ----------------------------------------------------------

    @unittest.skipUnless(os.name == "nt", "Dateisperren gibt es nur unter Windows")
    def test_locked_live_file_changes_nothing(self) -> None:
        a, b, _c = self.ids
        self.go([a, b])
        before = _tree(self.t)
        with self.rejected(b), patch.object(delivery, "_RETRY_DELAYS", (0.01,)):
            with open(self.t / self.names[1], "rb"):
                error = self.fails("TARGET_LOCKED", self.go, [a])
            self.assertIn(self.names[1], str(error))
            self.assertEqual(_tree(self.t), before)
            self.assertFalse(self.status(self.t, "managed")["pending"])
            self.assertEqual(self.go([a])["withdrawn"], 1)


class TestFolderAndZip(_Exports):
    CLIPS = (("x" * 118, 0.05, 0.30), ("beta", 0.35, 0.60), ("gamma", 0.65, 0.90))

    # -- 3: reasons ---------------------------------------------------------------

    def test_real_reason_is_reported_and_others_continue(self) -> None:
        a, b, c = self.ids
        audio = self.project.root / self.project.db.execute(
            "SELECT a.relative_audio_path FROM candidate c JOIN artifact a "
            "ON a.owner_id=c.current_revision_id WHERE c.id=?", (a,)).fetchone()[0]
        raw = audio.read_bytes()
        real = rendering.verify_artifact
        slow = self.project.db.execute(
            "SELECT a.id FROM candidate c JOIN artifact a ON a.owner_id=c.current_revision_id "
            "WHERE c.id=?", (b,)).fetchone()[0]

        def verify(p, tools, artifact_id):
            if artifact_id == slow:
                raise subprocess.TimeoutExpired("ffmpeg", 180)
            return real(p, tools, artifact_id)

        delivery._VERIFIED.clear()
        target = self.folder()
        try:
            audio.write_bytes(raw[:-3] + b"\x01\x02\x03")
            with patch.object(rendering, "verify_artifact", verify):
                pv = self.preview(self.ids, target)
        finally:
            audio.write_bytes(raw)
        self.assertEqual({x["candidate_id"]: x["reasons"][0]["code"] for x in pv["blocked"]},
                         {a: "HASH_MISMATCH", b: "VERIFY_TIMEOUT"})
        self.assertEqual(pv["count"], 1)

    def test_clip_from_other_engine_build_is_exportable(self) -> None:
        info = render_media.tool_info(self.tools["ffmpeg"], self.tools["ffprobe"])
        delivery._VERIFIED.clear()
        target = self.folder()
        with patch.object(render_media, "tool_info", lambda *_a: {**info, "numpy": "9.9"}):
            pv = self.preview(self.ids, target)
            self.assertEqual({i["recipe_replay"] for i in pv["items"]}, {"other_build"})
            self.assertEqual(self.start(pv, self.ids, target)["count"], 3)
        delivery._VERIFIED.clear()
        self.assertEqual({i["recipe_replay"] for i in self.preview(self.ids, target)["items"]},
                         {"pass"})

    # -- 5: names -------------------------------------------------------------------

    def test_longest_name_exports_everywhere(self) -> None:
        a, name = self.ids[0], self.names[0]
        self.assertEqual(len(name), 104)
        for kind in ("folder", "zip"):
            target = self.folder(kind)
            done = target / self.export([a], target, kind)["name"]
            self.assertEqual(delivery.verify_export(done)["status"], "ok")
        target = self.folder()
        self.export([a], target, "managed", work_root=self.folder("work"))
        self.assert_target(target, [name])

    # -- 6/7: ZIP name ----------------------------------------------------------------

    def test_taken_zip_name_is_announced_with_a_free_one(self) -> None:
        target = self.folder()
        self.assertEqual(self.export(self.ids, target, "zip", zip_name="export.zip")["count"], 3)
        first = (target / "export.zip").read_bytes()
        names = ["export.zip"]
        for _ in range(2):
            pv = self.preview(self.ids, target, "zip", zip_name="export.zip")
            problem, = pv["problems"]
            self.assertEqual(problem["code"], "TARGET_NAME_TAKEN")
            self.fails("TARGET_NAME_TAKEN", self.start, pv, self.ids, target, "zip",
                       zip_name="export.zip")
            names.append(self.export(self.ids, target, "zip",
                                     zip_name=problem["suggestion"])["name"])
        self.assertEqual(len(set(names)), 3)
        self.assertEqual({p.name for p in target.iterdir()}, set(names))
        self.assertEqual((target / "export.zip").read_bytes(), first)

    def test_zip_name_taken_during_publish_does_not_block_target(self) -> None:
        target = self.folder()
        real = delivery._publish_no_replace

        def race(staged, final, *, kind):
            final.write_bytes(b"foreign")
            return real(staged, final, kind=kind)

        with patch.object(delivery, "_publish_no_replace", race):
            self.fails("TARGET_EXISTS", self.export, self.ids, target, "zip", zip_name="x.zip")
        self.assertFalse(self.status(target, "zip")["pending"])
        self.assertEqual(_tree(target), {"x.zip": b"foreign"})
        self.assertEqual(self.export(self.ids, target, "zip", zip_name="y.zip")["count"], 3)

    def test_rollback_when_final_name_holds_foreign_file(self) -> None:
        target = self.folder()
        self.crash(delivery, "_publish_no_replace", self.export, self.ids, target, "zip",
                   zip_name="x.zip")
        (target / "x.zip").write_bytes(b"foreign")
        self.assertEqual(self.recover(target, "zip", "finish")["status"], "invalid")
        rolled = self.recover(target, "zip", "rollback")
        self.assertEqual((rolled["status"], rolled["foreign"]), ("ok", ["x.zip"]))
        self.assertEqual(_tree(target), {"x.zip": b"foreign"})
        self.assertFalse(self.status(target, "zip")["pending"])

    def test_zip_name_limits(self) -> None:
        target = self.folder()
        self.assertTrue(delivery._long_paths_enabled() in (True, False))
        name = "y" * 251 + ".zip"
        pv = self.preview(self.ids[1:2], target, "zip", zip_name=name)
        if pv["problems"]:
            self.fails("PATH_TOO_LONG", self.start, pv, self.ids[1:2], target, "zip",
                       zip_name=name)
        else:
            self.assertEqual(self.start(pv, self.ids[1:2], target, "zip",
                                        zip_name=name)["name"], name)
        for bad in ("NUL.zip", "aux.zip", "\U0001f3b5" * 200 + ".zip"):
            self.fails("BAD_ZIP_NAME", self.preview, self.ids, target, "zip", zip_name=bad)
        with patch.object(delivery, "_long_paths_enabled", lambda: False):
            deep = self.folder("d" * 100)
            pv = self.preview(self.ids, deep)
            self.assertEqual([x["code"] for x in pv["problems"]], ["PATH_TOO_LONG"])
            self.fails("PATH_TOO_LONG", self.start, pv, self.ids, deep)
            self.assertEqual(_tree(deep), {})

    # -- 9: delta ---------------------------------------------------------------------

    def test_delta_sees_damaged_deliveries(self) -> None:
        a, b, c = self.ids
        target = self.folder()
        run = target / self.export(self.ids, target)["name"]
        self.assertEqual(self.preview(self.ids, target, mode="delta")["count"], 0)
        (run / audio_sidecar_name(self.names[1])).unlink()
        pv = self.preview(self.ids, target, mode="delta")
        self.assertEqual({i["candidate_id"]: i["action"] for i in pv["items"]},
                         {a: "unchanged", b: "changed", c: "unchanged"})
        self.assertEqual(self.start(pv, self.ids, target, mode="delta")["count"], 1)

        zipped = self.folder()
        archive = zipped / self.export(self.ids, zipped, "zip")["name"]
        self.assertEqual(self.preview(self.ids, zipped, "zip", "delta")["count"], 0)
        with zipfile.ZipFile(archive) as z:
            offset = z.getinfo(self.names[1]).header_offset
        raw = bytearray(archive.read_bytes())
        raw[offset + 3000] ^= 1
        archive.write_bytes(raw)
        pv = self.preview(self.ids, zipped, "zip", "delta")
        self.assertEqual([i["candidate_id"] for i in pv["items"] if i["action"] == "changed"], [b])

    # -- 10: failures --------------------------------------------------------------------

    def test_disk_full_leaves_nothing(self) -> None:
        real, calls = delivery._copy_hashing, []

        def full(src, dst):
            calls.append(dst)
            if len(calls) == 3:
                Path(dst).write_bytes(b"RIFFpartial")
                raise OSError(28, "No space left on device")
            return real(src, dst)

        for kind in ("folder", "zip"):
            calls.clear()
            target = self.folder()
            with patch.object(delivery, "_copy_hashing", full):
                error = self.fails("DISK_FULL", self.export, self.ids, target, kind)
            self.assertIn("Speicherplatz", str(error))
            self.assertEqual(list(target.iterdir()), [])
        # The controller forwards code and message only for this error family.
        self.assertIsInstance(error, StoreError)

    @unittest.skipUnless(os.name == "nt", "Dateisperren gibt es nur unter Windows")
    def test_locked_staging_is_retried_then_cleaned(self) -> None:
        real = delivery._publish_no_replace

        def locked_for(seconds):
            def publish(staged, final, *, kind):
                handle = open(next(Path(staged).glob("*.wav")), "rb")
                timer = threading.Timer(seconds, handle.close)
                timer.start()
                try:
                    return real(staged, final, kind=kind)
                finally:
                    handle.close()
            return publish

        target = self.folder()
        with patch.object(delivery, "_publish_no_replace", locked_for(0.2)):
            self.assertEqual(self.export(self.ids, target)["status"], "ok")
        target = self.folder()
        started = time.monotonic()
        with patch.object(delivery, "_publish_no_replace", locked_for(600)), \
                patch.object(delivery, "_RETRY_DELAYS", (0.01, 0.01)):
            self.fails("TARGET_LOCKED", self.export, self.ids, target)
        self.assertLess(time.monotonic() - started, 300)
        self.assertEqual(list(target.iterdir()), [])
        self.assertFalse(self.status(target, "folder")["pending"])

    # -- 12: verify ------------------------------------------------------------------------

    def test_extra_files_are_warnings(self) -> None:
        target = self.folder()
        run = target / self.export(self.ids, target)["name"]
        extras = [".DS_Store", "Meine Notiz.txt", "Thumbs.db", self.names[1] + ".reapeaks",
                  "sub/T\u00fcr.txt"]
        (run / "sub").mkdir()
        for name in extras:
            (run / name).write_bytes(b"x")
        report = self.call("export.verify", path=run)
        self.assertEqual((report["status"], report["issues"]), ("ok", []))
        self.assertEqual(sorted(w["name"] for w in report["warnings"]), sorted(extras))
        self.assertEqual({w["code"] for w in report["warnings"]}, {"unexpected_member"})
        for number in range(250):
            (run / f"n{number}.tmp").write_bytes(b"")
        (run / self.names[1]).unlink()
        report = self.call("export.verify", path=run)
        self.assertEqual((report["status"], report["issues"]),
                         ("invalid", [{"code": "missing_member", "name": self.names[1]}]))
        self.assertEqual((len(report["warnings"]), report["warnings_total"]), (200, 255))

    # -- 11: process launches / large selections ----------------------------------------------

    def test_each_clip_is_verified_once(self) -> None:
        delivery._VERIFIED.clear()
        real, launches = subprocess.run, []

        def counting(*args, **kw):
            launches.append(args[0])
            return real(*args, **kw)

        target = self.folder()
        with patch.object(subprocess, "run", counting):
            pv = self.preview(self.ids, target)
            first = len(launches)
            self.assertEqual(self.start(pv, self.ids, target)["count"], 3)
        self.assertLessEqual(first, 2 * len(self.ids) + 2)
        self.assertEqual(len(launches), first)

    def test_thousands_of_clips_are_paged_not_truncated(self) -> None:
        ids = [str(uuid.uuid4()) for _ in range(4000)] + self.ids
        target = self.folder()
        pv = self.preview(ids, target)
        self.assertEqual((pv["selected_count"], pv["count"]), (4003, 3))
        self.assertEqual((pv["blocked_total"], len(pv["blocked"]), pv["items_total"]),
                         (4000, 250, 3))
        rpc.encode_message({"v": 1, "type": "response", "id": "1", "result": pv})
        last = self.preview(ids, target, item_offset=3990, item_limit=100)
        self.assertEqual((len(last["blocked"]), last["preview_hash"]), (10, pv["preview_hash"]))
        self.assertEqual(self.start(pv, ids, target)["count"], 3)

    def test_largest_run_fits_the_ledger(self) -> None:
        item = self.preview(self.ids[:1], self.folder())["items"][0]
        members = {f"{n}-{item['name']}": {"size_bytes": 1, "sha256": "a" * 64}
                   for n in range(20_000)}
        raw, _digest = ledger.encode({"entries_new": [item] * 10_000, "members": members,
                                      "candidate_ids": [item["candidate_id"]] * 10_000})
        self.assertGreater(len(raw), 8 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
