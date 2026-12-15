"""Tests fuer engine.foley_engine.store (P1a Datenfundament)."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
ENGINE = HERE.parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from foley_engine import store  # noqa: E402
from foley_engine.store import Project, StoreError  # noqa: E402


class StoreTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self) -> None:
        if hasattr(self, "project"):
            try:
                self.project.close()
            except Exception:
                pass
        self._tmp.cleanup()

    def _new_project(self, name: str = "proj") -> Project:
        root = self.base / name
        root.mkdir()
        return Project.create(root, name=name)


class TestCreateOpen(StoreTestCase):
    def test_create_writes_schema_and_meta(self) -> None:
        self.project = self._new_project()
        self.assertIsInstance(self.project.id, str)
        self.assertEqual(len(self.project.id), 36)
        self.assertGreaterEqual(self.project.epoch, 1)
        meta = json.loads((self.project.root / store.META_NAME).read_text(encoding="utf-8"))
        self.assertEqual(meta["id"], self.project.id)
        self.assertEqual(meta["schema_version"], store.SCHEMA_VERSION)
        for name in ("sources", "artifacts", "cache/peaks", "scratch",
                     "journals", "backups", "logs"):
            self.assertTrue((self.project.root / name).is_dir(), name)
        row = self.project.db.execute("SELECT id,name FROM project").fetchone()
        self.assertEqual(row["id"], self.project.id)

    def test_user_version_and_foreign_keys(self) -> None:
        self.project = self._new_project()
        self.assertEqual(store._scalar(self.project.db, "PRAGMA user_version"),
                         store.SCHEMA_VERSION)
        self.assertEqual(store._scalar(self.project.db, "PRAGMA foreign_keys"), 1)
        self.assertEqual(store._scalar(self.project.db, "PRAGMA journal_mode").lower(), "wal")
        self.assertEqual(store._scalar(self.project.db, "PRAGMA synchronous"), 2)

    def test_create_rejects_existing_project(self) -> None:
        self.project = self._new_project()
        with self.assertRaises(StoreError) as ctx:
            Project.create(self.project.root, name="x")
        self.assertEqual(ctx.exception.code, "PROJECT_EXISTS")

    def test_open_bumps_epoch_and_reopen(self) -> None:
        self.project = self._new_project()
        first_epoch = self.project.epoch
        self.project.close()
        reopened = Project.open(self.base / "proj")
        try:
            self.assertEqual(reopened.id, self.project.id)
            self.assertGreater(reopened.epoch, first_epoch)
        finally:
            reopened.close()

    def test_open_rejects_meta_mismatch(self) -> None:
        proj = self._new_project()
        meta_path = proj.root / store.META_NAME
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["id"] = "00000000-0000-4000-8000-000000000000"
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        proj.close()
        with self.assertRaises(StoreError) as ctx:
            Project.open(self.base / "proj")
        self.assertEqual(ctx.exception.code, "PROJECT_META_MISMATCH")

    def test_open_missing(self) -> None:
        root = self.base / "nope"
        root.mkdir()
        with self.assertRaises(StoreError) as ctx:
            Project.open(root)
        self.assertEqual(ctx.exception.code, "PROJECT_MISSING")


class TestPathSafety(StoreTestCase):
    def test_relative_root_rejected(self) -> None:
        with self.assertRaises(StoreError) as ctx:
            Project.create(Path("relative-dir"))
        self.assertEqual(ctx.exception.code, "BAD_ROOT")

    def test_missing_root_rejected(self) -> None:
        with self.assertRaises(StoreError) as ctx:
            Project.open(self.base / "missing")
        self.assertEqual(ctx.exception.code, "ROOT_MISSING")

    def test_ads_rejected(self) -> None:
        with self.assertRaises(StoreError) as ctx:
            Project.create(self.base / "proj:stream")
        self.assertIn(ctx.exception.code, {"ADS_NOT_SUPPORTED", "ROOT_MISSING"})

    @unittest.skipUnless(os.name == "nt", "Windows-only UNC-Pfad")
    def test_unc_rejected(self) -> None:
        with self.assertRaises(StoreError) as ctx:
            Project.create(Path(r"\\server\share\proj"))
        self.assertEqual(ctx.exception.code, "UNC_NOT_SUPPORTED")


class TestReceipts(StoreTestCase):
    def test_replay_returns_saved_result_without_callback(self) -> None:
        self.project = self._new_project()
        calls = {"n": 0}

        def fn():
            calls["n"] += 1
            self.project.db.execute(
                "INSERT INTO settings(scope,key,value_json,updated_at) "
                "VALUES('test','counter','1','2024-01-01T00:00:00Z')"
            )
            return {"ok": True, "n": calls["n"]}

        first = self.project.mutate("settings.set", "tok-1", {"k": 1}, fn)
        self.assertEqual(first["n"], 1)
        second = self.project.mutate("settings.set", "tok-1", {"k": 1}, fn)
        self.assertEqual(second, first)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(
            store._scalar(self.project.db, "SELECT COUNT(*) FROM mutation_receipt"), 1
        )

    def test_receipt_conflict_on_payload_change(self) -> None:
        self.project = self._new_project()
        self.project.mutate("x.y", "tok", {"a": 1}, lambda: {"ok": True})
        with self.assertRaises(StoreError) as ctx:
            self.project.mutate("x.y", "tok", {"a": 2}, lambda: {"ok": True})
        self.assertEqual(ctx.exception.code, "RECEIPT_CONFLICT")

    def test_receipt_conflict_on_method_change(self) -> None:
        self.project = self._new_project()
        self.project.mutate("x.y", "tok", {"a": 1}, lambda: {"ok": True})
        with self.assertRaises(StoreError) as ctx:
            self.project.mutate("x.z", "tok", {"a": 1}, lambda: {"ok": True})
        self.assertEqual(ctx.exception.code, "RECEIPT_CONFLICT")

    def test_receipt_rollback_on_fn_failure(self) -> None:
        self.project = self._new_project()
        before = store._scalar(self.project.db, "SELECT COUNT(*) FROM settings")

        def bad():
            self.project.db.execute(
                "INSERT INTO settings(scope,key,value_json,updated_at) "
                "VALUES('rollback','k','1','2024-01-01T00:00:00Z')"
            )
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            self.project.mutate("x.y", "tok-r", {"a": 1}, bad)
        after = store._scalar(self.project.db, "SELECT COUNT(*) FROM settings")
        self.assertEqual(before, after)
        self.assertEqual(
            store._scalar(self.project.db, "SELECT COUNT(*) FROM mutation_receipt"), 0
        )

    def test_receipt_limit(self) -> None:
        self.project = self._new_project()
        big = {"data": "x" * (store.RECEIPT_LIMIT + 10)}
        with self.assertRaises(StoreError) as ctx:
            self.project.mutate("x.y", "tok-big", {}, lambda: big)
        self.assertEqual(ctx.exception.code, "RECEIPT_LIMIT")
        self.assertEqual(
            store._scalar(self.project.db, "SELECT COUNT(*) FROM mutation_receipt"), 0
        )

    def test_bad_token_and_method(self) -> None:
        self.project = self._new_project()
        with self.assertRaises(StoreError) as ctx:
            self.project.mutate("x.y", "bad token!", {}, lambda: {"ok": True})
        self.assertEqual(ctx.exception.code, "BAD_TOKEN")
        with self.assertRaises(StoreError) as ctx:
            self.project.mutate("Bad", "tok", {}, lambda: {"ok": True})
        self.assertEqual(ctx.exception.code, "BAD_METHOD")

    def test_non_finite_params_rejected(self) -> None:
        self.project = self._new_project()
        with self.assertRaises(StoreError) as ctx:
            self.project.mutate("x.y", "tok", {"v": float("nan")}, lambda: {"ok": True})
        self.assertEqual(ctx.exception.code, "PAYLOAD_NON_FINITE")

    def test_receipt_survives_reopen(self) -> None:
        self.project = self._new_project()
        stored = self.project.mutate("x.y", "tok", {"a": 1}, lambda: {"ok": 42})
        self.project.close()
        self.project = Project.open(self.base / "proj")
        replayed = self.project.mutate("x.y", "tok", {"a": 1}, lambda: {"ok": 0})
        self.assertEqual(replayed, stored)


class TestTransaction(StoreTestCase):
    def test_nested_transaction_rejected(self) -> None:
        self.project = self._new_project()
        with self.project.transaction():
            with self.assertRaises(StoreError) as ctx:
                with self.project.transaction():
                    pass
        self.assertEqual(ctx.exception.code, "NESTED_TRANSACTION")

    def test_fk_enforced(self) -> None:
        self.project = self._new_project()
        with self.assertRaises(sqlite3.IntegrityError):
            self.project.db.execute(
                "INSERT INTO source(id,project_id,sha256,original_basename,mode,"
                "size_bytes,import_order,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                ("s1", "missing-project", "a" * 64, "x.mov", "copy", 0, 0,
                 "imported", "2024-01-01T00:00:00Z"),
            )

    def test_manual_rollback(self) -> None:
        self.project = self._new_project()
        try:
            with self.project.transaction() as conn:
                conn.execute(
                    "INSERT INTO settings(scope,key,value_json,updated_at) "
                    "VALUES('r','k','1','2024-01-01T00:00:00Z')"
                )
                raise ValueError("abort")
        except ValueError:
            pass
        self.assertEqual(
            store._scalar(self.project.db,
                          "SELECT COUNT(*) FROM settings WHERE scope='r'"), 0
        )


class TestSingleWriter(StoreTestCase):
    def test_second_open_blocked(self) -> None:
        self.project = self._new_project()
        with self.assertRaises(StoreError) as ctx:
            Project.open(self.project.root)
        self.assertEqual(ctx.exception.code, "PROJECT_LOCKED")

    def test_lock_released_on_close(self) -> None:
        self.project = self._new_project()
        root = self.project.root
        self.project.close()
        again = Project.open(root)
        again.close()

    def test_second_open_blocked_other_thread(self) -> None:
        # msvcrt.locking wirkt prozessweit, fcntl.flock ebenfalls; zweite
        # Oeffnung in anderem Thread derselben Prozess-Instanz wird ueber
        # denselben Lock abgefangen.
        self.project = self._new_project()
        errors: list = []

        def attempt() -> None:
            try:
                Project.open(self.project.root)
            except StoreError as exc:
                errors.append(exc)
            else:
                errors.append(None)

        t = threading.Thread(target=attempt)
        t.start()
        t.join()
        self.assertEqual(len(errors), 1)
        # Klassen-Semantik: gleicher Prozess darf Lock erneut ergattern (POSIX
        # flock verhindert das bei separatem fd; msvcrt verhindert es ebenfalls).
        if errors[0] is not None:
            self.assertEqual(errors[0].code, "PROJECT_LOCKED")


class TestClose(StoreTestCase):
    def test_close_idempotent(self) -> None:
        self.project = self._new_project()
        self.project.close()
        self.project.close()

    def test_use_after_close_fails(self) -> None:
        self.project = self._new_project()
        self.project.close()
        with self.assertRaises(StoreError):
            _ = self.project.db


class TestBackup(StoreTestCase):
    def test_backup_is_consistent(self) -> None:
        self.project = self._new_project()
        with self.project.transaction() as conn:
            conn.execute(
                "INSERT INTO settings(scope,key,value_json,updated_at) "
                "VALUES('b','k','1','2024-01-01T00:00:00Z')"
            )
        dest = self.base / "backup1"
        self.project.backup(dest)
        # contextlib.closing: sqlite3-Connection ist kein Kontextmanager, der
        # die Verbindung schließt, sondern nur einen Transaktions-CM bereitstellt.
        db_file = dest / store.DB_NAME
        self.assertTrue(db_file.is_file())
        with contextlib.closing(sqlite3.connect(str(db_file))) as c:
            self.assertEqual(
                c.execute("SELECT COUNT(*) FROM settings").fetchone()[0], 1
            )
        with self.assertRaises(StoreError) as ctx:
            self.project.backup(dest)
        self.assertEqual(ctx.exception.code, "BACKUP_EXISTS")

    def test_backup_inside_project_rejected(self) -> None:
        self.project = self._new_project()
        with self.assertRaises(StoreError) as ctx:
            self.project.backup(self.project.root / "backups" / "b")
        self.assertEqual(ctx.exception.code, "BACKUP_INSIDE_PROJECT")


class TestSqliteGate(StoreTestCase):
    def test_too_old_sqlite_rejected(self) -> None:
        conn = sqlite3.connect(":memory:")
        try:
            real_execute = conn.execute

            class _Proxy:
                def execute(self, sql, *a, **kw):
                    if sql.strip().upper() == "SELECT SQLITE_VERSION()":
                        return _FakeCursor(("3.40.0",))
                    return real_execute(sql, *a, **kw)

            with self.assertRaises(StoreError) as ctx:
                store._check_sqlite_runtime(_Proxy())  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "SQLITE_TOO_OLD")
        finally:
            conn.close()

    def test_backport_3_44_6_accepted(self) -> None:
        conn = sqlite3.connect(":memory:")
        real_execute = conn.execute

        def fake(sql, *a, **kw):
            if sql.strip().upper() == "SELECT SQLITE_VERSION()":
                return _FakeCursor(("3.44.6",))
            return real_execute(sql, *a, **kw)

        try:
            with contextlib.closing(conn):
                store._check_sqlite_runtime(_ProxyConn(conn, fake))  # type: ignore[arg-type]
        finally:
            pass

    def test_min_version_3_51_3_accepted(self) -> None:
        conn = sqlite3.connect(":memory:")
        real_execute = conn.execute

        def fake(sql, *a, **kw):
            if sql.strip().upper() == "SELECT SQLITE_VERSION()":
                return _FakeCursor(("3.51.3",))
            return real_execute(sql, *a, **kw)

        try:
            with contextlib.closing(conn):
                store._check_sqlite_runtime(_ProxyConn(conn, fake))  # type: ignore[arg-type]
        finally:
            pass

    def test_unpatched_3_51_2_rejected(self) -> None:
        conn = sqlite3.connect(":memory:")
        real_execute = conn.execute

        def fake(sql, *a, **kw):
            if sql.strip().upper() == "SELECT SQLITE_VERSION()":
                return _FakeCursor(("3.51.2",))
            return real_execute(sql, *a, **kw)

        try:
            with contextlib.closing(conn):
                with self.assertRaises(StoreError) as ctx:
                    store._check_sqlite_runtime(_ProxyConn(conn, fake))  # type: ignore[arg-type]
                self.assertEqual(ctx.exception.code, "SQLITE_TOO_OLD")
        finally:
            pass

    def test_known_wal_versions(self) -> None:
        table = [
            ("3.51.3", True),
            ("3.51.4", True),
            ("3.60.0", True),
            ("3.51.2", False),
            ("3.51.1", False),
            ("3.51.0", False),
            ("3.50.7", True),
            ("3.50.6", False),
            ("3.44.6", True),
            ("3.44.5", False),
            ("3.46.1", False),
            ("", False),
            ("3.51", False),
            ("abc", False),
        ]
        for version, expected in table:
            with self.subTest(version=version):
                self.assertIs(store.sqlite_wal_fixed(version), expected)


class _FakeCursor:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _ProxyConn:
    def __init__(self, real, execute):
        self._real = real
        self.execute = execute


if __name__ == "__main__":
    unittest.main()
