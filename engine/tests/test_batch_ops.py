"""Batch-State, Create/Transition/Cancel, Status/Liste und Audio-Pfade."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from foley_engine import batch

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"


class _Cur:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows if rows is not None else []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class _P:
    id = "p1"
    root = None

    def __init__(self, db):
        self.db = db

    def mutate(self, method, token, params, fn):
        return fn()


def test_batch_state_and_status(monkeypatch):
    batch_row = {"state": "running", "id": "b1"}
    monkeypatch.setattr(batch, "_count_items",
                        lambda *a: {"queued": 0, "running": 0, "failed": 1})
    assert batch._batch_state(None, batch_row) == "completed_with_issues"
    monkeypatch.setattr(batch, "_count_items",
                        lambda *a: {"queued": 0, "running": 0, "failed": 0})
    assert batch._batch_state(None, batch_row) == "completed"
    monkeypatch.setattr(batch, "_count_items",
                        lambda *a: {"queued": 1, "running": 0, "failed": 0})
    assert batch._batch_state(None, batch_row) == "running"
    assert batch._batch_state(
        None, {"state": "draft", "id": "b1"}) == "draft"

    class DB:
        def __init__(self):
            self.jobs = [
                {"checkpoint_json": "{"},
                {"checkpoint_json": json.dumps({"rendered": [
                    1, {"candidate_id": 1}, {"candidate_id": "missing"},
                    {"candidate_id": "ok"}, {"candidate_id": "ok"},
                ]})},
                {"checkpoint_json": json.dumps({"rendered": "notlist"})},
            ]
            self.candidate_ok = False

        def execute(self, sql, params=None):
            if "FROM batch_item" in sql:
                return _Cur(rows=[
                    {"id": "i1", "assignment_id": "a1", "state": "running",
                     "error_code": None},
                    {"id": "i2", "assignment_id": "a2", "state": "running",
                     "error_code": None},
                    {"id": "i3", "assignment_id": "a3", "state": "running",
                     "error_code": None},
                ])
            if "FROM job" in sql:
                return _Cur(row=self.jobs.pop(0))
            if "FROM candidate" in sql:
                return _Cur(row={"1": 1} if params == ("ok",) else None)
            return _Cur()

    db = DB()
    p = _P(db)
    monkeypatch.setattr(batch, "_load_batch", lambda *a: {"id": "b1"})
    monkeypatch.setattr(batch, "_batch_state", lambda *a: "running")
    monkeypatch.setattr(batch, "_count_items",
                        lambda *a: {"total": 2, "succeeded": 1, "failed": 1})
    result = batch._read_status(p, {"batch_id": U1})
    assert result["total"] == 2 and result["items"][0]["candidate_ids"] == []
    assert result["items"][1]["candidate_ids"] == ["ok"]
    assert result["items"][2]["candidate_ids"] == []


def test_retry_running_state(monkeypatch):
    class DB:
        def execute(self, sql, params=None):
            return _Cur(rows=[])

    monkeypatch.setattr(batch, "_load_batch",
                        lambda *a: {"id": U1, "state": "running"})
    result = batch._retry(_P(DB()), {"batch_id": U1}, "t")
    assert result["state"] == "running"


def test_batch_create_validation_and_lookup(monkeypatch):
    p = _P(None)
    for q, code in (
        ({}, "BAD_ASSIGNMENT_IDS"),
        ({"assignment_ids": "x"}, "BAD_ASSIGNMENT_IDS"),
        ({"assignment_ids": [], "profile": "general"}, "BAD_ASSIGNMENT_IDS"),
        ({"assignment_ids": [U1], "profile": "bad"}, "BAD_PROFILE"),
        ({"assignment_ids": ["bad"]}, "BAD_ASSIGNMENT_IDS"),
        ({"assignment_ids": [U1, U1]}, "DUPLICATE_ASSIGNMENT"),
    ):
        with pytest.raises(ValueError, match=code):
            batch._create(p, q, "t")
    with pytest.raises(ValueError, match="TOO_MANY_ASSIGNMENTS"):
        batch._create(p, {"assignment_ids": [f"{i:08d}-0000-4000-8000-"
                                             f"{i:012d}"
                                             for i in range(501)]}, "t")

    class DB:
        def __init__(self, assignments, tracks):
            self.assignments = assignments
            self.tracks = list(tracks)

        def execute(self, sql, params=None):
            if "FROM assignment a" in sql:
                return _Cur(rows=self.assignments)
            if "FROM track t JOIN artifact" in sql:
                return _Cur(row=self.tracks.pop(0) if self.tracks else None)
            return _Cur()

    assignment = {"id": U1, "source_id": "s1", "stream_index": 0,
                  "logical_key": "k"}
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        batch._create(_P(DB([], [])), {"assignment_ids": [U1]}, "t")
    with pytest.raises(ValueError, match="TRACK_MISSING"):
        batch._create(_P(DB([assignment], [None])),
                      {"assignment_ids": [U1]}, "t")
    track = {"id": "t1", "sample_rate": 48000, "channel_count": 1,
             "frame_count": 0, "artifact_id": "a1", "audio_hash": "x",
             "sidecar_hash": "y", "relative_audio_path": "a",
             "relative_sidecar_path": "s", "artifact_state": "published"}
    with pytest.raises(ValueError, match="INVALID_TRACK"):
        batch._create(_P(DB([assignment], [track])),
                      {"assignment_ids": [U1]}, "t")


def test_transition_and_cancel(monkeypatch):
    monkeypatch.setattr(batch, "_load_batch",
                        lambda *a: {"id": U1, "state": "running"})
    p = _P(None)
    with pytest.raises(ValueError, match="BATCH_STATE"):
        batch._transition(p, {"batch_id": U1}, "t", method="batch.resume",
                          from_states=("paused",), to_state="queued")

    class DB:
        def __init__(self):
            self.sql = []

        def execute(self, sql, params=None):
            self.sql.append(sql)
            return _Cur()

    monkeypatch.setattr(batch, "_load_batch",
                        lambda *a: {"id": U1, "state": "paused"})
    p = _P(DB())
    result = batch._transition(p, {"batch_id": U1}, "t",
                               method="batch.resume",
                               from_states=("paused",), to_state="queued",
                               extra_item="cancelled")
    assert result["state"] == "queued"
    assert any("state='interrupted'" in sql for sql in p.db.sql)
    p = _P(DB())
    batch._transition(p, {"batch_id": U1}, "t", method="batch.cancel",
                      from_states=("paused",), to_state="cancelling")
    assert any("state IN ('queued','interrupted')" in sql
               for sql in p.db.sql)

    monkeypatch.setattr(batch, "_load_batch",
                        lambda *a: {"id": U1, "state": "cancelled"})
    with pytest.raises(ValueError, match="BATCH_STATE"):
        batch._cancel(_P(DB()), {"batch_id": U1}, "t")
    monkeypatch.setattr(batch, "_load_batch",
                        lambda *a: {"id": U1, "state": "draft"})
    p = _P(DB())
    assert batch._cancel(p, {"batch_id": U1}, "t")["state"] == "cancelled"
    monkeypatch.setattr(batch, "_load_batch",
                        lambda *a: {"id": U1, "state": "weird"})
    with pytest.raises(ValueError, match="BATCH_STATE"):
        batch._cancel(_P(DB()), {"batch_id": U1}, "t")


def test_list_validation_and_resolve_audio(monkeypatch, tmp_path):
    p = SimpleNamespace(root=tmp_path, db=None)
    with pytest.raises(ValueError, match="BAD_LIMIT"):
        batch._read_list(p, {"limit": 0})
    with pytest.raises(ValueError, match="BAD_OFFSET"):
        batch._read_list(p, {"offset": -1})
    with pytest.raises(ValueError, match="ARTIFACT_PATH_INVALID"):
        batch._resolve_audio(p, {"relative_audio_path": None,
                                 "relative_sidecar_path": "s"})
    with pytest.raises(ValueError, match="ARTIFACT_PATH_INVALID"):
        batch._resolve_audio(p, {"relative_audio_path": "../a",
                                 "relative_sidecar_path": "s"})

    row = {"relative_audio_path": "audio.wav",
           "relative_sidecar_path": "audio.wav.provenance.json"}
    assert batch._resolve_audio(p, row)[0] == (tmp_path / "audio.wav").resolve()

    real_resolve = type(tmp_path).resolve

    def outside(self, *a, **k):
        if self.name == "audio.wav":
            return tmp_path.parent / "outside.wav"
        return real_resolve(self, *a, **k)

    monkeypatch.setattr(type(tmp_path), "resolve", outside)
    with pytest.raises(ValueError, match="ARTIFACT_PATH_INVALID"):
        batch._resolve_audio(p, row)
