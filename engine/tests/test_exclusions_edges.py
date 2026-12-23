"""Audit der ehemaligen Coverage-Exklusionen (Reader/Store/Rendering)."""

from __future__ import annotations

import queue
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine import __main__ as cli
from foley_engine import rendering, store
from foley_engine.lib.rpc import TransportError

UUID = "00000000-0000-4000-8000-000000000001"


def test_reader_run_message_eof_and_failures(monkeypatch):
    sink = queue.Queue()
    messages = iter([{"a": 1}, None])
    monkeypatch.setattr(cli, "read_message", lambda stream: next(messages))
    cli._StdinReader(object(), sink).run()
    assert sink.get_nowait() == {"a": 1}
    assert sink.get_nowait() is None

    sink = queue.Queue()
    monkeypatch.setattr(cli, "read_message",
                        lambda stream: (_ for _ in ()).throw(
                            TransportError("framing")))
    cli._StdinReader(object(), sink).run()
    failure = sink.get_nowait()
    assert isinstance(failure, cli._ReaderFailure)
    assert str(failure.exc) == "framing"

    sink = queue.Queue()
    monkeypatch.setattr(cli, "read_message",
                        lambda stream: (_ for _ in ()).throw(OSError("io")))
    cli._StdinReader(object(), sink).run()
    assert str(sink.get_nowait().exc) == "IO"


def test_store_error_root_proxy_and_temp(tmp_path):
    error = store.StoreError("X", "msg")
    assert repr(error) == "StoreError('X', 'msg')"

    class BadPath(Path):
        def __str__(self):
            raise RuntimeError("unreadable")

    with pytest.raises(store.StoreError) as caught:
        store._canonical_local_root(BadPath(tmp_path))
    assert caught.value.code == "BAD_ROOT"

    real = sqlite3.connect(":memory:")
    proxy = store._ConnProxy(real)
    try:
        assert proxy.in_transaction is False
    finally:
        real.close()

    project = store._create_in_temp(tmp_path, "helper")
    try:
        assert project.root == tmp_path / "helper"
    finally:
        project.close()


def test_store_corrupt_receipt(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    project = store.Project.create(root, name="p")
    token = "t"
    method = "test.op"
    params = {}
    try:
        with project.transaction() as conn:
            conn.execute(
                "INSERT INTO mutation_receipt(project_id,token,method,"
                "payload_hash,response_json,created_at) VALUES(?,?,?,?,?,?)",
                (project.id, token, method,
                 store._payload_hash(method, project.id, params), "{", "now"),
            )
        with pytest.raises(store.StoreError) as caught:
            project.mutate(method, token, params, lambda: {})
        assert caught.value.code == "RECEIPT_CORRUPT"
    finally:
        project.close()


def test_render_materialize_staging_conflict(monkeypatch, tmp_path):
    p = SimpleNamespace(root=tmp_path)
    track = {"audio_path": tmp_path / "a.wav",
             "sidecar_path": tmp_path / "a.wav.provenance.json",
             "frame_count": 10}
    monkeypatch.setattr(rendering.render_media, "materialize",
                        lambda *a, **k: (_ for _ in ()).throw(FileExistsError()))
    with pytest.raises(ValueError, match="RENDER_STAGING_CONFLICT"):
        rendering.materialize_render(
            p, {"ffmpeg": "ff", "ffprobe": "fp"}, track=track,
            recipe={"container": "wav"}, interval_start=0,
            interval_end=1, filename="a.wav", artifact_id=UUID)
