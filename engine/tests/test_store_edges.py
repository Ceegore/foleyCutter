"""Edge-/Fehlerpfadtests fuer foley_engine.store.

Ergaenzt ``test_store.py`` um Sicherheits- und Fehlerpfade: Reparse-Punkte,
UNC/ADS, Locking, SQLite-Runtime-Gate, Migrationen, Create/Open/Backup/Mutate-
Fehler, Receipt-Validierung und Store-Hilfsfunktionen.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import stat
import sys
import types
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import store
from foley_engine.store import Project, StoreError


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    p = Project.create(root, name="proj")
    yield p
    with contextlib.suppress(Exception):
        p.close()


def _closed_project(tmp_path, name="proj"):
    root = tmp_path / name
    root.mkdir()
    p = Project.create(root, name=name)
    p.close()
    return root


def _assert_code(ctx, code):
    assert ctx.value.code == code


# ---------------------------------------------------------------------------
# Pfad-Hilfen
# ---------------------------------------------------------------------------

def test_is_reparse_modes(tmp_path, monkeypatch):
    assert store._is_reparse(str(tmp_path / "missing")) is False

    class FakeStat:
        pass

    fake = FakeStat()
    fake.st_mode = stat.S_IFLNK | 0o777
    monkeypatch.setattr(store.os, "lstat", lambda *_a, **_k: fake)
    assert store._is_reparse("symlink") is True

    fake.st_mode = stat.S_IFREG | 0o644
    fake.st_file_attributes = 0x400
    monkeypatch.setattr(store, "_IS_WINDOWS", True)
    assert store._is_reparse("junction") is True

    fake.st_file_attributes = 0
    assert store._is_reparse("regular") is False


def test_within_equal_and_nested(tmp_path):
    root = tmp_path / "project"
    assert store._within(str(root), str(root)) is True
    assert store._within(str(root), str(root / "a" / "b")) is True
    assert store._within(str(root), str(tmp_path / "project2")) is False


@pytest.mark.parametrize("bad", [
    (str, "BAD_ROOT"),
    (Path("C:\\nul\x00path"), "BAD_ROOT"),
    (Path(r"\\server\share\proj"), "UNC_NOT_SUPPORTED"),
    (Path("relative/path"), "BAD_ROOT"),
])
def test_canonical_local_root_rejects_bad_inputs(tmp_path, bad):
    value, expected = bad
    if value is str:
        value = "nicht-ein-Path"
    with pytest.raises(StoreError) as ctx:
        store._canonical_local_root(value)
    _assert_code(ctx, expected)


def test_canonical_local_root_rejects_ads(tmp_path):
    ads = Path(str(tmp_path) + os.sep + "file:stream")
    with pytest.raises(StoreError) as ctx:
        store._canonical_local_root(ads)
    _assert_code(ctx, "ADS_NOT_SUPPORTED")


def test_canonical_local_root_rejects_reparse_ancestor_and_root(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setattr(store, "_is_reparse",
                        lambda p: Path(p).resolve() == tmp_path.resolve())
    with pytest.raises(StoreError) as ctx:
        store._canonical_local_root(root)
    _assert_code(ctx, "REPARSE_NOT_SUPPORTED")

    monkeypatch.setattr(store, "_is_reparse",
                        lambda p: Path(p).resolve() == root.resolve())
    with pytest.raises(StoreError) as ctx:
        store._canonical_local_root(root)
    _assert_code(ctx, "REPARSE_NOT_SUPPORTED")


def test_ensure_subdirs_rejects_reparse(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setattr(store, "_is_reparse",
                        lambda p: Path(p).name == "journals")
    with pytest.raises(StoreError) as ctx:
        store._ensure_subdirs(root)
    _assert_code(ctx, "REPARSE_NOT_SUPPORTED")


# ---------------------------------------------------------------------------
# SQLite-Gate, Lock und Kanonisierung
# ---------------------------------------------------------------------------

def test_sqlite_runtime_integrity_gate():
    class Cursor:
        def __init__(self, row):
            self._row = row

        def fetchone(self):
            return self._row

    class Conn:
        def execute(self, sql, *args, **kwargs):
            if "sqlite_version" in sql:
                return Cursor(("3.51.3",))
            return Cursor((0,))

    with pytest.raises(StoreError) as ctx:
        store._check_sqlite_runtime(Conn())
    _assert_code(ctx, "SQLITE_INTEGRITY")


def test_lock_release_without_handle(tmp_path):
    lock = store._Lock(handle=None, path=tmp_path / "lock")
    lock.release()
    assert lock.handle is None


def test_acquire_lock_rejects_reparse_lockfile(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setattr(store, "_is_reparse",
                        lambda p: Path(p).name == store.LOCK_NAME)
    with pytest.raises(StoreError) as ctx:
        store._acquire_lock(root)
    _assert_code(ctx, "REPARSE_NOT_SUPPORTED")


def test_acquire_lock_posix_paths(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    mode = ["oserror"]
    fake_fcntl = types.ModuleType("fcntl")
    fake_fcntl.LOCK_EX = 1
    fake_fcntl.LOCK_NB = 2

    def flock(_fd, _flags):
        if mode[0] == "oserror":
            raise OSError("locked")
        if mode[0] == "runtime":
            raise RuntimeError("boom")

    fake_fcntl.flock = flock
    monkeypatch.setitem(sys.modules, "fcntl", fake_fcntl)
    monkeypatch.setattr(store, "_IS_WINDOWS", False)

    with pytest.raises(StoreError) as ctx:
        store._acquire_lock(root)
    _assert_code(ctx, "PROJECT_LOCKED")

    mode[0] = "runtime"
    with pytest.raises(RuntimeError):
        store._acquire_lock(root)

    mode[0] = "success"
    lock = store._acquire_lock(root)
    assert lock.handle is not None
    lock.release()
    assert lock.handle is None


@pytest.mark.parametrize("obj,code", [
    ({1: "x"}, "PAYLOAD_KEY"),
    (object(), "PAYLOAD_TYPE"),
    (2**63, "PAYLOAD_INT_RANGE"),
    (-(2**63) - 1, "PAYLOAD_INT_RANGE"),
    (float("nan"), "PAYLOAD_NON_FINITE"),
    (float("inf"), "PAYLOAD_NON_FINITE"),
])
def test_canonical_rejects_invalid_payload_types(obj, code):
    with pytest.raises(StoreError) as ctx:
        store._canonical(obj)
    _assert_code(ctx, code)


def test_canonical_depth_and_json_failure(monkeypatch):
    deep = 0
    for _ in range(130):
        deep = [deep]
    with pytest.raises(StoreError) as ctx:
        store._canonical(deep)
    _assert_code(ctx, "PAYLOAD_DEPTH")

    def fail_dumps(*_a, **_k):
        raise TypeError("nicht serialisierbar")

    monkeypatch.setattr(store.json, "dumps", fail_dumps)
    with pytest.raises(StoreError) as ctx:
        store._canonical({"a": 1})
    _assert_code(ctx, "PAYLOAD_JSON")


def test_canonical_valid_values():
    assert store._canonical({"b": True, "a": [1, 2.5, None, "x"]}) == \
        '{"a":[1,2.5,null,"x"],"b":true}'


# ---------------------------------------------------------------------------
# DB-Helfer
# ---------------------------------------------------------------------------

def test_conn_proxy_delegates_execute():
    real = sqlite3.connect(":memory:")
    proxy = store._ConnProxy(real)
    try:
        assert proxy.execute("SELECT 1").fetchone()[0] == 1
    finally:
        real.close()


def test_open_db_closes_connection_on_runtime_failure(tmp_path, monkeypatch):
    class FakeConn:
        def __init__(self):
            self.closed = False
            self.row_factory = None

        def close(self):
            self.closed = True

    fake = FakeConn()
    monkeypatch.setattr(store.sqlite3, "connect", lambda *_a, **_k: fake)
    monkeypatch.setattr(store, "_check_sqlite_runtime",
                        lambda _conn: (_ for _ in ()).throw(StoreError("SQLITE_TOO_OLD", "alt")))
    with pytest.raises(StoreError):
        store._open_db(tmp_path / "x.sqlite3")
    assert fake.closed is True


def test_run_migrations_rejects_version_mismatch():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.execute(f"PRAGMA user_version={store.SCHEMA_VERSION + 1}")
        with pytest.raises(StoreError) as ctx:
            store._run_migrations(conn)
        _assert_code(ctx, "SCHEMA_MISMATCH")
    finally:
        conn.close()


def test_split_sql_rejects_unterminated_statement():
    with pytest.raises(StoreError) as ctx:
        store._split_sql("SELECT 1")
    _assert_code(ctx, "MIGRATION_SYNTAX")
    assert store._split_sql(";\n") == []


def test_write_tx_nested_and_rollback():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(StoreError) as ctx:
            store._write_tx(conn, lambda _c: None)
        _assert_code(ctx, "NESTED_TRANSACTION")
        conn.execute("ROLLBACK")
        with pytest.raises(RuntimeError):
            store._write_tx(conn, lambda _c: (_ for _ in ()).throw(RuntimeError("boom")))
        assert not conn.in_transaction

        def close_tx_inside(c):
            c.execute("ROLLBACK")
            raise RuntimeError("schon beendet")

        with pytest.raises(RuntimeError):
            store._write_tx(conn, close_tx_inside)
        assert not conn.in_transaction
    finally:
        conn.close()


def test_write_meta_cleans_temp_on_replace_failure(tmp_path, monkeypatch):
    def fail_replace(_src, _dst):
        raise OSError("replace kaputt")

    monkeypatch.setattr(store.os, "replace", fail_replace)
    with pytest.raises(OSError):
        store._write_meta(tmp_path, str(uuid.uuid4()), "2026-01-01T00:00:00Z")
    assert not list(tmp_path.glob(".project-json-*"))


@pytest.mark.parametrize("value,code", [
    ("abc", "EPOCH_CORRUPT"),
    ("-1", "EPOCH_RANGE"),
    (str(2**63 - 1), "EPOCH_RANGE"),
])
def test_bump_epoch_rejects_corrupt_and_out_of_range(value, code):
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE project_state(key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO project_state(key,value) VALUES('epoch',?)", (value,))
        with pytest.raises(StoreError) as ctx:
            store._bump_epoch(conn)
        _assert_code(ctx, code)
        assert not conn.in_transaction
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Project.create / open
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["", " ", "x" * 201, 12])
def test_create_rejects_bad_name(tmp_path, name):
    root = tmp_path / "create-bad-name"
    root.mkdir()
    with pytest.raises(StoreError) as ctx:
        Project.create(root, name=name)
    _assert_code(ctx, "BAD_NAME")
    assert not (root / store.DB_NAME).exists()


def test_create_cleans_partial_files_and_releases_lock(tmp_path, monkeypatch):
    root = tmp_path / "create-cleanup"
    root.mkdir()

    def fail_meta(*_a, **_k):
        raise RuntimeError("meta kaputt")

    with monkeypatch.context() as m:
        m.setattr(store, "_write_meta", fail_meta)
        with pytest.raises(RuntimeError):
            Project.create(root, name="x")
    assert not (root / store.DB_NAME).exists()
    assert not (root / store.META_NAME).exists()
    assert not (root / (store.DB_NAME + "-wal")).exists()
    assert not (root / (store.DB_NAME + "-shm")).exists()
    # Der Lock muss freigegeben sein, sonst schlaegt der erneute Create fehl.
    p = Project.create(root, name="ok")
    p.close()


def test_create_cleanup_when_db_open_fails(tmp_path, monkeypatch):
    root = tmp_path / "create-db-fail"
    root.mkdir()
    with monkeypatch.context() as m:
        m.setattr(store, "_open_db",
                  lambda _path: (_ for _ in ()).throw(RuntimeError("db kaputt")))
        with pytest.raises(RuntimeError):
            Project.create(root, name="x")
    assert not (root / store.DB_NAME).exists()
    assert not (root / store.META_NAME).exists()
    p = Project.create(root, name="ok")
    p.close()


def test_open_cleanup_when_db_open_fails(tmp_path, monkeypatch):
    root = _closed_project(tmp_path)
    with monkeypatch.context() as m:
        m.setattr(store, "_open_db",
                  lambda _path: (_ for _ in ()).throw(RuntimeError("db kaputt")))
        with pytest.raises(RuntimeError):
            Project.open(root)
    p = Project.open(root)
    p.close()


def test_open_metadata_validation_errors(tmp_path):
    root = _closed_project(tmp_path)
    meta_path = root / store.META_NAME
    original = meta_path.read_text(encoding="utf-8")
    for bad in ("{", "[]", json.dumps({**json.loads(original), "id": "kein-uuid"})):
        meta_path.write_text(bad, encoding="utf-8")
        with pytest.raises(StoreError) as ctx:
            Project.open(root)
        _assert_code(ctx, "PROJECT_META_INVALID")
    meta_path.unlink()
    with pytest.raises(StoreError) as ctx:
        Project.open(root)
    _assert_code(ctx, "PROJECT_MISSING")


def test_open_rejects_reparse_db_and_meta(tmp_path, monkeypatch):
    roots = {}
    for label in ("db", "meta"):
        root = tmp_path / f"project-{label}"
        root.mkdir()
        p = Project.create(root, name=label)
        p.close()
        roots[label] = root
    for label, target in (("db", store.DB_NAME), ("meta", store.META_NAME)):
        monkeypatch.setattr(store, "_is_reparse",
                            lambda p, target=target: Path(p).name == target)
        with pytest.raises(StoreError) as ctx:
            Project.open(roots[label])
        _assert_code(ctx, "REPARSE_NOT_SUPPORTED")


def test_open_rejects_schema_mismatch(tmp_path, monkeypatch):
    root = _closed_project(tmp_path)
    conn = sqlite3.connect(str(root / store.DB_NAME))
    try:
        conn.execute(f"PRAGMA user_version={store.SCHEMA_VERSION + 1}")
        conn.commit()
    finally:
        conn.close()
    monkeypatch.setattr(store, "_run_migrations", lambda _conn: None)
    with pytest.raises(StoreError) as ctx:
        Project.open(root)
    _assert_code(ctx, "SCHEMA_MISMATCH")


# ---------------------------------------------------------------------------
# Backup, Transaktion und mutate
# ---------------------------------------------------------------------------

def test_backup_closed_and_relative_and_reparse(project, tmp_path, monkeypatch):
    dest = tmp_path / "backup-closed"
    project.close()
    with pytest.raises(StoreError) as ctx:
        project.backup(dest)
    _assert_code(ctx, "CLOSED")

    p = Project.open(project.root)
    try:
        with pytest.raises(StoreError) as ctx:
            p.backup(Path(f"relative-backup-{uuid.uuid4().hex}"))
        _assert_code(ctx, "BAD_BACKUP_PATH")

        reparse_dest = tmp_path / "backup-reparse"
        monkeypatch.setattr(store, "_is_reparse",
                            lambda path: Path(path) == reparse_dest)
        with pytest.raises(StoreError) as ctx:
            p.backup(reparse_dest)
        _assert_code(ctx, "REPARSE_NOT_SUPPORTED")
    finally:
        p.close()


def _fake_backup_project(tmp_path, integrity, fk):
    class FakeSource:
        def backup(self, _target):
            pass

    class Cursor:
        def __init__(self, one=None, many=None):
            self._one = one
            self._many = many if many is not None else []

        def fetchone(self):
            return self._one

        def fetchall(self):
            return self._many

    class FakeDest:
        def __init__(self):
            self.closed = False

        def execute(self, sql, *args, **kwargs):
            if "integrity_check" in sql:
                return Cursor(one=integrity)
            if "foreign_key_check" in sql:
                return Cursor(many=fk)
            return Cursor()

        def close(self):
            self.closed = True

    root = tmp_path / "fake-project"
    root.mkdir(exist_ok=True)
    p = object.__new__(Project)
    p._closed = False
    p._root = root
    p._db = FakeSource()
    dest = tmp_path / f"backup-{uuid.uuid4().hex}"
    return p, dest, FakeDest


def test_backup_integrity_and_foreign_key_failures(tmp_path, monkeypatch):
    p, dest, fake_cls = _fake_backup_project(tmp_path, ("bad",), [])
    fake = fake_cls()
    monkeypatch.setattr(store.sqlite3, "connect", lambda *_a, **_k: fake)
    with pytest.raises(StoreError) as ctx:
        p.backup(dest)
    _assert_code(ctx, "BACKUP_CORRUPT")
    assert fake.closed is True

    p2, dest2, fake_cls2 = _fake_backup_project(tmp_path, ("ok",), [("row",)])
    fake2 = fake_cls2()
    monkeypatch.setattr(store.sqlite3, "connect", lambda *_a, **_k: fake2)
    with pytest.raises(StoreError) as ctx:
        p2.backup(dest2)
    _assert_code(ctx, "BACKUP_FK")
    assert fake2.closed is True


def test_transaction_ends_inside_block_and_propagates(project):
    with pytest.raises(RuntimeError):
        with project.transaction() as conn:
            conn.execute("ROLLBACK")
            raise RuntimeError("schon beendet")
    assert not project.db.in_transaction


def test_transaction_closed_and_mutate_validation_errors(project):
    valid = {"method": "x.y", "token": "tok"}

    with pytest.raises(StoreError) as ctx:
        project.mutate(valid["method"], valid["token"], [], lambda: {})
    _assert_code(ctx, "BAD_PARAMS")

    with pytest.raises(StoreError) as ctx:
        project.mutate(valid["method"], valid["token"], {}, None)
    _assert_code(ctx, "BAD_CALLBACK")

    with pytest.raises(StoreError) as ctx:
        project.mutate(valid["method"], "tok-badreceipt", {}, lambda: [])
    _assert_code(ctx, "BAD_RECEIPT")

    with pytest.raises(StoreError) as ctx:
        project.mutate(valid["method"], "tok-badjson", {}, lambda: {"x": object()})
    _assert_code(ctx, "BAD_RECEIPT")

    project.close()
    with pytest.raises(StoreError) as ctx:
        project.mutate(valid["method"], valid["token"], {}, lambda: {})
    _assert_code(ctx, "CLOSED")

    with pytest.raises(StoreError) as ctx:
        with project.transaction():
            pass
    _assert_code(ctx, "CLOSED")
