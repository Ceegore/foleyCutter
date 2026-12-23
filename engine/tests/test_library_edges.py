"""Fehler- und Randpfadtests fuer foley_engine.library."""

from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import uuid
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from foley_engine import library
from foley_engine.store import CLOCK, Project

UUID1 = "11111111-1111-4111-8111-111111111111"
UUID2 = "22222222-2222-4222-8222-222222222222"
UUID3 = "33333333-3333-4333-8333-333333333333"
UUID4 = "44444444-4444-4444-8444-444444444444"


class Cursor:
    def __init__(self, rows):
        self.rows = list(rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)


class Conn:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        result = self.results.pop(0) if self.results else []
        if isinstance(result, list):
            return Cursor(result)
        if result is None:
            return Cursor([])
        return Cursor([result])


def _chunk(cid: bytes, payload: bytes) -> bytes:
    pad = b"\x00" if len(payload) & 1 else b""
    return cid + struct.pack("<I", len(payload)) + payload + pad


def _fmt_payload(fmt=1, channels=1, rate=48000, bits=16) -> bytes:
    width = (bits + 7) // 8
    return struct.pack("<HHIIHH", fmt, channels, rate, rate * channels * width,
                       channels * width, bits)


def _wav_bytes(*, fmt=1, channels=1, rate=48000, bits=16, data=b"",
               magic=b"RIFF", data_size=None, fmt_payload=None,
               prefix_chunks=b"", include_data=True) -> bytes:
    fmt_payload = fmt_payload if fmt_payload is not None else _fmt_payload(
        fmt, channels, rate, bits)
    body = (prefix_chunks + _chunk(b"fmt ", fmt_payload)
            + (_chunk(b"data", data) if include_data else b""))
    if include_data and data_size is not None:
        body = (prefix_chunks + _chunk(b"fmt ", fmt_payload)
                + b"data" + struct.pack("<I", data_size) + data)
    return magic + struct.pack("<I", len(body) + 4) + b"WAVE" + body


def _doc(**overrides):
    base = {"assignment_id": UUID1, "candidate_id": None,
            "base_revision_id": None, "track_id": UUID2,
            "start_frame": 0, "end_frame_exclusive": 1,
            "expected_state_version": 0}
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Kleine Helfer / Pfade / Kanonisierung
# ---------------------------------------------------------------------------

def test_uuid_and_int_validation():
    assert library._uuid(UUID1, "BAD_X") == UUID1
    for value in (None, 1, "x", "11111111-1111-1111-8111-111111111111"):
        with pytest.raises(ValueError, match="BAD_X"):
            library._uuid(value, "BAD_X")
    assert library._int(0, "BAD_I") == 0
    for value in (True, False, "1", 1.5, -1, None):
        with pytest.raises(ValueError, match="BAD_I"):
            library._int(value, "BAD_I")
    assert library._int(5, "BAD_I", minimum=5) == 5
    with pytest.raises(ValueError, match="BAD_I"):
        library._int(4, "BAD_I", minimum=5)


def test_safe_join_rejects_bad_paths(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    target = library._safe_join(root, "media/a.wav")
    assert target == (root / "media" / "a.wav").resolve()
    for relative in (None, "", "a\\b", "a\x00b", "/abs", "C:foo", "a//b",
                     "a/./b", "a/../b", "a/", ".", ".."):
        with pytest.raises(ValueError, match="BAD_PATH"):
            library._safe_join(root, relative)


def test_canonical_accepts_nested_scalars():
    value = {"b": [None, True, "x", 2**63 - 1, 1.5],
             "a": {"z": False}}
    out = library._canonical(value)
    assert json.loads(out) == value
    assert out == '{"a":{"z":false},"b":[null,true,"x",9223372036854775807,1.5]}'
    assert json.loads(library._canonical({"text": "ä"})) == {"text": "ä"}


def test_canonical_validation_errors():
    cases = [
        ({"x": 2**63}, "PAYLOAD_INT_RANGE"),
        ({"x": -(2**63)}, "PAYLOAD_INT_RANGE"),
        ({"x": math.inf}, "PAYLOAD_NON_FINITE"),
        ({"x": -math.inf}, "PAYLOAD_NON_FINITE"),
        ({"x": math.nan}, "PAYLOAD_NON_FINITE"),
        ({1: "x"}, "PAYLOAD_KEY"),
        (["x", object()], "PAYLOAD_TYPE"),
        ({"x": {1, 2}}, "PAYLOAD_TYPE"),
    ]
    for value, code in cases:
        with pytest.raises(ValueError, match=code):
            library._canonical(value)


# ---------------------------------------------------------------------------
# Sidecar-Shape
# ---------------------------------------------------------------------------

def _native_meta(**overrides):
    meta = {"schema_version": 1,
            "track": {"sample_rate": 48000, "channels": 2, "frames": 100},
            "interval": {"start_frame": 0, "end_frame_exclusive": 100}}
    meta.update(overrides)
    return meta


def _format_ref_meta(**overrides):
    meta = {"schema_version": "format-reference-v1",
            "trace": {"sample_rate": 48000, "channels": 2, "frames": 100},
            "output": {"sample_rate": 48000, "channels": 2, "frames": 100},
            "parent": {"sample_rate": 48000, "channels": 2}}
    meta.update(overrides)
    return meta


def test_sidecar_shape_valid_and_invalid():
    assert library._sidecar_pcm_shape(_native_meta()) == (48000, 2, 100)
    assert library._sidecar_pcm_shape(_format_ref_meta()) == (48000, 2, 100)

    invalid = [
        None, [], "x",
        _native_meta(schema_version="v1"),
        _native_meta(schema_version=True),
        _native_meta(schema_version=0),
        _native_meta(track=None),
        _native_meta(track={"sample_rate": True, "channels": 2, "frames": 1}),
        _native_meta(track={"sample_rate": 48000, "channels": 0, "frames": 1}),
        _native_meta(track={"sample_rate": 48000, "channels": 2, "frames": -1}),
        _native_meta(interval=None),
        _native_meta(interval={"start_frame": -1, "end_frame_exclusive": 1}),
        _native_meta(interval={"start_frame": 1, "end_frame_exclusive": 1}),
        _native_meta(interval={"start_frame": 0, "end_frame_exclusive": 101}),
        _native_meta(interval={"start_frame": True, "end_frame_exclusive": 1}),
        _format_ref_meta(trace=None),
        _format_ref_meta(output=None),
        _format_ref_meta(parent=None),
        _format_ref_meta(output={"sample_rate": 48000, "channels": 2,
                                 "frames": 99}),
        _format_ref_meta(parent={"sample_rate": 44100, "channels": 2}),
        _format_ref_meta(parent={"sample_rate": 48000, "channels": 1}),
        _format_ref_meta(trace={"sample_rate": 0, "channels": 2, "frames": 1}),
        _format_ref_meta(output={"sample_rate": 48000, "channels": "2",
                                 "frames": 1}),
    ]
    for meta in invalid:
        with pytest.raises(ValueError, match="SIDECAR_INVALID"):
            library._sidecar_pcm_shape(meta)


def test_strict_int():
    assert library._strict_int(0, "E") == 0
    for value in (True, None, "1", -1, 1.5):
        with pytest.raises(ValueError, match="E"):
            library._strict_int(value, "E")


# ---------------------------------------------------------------------------
# PCM-WAV-Leser
# ---------------------------------------------------------------------------

def test_read_pcm_view_all_formats(tmp_path):
    path = tmp_path / "pcm.wav"
    path.write_bytes(_wav_bytes(
        data=struct.pack("<hh", 16384, -32768)))
    got = library._read_pcm_view(path, 0, 2, 48000, 1)
    assert got.shape == (2, 1)
    assert np.allclose(got[:, 0], [0.5, -1.0])

    path.write_bytes(_wav_bytes(
        fmt=1, bits=24,
        data=b"\x00\x00\x40" + b"\x00\x00\x80"))
    got = library._read_pcm_view(path, 0, 2, 48000, 1)
    assert np.allclose(got[:, 0], [0.5, -1.0])

    path.write_bytes(_wav_bytes(
        fmt=1, bits=32,
        data=struct.pack("<ii", 1073741824, -2147483648)))
    got = library._read_pcm_view(path, 0, 2, 48000, 1)
    assert np.allclose(got[:, 0], [0.5, -1.0])

    path.write_bytes(_wav_bytes(
        fmt=3, bits=32, data=struct.pack("<ff", 0.25, -0.5)))
    got = library._read_pcm_view(path, 0, 2, 48000, 1)
    assert np.allclose(got[:, 0], [0.25, -0.5])

    path.write_bytes(_wav_bytes(
        fmt=3, bits=64, data=struct.pack("<dd", 0.1, -0.5)))
    got = library._read_pcm_view(path, 0, 2, 48000, 1)
    assert np.allclose(got[:, 0], [0.1, -0.5])


def test_read_pcm_view_channels_and_rf64(tmp_path):
    path = tmp_path / "stereo.wav"
    path.write_bytes(_wav_bytes(
        channels=2, data=struct.pack("<hhhh", 16384, -16384, 0, 32767)))
    got = library._read_pcm_view(path, 0, 2, 48000, 2)
    assert got.shape == (2, 2)
    assert np.allclose(got[0], [0.5, -0.5])

    path.write_bytes(_wav_bytes(
        magic=b"RF64", data_size=0xFFFFFFFF,
        data=struct.pack("<h", 16384)))
    got = library._read_pcm_view(path, 0, 1, 48000, 1)
    assert np.allclose(got[:, 0], [0.5])


def test_read_pcm_view_skips_unknown_chunk(tmp_path):
    path = tmp_path / "chunk.wav"
    payload = _fmt_payload()
    body = (_chunk(b"JUNK", b"abcd") + _chunk(b"fmt ", payload)
            + _chunk(b"data", struct.pack("<h", 16384)))
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body) + 4) + b"WAVE" + body)
    got = library._read_pcm_view(path, 0, 1, 48000, 1)
    assert np.allclose(got[:, 0], [0.5])


def test_read_pcm_view_errors(tmp_path):
    path = tmp_path / "bad.wav"
    path.write_bytes(_wav_bytes(data=struct.pack("<h", 0)))
    bad_header = bytearray(path.read_bytes())
    bad_header[:4] = b"XXXX"
    path.write_bytes(bytes(bad_header))
    with pytest.raises(ValueError, match="NOT_PCM_WAV"):
        library._read_pcm_view(path, 0, 1, 48000, 1)

    path.write_bytes(b"RIFF" + struct.pack("<I", 4) + b"WAVE")
    with pytest.raises(ValueError, match="WAV_STRUCTURE"):
        library._read_pcm_view(path, 0, 1, 48000, 1)

    path.write_bytes(_wav_bytes(fmt_payload=b"\x01\x00", data=b"\x00\x00"))
    with pytest.raises(ValueError, match="BAD_FMT"):
        library._read_pcm_view(path, 0, 1, 48000, 1)

    path.write_bytes(_wav_bytes(data=struct.pack("<h", 0)))
    with pytest.raises(ValueError, match="LAYOUT_MISMATCH"):
        library._read_pcm_view(path, 0, 1, 44100, 1)

    path.write_bytes(_wav_bytes(fmt=1, bits=8, data=b"\x00"))
    with pytest.raises(ValueError, match="UNSUPPORTED_PCM"):
        library._read_pcm_view(path, 0, 1, 48000, 1)

    path.write_bytes(_wav_bytes(data=struct.pack("<hh", 0, 0)))
    with pytest.raises(ValueError, match="BOUNDS"):
        library._read_pcm_view(path, 0, 3, 48000, 1)

    path.write_bytes(_wav_bytes(data=b"\x00", data_size=100))
    with pytest.raises(ValueError, match="SIZE_MISMATCH"):
        library._read_pcm_view(path, 0, 1, 48000, 1)


# ---------------------------------------------------------------------------
# Media-/DTO-Helfer
# ---------------------------------------------------------------------------

def test_qc_warnings_both_queries():
    conn = Conn([{"code": "A"}, {"code": "B"}])
    assert library._qc_warnings(conn, "rev", None) == ["A", "B"]
    assert "artifact_id=?" not in conn.calls[0][0]
    conn2 = Conn([{"code": "C"}])
    assert library._qc_warnings(conn2, "rev", "art") == ["C"]
    assert "artifact_id=?" in conn2.calls[0][0]


def test_resolve_artifact_validation_and_errors():
    row = {"id": UUID1, "artifact_role": "pcm_master",
           "relative_audio_path": "a.wav", "relative_sidecar_path": "a.json",
           "audio_hash": "a" * 64, "sidecar_hash": "b" * 64,
           "state": "published"}
    assert library._resolve_artifact(Conn([row]), UUID1) == row
    assert library._resolve_artifact(
        Conn([{**row, "state": "pending"}]), UUID1)["state"] == "pending"
    with pytest.raises(ValueError, match="BAD_ARTIFACT"):
        library._resolve_artifact(Conn(), "kaputt")
    with pytest.raises(ValueError, match="UNKNOWN_ARTIFACT"):
        library._resolve_artifact(Conn(), UUID1)
    with pytest.raises(ValueError, match="ARTIFACT_NOT_AVAILABLE"):
        library._resolve_artifact(Conn([{**row, "state": "retired"}]), UUID1)


def test_build_dto_unknown_track():
    with pytest.raises(ValueError, match="UNKNOWN_TRACK"):
        library._build_dto(Conn(), {"id": UUID1}, {"id": UUID2,
                                                   "track_id": UUID3})


# ---------------------------------------------------------------------------
# Katalog-/Draft-Validierung (vor DB-Zugriff)
# ---------------------------------------------------------------------------

def test_list_validation_branches():
    cases = [
        ({"limit": 0}, "BAD_LIMIT"),
        ({"limit": 201}, "BAD_LIMIT"),
        ({"limit": True}, "BAD_LIMIT"),
        ({"limit": "1"}, "BAD_LIMIT"),
        ({"offset": -1}, "BAD_OFFSET"),
        ({"offset": True}, "BAD_OFFSET"),
        ({"offset": "0"}, "BAD_OFFSET"),
        ({"decision": "nope"}, "BAD_DECISION"),
        ({"assignment_id": "nope"}, "BAD_ASSIGNMENT"),
        ({"batch_id": "nope"}, "BAD_BATCH"),
        ({"search": 3}, "BAD_SEARCH"),
        ({"search": "x" * 201}, "BAD_SEARCH"),
        ({"warnings": "yes"}, "BAD_WARNINGS"),
    ]
    for q, code in cases:
        with pytest.raises(ValueError, match=code):
            library._list(None, q)


def test_save_draft_validation_branches():
    cases = [
        (_doc(assignment_id="nope"), "BAD_ASSIGNMENT"),
        (_doc(candidate_id="nope"), "BAD_CANDIDATE"),
        (_doc(base_revision_id="nope"), "BAD_REVISION"),
        (_doc(track_id="nope"), "BAD_TRACK"),
        (_doc(start_frame="0"), "BAD_START"),
        (_doc(start_frame=-1), "BAD_START"),
        (_doc(end_frame_exclusive=True), "BAD_END"),
        (_doc(expected_state_version=True), "BAD_VERSION"),
        (_doc(loop=[]), "BAD_LOOP"),
        (_doc(loop={"x": math.inf}), "PAYLOAD_NON_FINITE"),
    ]
    for q, code in cases:
        with pytest.raises(ValueError, match=code):
            library._save_draft(None, q)


def test_reset_and_get_draft_validation_branches():
    with pytest.raises(ValueError, match="BAD_ASSIGNMENT"):
        library._reset_draft(None, {"assignment_id": "x",
                                    "expected_state_version": 1})
    with pytest.raises(ValueError, match="BAD_CANDIDATE"):
        library._reset_draft(None, {"assignment_id": UUID1,
                                    "candidate_id": "x",
                                    "expected_state_version": 1})
    for expected in (None, True, -1, "1"):
        with pytest.raises(ValueError, match="BAD_VERSION"):
            library._reset_draft(None, {"assignment_id": UUID1,
                                        "expected_state_version": expected})
    with pytest.raises(ValueError, match="BAD_ASSIGNMENT"):
        library._get_draft_q(None, {})
    with pytest.raises(ValueError, match="BAD_CANDIDATE"):
        library._get_draft_q(None, {"assignment_id": UUID1,
                                    "candidate_id": "x"})


def test_detail_query_validation():
    with pytest.raises(ValueError, match="BAD_CANDIDATE"):
        library._detail_q(None, {})
    with pytest.raises(ValueError, match="BAD_CANDIDATE"):
        library._detail_q(None, {"candidate_id": "x"})


def test_handle_unknown_method_and_params(monkeypatch):
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        library.handle(None, {}, "nope", {})
    with pytest.raises(ValueError, match="BAD_PARAMS"):
        library.handle(None, {}, "candidates.list", [])
    monkeypatch.setattr(library, "METHODS", library.METHODS + ("extra",))
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        library.handle(None, {}, "extra", {})


def test_safe_join_escape_via_symlink(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    os.symlink(outside, root / "link", target_is_directory=True)
    with pytest.raises(ValueError, match="BAD_PATH"):
        library._safe_join(root, "link/escape.wav")


# ---------------------------------------------------------------------------
# Echte Projekt-Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    p = Project.create(root, name="Library Edge")
    try:
        yield p
    finally:
        try:
            p.close()
        except Exception:
            pass


def _insert_source(p):
    sid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO source(id,project_id,sha256,original_basename,mode,local_ref,"
        "size_bytes,import_order,status,probe_json,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (sid, p.id, hashlib.sha256(sid.encode()).hexdigest(), "take.wav",
         "copy", None, 0, 0, "imported", None, CLOCK()))
    return sid


def _insert_assignment(p, source_id):
    aid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO assignment(id,project_id,source_id,logical_key,order_index,"
        "state_version,created_at) VALUES(?,?,?,?,?,?,?)",
        (aid, p.id, source_id, aid, 0, 0, CLOCK()))
    return aid


def _insert_track(p, source_id, frame_count=100):
    tid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO track(id,source_id,sample_rate,channel_count,frame_count,"
        "stream_index,created_at) VALUES(?,?,?,?,?,?,?)",
        (tid, source_id, 48000, 1, frame_count, 0, CLOCK()))
    return tid


def _insert_candidate(p, assignment_id):
    cid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO candidate(id,assignment_id,name_namespace,variant_no,"
        "current_revision_id,lifecycle,state_version,created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (cid, assignment_id, f"ns-{uuid.uuid4().hex}", 1, None, "active", 0,
         CLOCK()))
    return cid


def _insert_revision(p, candidate_id, track_id, *, revision_no=1,
                     start=0, end=50):
    rid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO revision(id,candidate_id,revision_no,parent_revision_id,"
        "track_id,start_frame,end_frame_exclusive,recipe_json,recipe_hash,"
        "origin,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (rid, candidate_id, revision_no, None, track_id, start, end, "{}",
         "0" * 64, "editor", CLOCK()))
    return rid


def _seed_graph(p):
    sid = _insert_source(p)
    aid = _insert_assignment(p, sid)
    tid = _insert_track(p, sid)
    cid = _insert_candidate(p, aid)
    rid = _insert_revision(p, cid, tid)
    p.db.execute("UPDATE candidate SET current_revision_id=? WHERE id=?",
                 (rid, cid))
    return {"source": sid, "assignment": aid, "track": tid,
            "candidate": cid, "revision": rid}


def _insert_batch(p, assignment_id):
    bid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO batch(id,project_id,snapshot_json,snapshot_hash,policy,"
        "state,created_at) VALUES(?,?,?,?,?,?,?)",
        (bid, p.id, "{}", "0" * 64, "{}", "draft", CLOCK()))
    p.db.execute(
        "INSERT INTO batch_item(id,batch_id,assignment_id,config_hash,item_order,"
        "state) VALUES(?,?,?,?,?,?)",
        (str(uuid.uuid4()), bid, assignment_id, "0" * 64, 0, "queued"))
    return bid


def _tone_wav(frames=100, channels=1):
    samples = [((i * 137) % 20000) - 10000
               for i in range(frames * channels)]
    data = struct.pack("<" + "h" * len(samples), *samples)
    return _wav_bytes(data=data, channels=channels)


def _default_sidecar(frames=100):
    return json.dumps({
        "schema_version": 1,
        "track": {"sample_rate": 48000, "channels": 1, "frames": frames},
        "interval": {"start_frame": 0, "end_frame_exclusive": frames},
    })


def _artifact(p, *, audio=None, sidecar=None, write_audio=True,
              write_sidecar=True, audio_hash=None, sidecar_hash=None):
    aid = str(uuid.uuid4())
    rel_audio = f"media/{aid}.wav"
    rel_sidecar = f"media/{aid}.json"
    audio = _tone_wav() if audio is None else audio
    sidecar = _default_sidecar() if sidecar is None else sidecar
    if write_audio:
        path = p.root / rel_audio
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(audio)
    if write_sidecar:
        path = p.root / rel_sidecar
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(sidecar, encoding="utf-8")
    actual_audio = (hashlib.sha256(audio).hexdigest()
                    if write_audio else "0" * 64)
    actual_sidecar = (hashlib.sha256(sidecar.encode("utf-8")).hexdigest()
                      if write_sidecar else "0" * 64)
    p.db.execute(
        "INSERT INTO artifact(id,owner_type,owner_id,artifact_role,"
        "format_fingerprint,relative_audio_path,relative_sidecar_path,"
        "audio_hash,sidecar_hash,size_bytes,tech_json,state,created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (aid, "revision", str(uuid.uuid4()), "pcm_master", "pcm_s16le",
         rel_audio, rel_sidecar, actual_audio if audio_hash is None else audio_hash,
         actual_sidecar if sidecar_hash is None else sidecar_hash,
         len(audio) if write_audio else 0, "{}", "published", CLOCK()))
    return {"id": aid, "audio": audio, "sidecar": sidecar,
            "audio_hash": actual_audio, "sidecar_hash": actual_sidecar,
            "relative_audio_path": rel_audio,
            "relative_sidecar_path": rel_sidecar}


def _save(p, q):
    with p.transaction() as conn:
        return library._save_draft(conn, q)


def _reset(p, q):
    with p.transaction() as conn:
        return library._reset_draft(conn, q)


def test_list_filters_and_missing_revision(project):
    g = _seed_graph(project)
    bid = _insert_batch(project, g["assignment"])
    by_assignment = library.handle(project, {}, "candidates.list",
                                   {"assignment_id": g["assignment"]})
    assert by_assignment["total"] == 1
    assert len(by_assignment["items"]) == 1

    def by_batch():
        return library.handle(project, {}, "candidates.list", {"batch_id": bid})["total"]

    # Gleiche Quelle genuegt nicht: der Stapel muss den Clip ergeben haben.
    assert by_batch() == 0
    item = project.db.execute(
        "SELECT id FROM batch_item WHERE batch_id=?", (bid,)).fetchone()[0]
    job = str(uuid.uuid4())
    project.db.execute(
        "INSERT INTO job(id,project_id,batch_item_id,role,stage,idempotency_key,"
        "state,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (job, project.id, item, "analyze", "analyze", job, "succeeded", CLOCK()))
    assert by_batch() == 0
    cid = by_assignment["items"][0]["candidate_id"]
    for checkpoint, total in (
            ("kaputt", 0), ("[]", 0), ('{"rendered": 3}', 0),
            (json.dumps({"rendered": [1, "x", {}, {"candidate_id": cid, "reused": True},
                                      {"candidate_id": cid}]}), 1)):
        project.db.execute("UPDATE job SET checkpoint_json=? WHERE id=?", (checkpoint, job))
        assert by_batch() == total, checkpoint

    project.db.execute("PRAGMA foreign_keys=OFF")
    project.db.execute(
        "INSERT INTO candidate(id,assignment_id,name_namespace,variant_no,"
        "current_revision_id,lifecycle,state_version,created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (str(uuid.uuid4()), g["assignment"], f"ns-{uuid.uuid4().hex}", 1,
         str(uuid.uuid4()), "active", 0, CLOCK()))
    project.db.execute("PRAGMA foreign_keys=ON")
    listed = library.handle(project, {}, "candidates.list",
                            {"assignment_id": g["assignment"]})
    assert listed["total"] == 2
    assert len(listed["items"]) == 1


def test_detail_error_paths(project):
    g = _seed_graph(project)
    with pytest.raises(ValueError, match="UNKNOWN_CANDIDATE"):
        library.detail(project, str(uuid.uuid4()))
    inactive = _insert_candidate(project, g["assignment"])
    with pytest.raises(ValueError, match="NO_ACTIVE_REVISION"):
        library.detail(project, inactive)
    mismatch = _insert_candidate(project, g["assignment"])
    project.db.execute("UPDATE candidate SET current_revision_id=? WHERE id=?",
                       (g["revision"], mismatch))
    with pytest.raises(ValueError, match="REVISION_MISMATCH"):
        library.detail(project, mismatch)


def test_validate_frames_errors():
    with pytest.raises(ValueError, match="UNKNOWN_TRACK"):
        library._validate_frames(Conn(), UUID1, 0, 1)
    with pytest.raises(ValueError, match="BAD_BOUNDS"):
        library._validate_frames(Conn([{"frame_count": 10}]), UUID1, 0, 11)


def test_save_draft_candidate_paths_and_update(project):
    g = _seed_graph(project)
    base = {"assignment_id": g["assignment"], "track_id": g["track"]}
    with pytest.raises(ValueError, match="UNKNOWN_ASSIGNMENT"):
        _save(project, _doc(assignment_id=str(uuid.uuid4()),
                            track_id=g["track"]))
    with pytest.raises(ValueError, match="UNKNOWN_CANDIDATE"):
        _save(project, _doc(**base, candidate_id=str(uuid.uuid4())))

    other_assignment = _insert_assignment(project, g["source"])
    with pytest.raises(ValueError, match="CANDIDATE_MISMATCH"):
        _save(project, _doc(assignment_id=other_assignment,
                            track_id=g["track"], candidate_id=g["candidate"]))
    with pytest.raises(ValueError, match="BASE_REVISION_MISMATCH"):
        _save(project, _doc(**base, candidate_id=g["candidate"],
                            base_revision_id=str(uuid.uuid4())))

    track2 = _insert_track(project, g["source"])
    with pytest.raises(ValueError, match="TRACK_MISMATCH"):
        _save(project, _doc(assignment_id=g["assignment"], track_id=track2,
                            candidate_id=g["candidate"],
                            base_revision_id=g["revision"]))
    with pytest.raises(ValueError, match="STALE_STATE_VERSION"):
        _save(project, _doc(**base, candidate_id=g["candidate"],
                            expected_state_version=1))

    valid = _doc(**base, candidate_id=g["candidate"],
                 base_revision_id=g["revision"], start_frame=0,
                 end_frame_exclusive=10)
    created = _save(project, valid)
    assert created["state_version"] == 1
    updated = _save(project, {**valid, "expected_state_version": 1,
                              "base_revision_id": None, "start_frame": 1,
                              "end_frame_exclusive": 20, "loop": {"a": 1}})
    assert updated["state_version"] == 2
    assert updated["base_revision_id"] is None
    found = library._get_draft(project.db, assignment_id=g["assignment"],
                               candidate_id=g["candidate"])
    assert found["state_version"] == 2 and found["loop"] == {"a": 1}
    via_handle = library.handle(project, {}, "editor.get_draft", {
        "assignment_id": g["assignment"], "candidate_id": g["candidate"]})
    assert via_handle["draft"]["state_version"] == 2

    reset_q = {"assignment_id": g["assignment"],
               "candidate_id": g["candidate"]}
    with pytest.raises(ValueError, match="STALE_STATE_VERSION"):
        _reset(project, {**reset_q, "expected_state_version": 1})
    assert _reset(project, {**reset_q, "expected_state_version": 2})["deleted"]
    with pytest.raises(ValueError, match="DRAFT_MISSING"):
        _reset(project, {**reset_q, "expected_state_version": 2})


def test_media_info_paths_and_errors(project):
    info_artifact = _artifact(project)
    out = library.handle(project, {}, "media.info",
                         {"artifact_id": info_artifact["id"]})
    assert out["sha256"] == info_artifact["audio_hash"]
    assert out["size_bytes"] == len(info_artifact["audio"])
    missing = _artifact(project, write_audio=False)
    with pytest.raises(ValueError, match="ARTIFACT_MISSING"):
        library.handle(project, {}, "media.info", {"artifact_id": missing["id"]})
    mismatch = _artifact(project, audio_hash="0" * 64)
    with pytest.raises(ValueError, match="ARTIFACT_HASH_MISMATCH"):
        library.handle(project, {}, "media.info", {"artifact_id": mismatch["id"]})


def test_media_peaks_success_and_boundary_errors(project):
    artifact = _artifact(project)
    aid = artifact["id"]
    out = library.handle(project, {}, "media.peaks", {
        "artifact_id": aid, "start_frame": 0, "end_frame_exclusive": 100,
        "bins": 4})
    assert out["frames"] == 100 and out["rate"] == 48000
    assert out["channels"] == 1 and out["bins"] == len(out["min"])

    base = {"artifact_id": aid, "start_frame": 0,
            "end_frame_exclusive": 100, "bins": 4}
    for q, code in [
        ({"artifact_id": aid, "end_frame_exclusive": 100}, "BAD_START"),
        ({"artifact_id": aid, "start_frame": 0}, "BAD_END"),
        ({**base, "bins": 0}, "BAD_BINS"),
        ({**base, "bins": 4097}, "BAD_BINS"),
        ({**base, "start_frame": 5, "end_frame_exclusive": 5}, "BAD_BOUNDS"),
        ({**base, "end_frame_exclusive": 101}, "BAD_BOUNDS"),
    ]:
        with pytest.raises(ValueError, match=code):
            library.handle(project, {}, "media.peaks", q)

    missing_audio = _artifact(project, write_audio=False)
    with pytest.raises(ValueError, match="ARTIFACT_MISSING"):
        library.handle(project, {}, "media.peaks", {**base,
                                                     "artifact_id": missing_audio["id"]})
    bad_audio = _artifact(project, audio_hash="0" * 64)
    with pytest.raises(ValueError, match="ARTIFACT_HASH_MISMATCH"):
        library.handle(project, {}, "media.peaks", {**base,
                                                     "artifact_id": bad_audio["id"]})


def test_media_peaks_sidecar_errors(project):
    base = {"start_frame": 0, "end_frame_exclusive": 100, "bins": 4}
    no_sidecar = _artifact(project, write_sidecar=False)
    with pytest.raises(ValueError, match="SIDECAR_MISSING"):
        library.handle(project, {}, "media.peaks",
                       {**base, "artifact_id": no_sidecar["id"]})
    bad_hash = _artifact(project, sidecar_hash="0" * 64)
    with pytest.raises(ValueError, match="SIDECAR_HASH_MISMATCH"):
        library.handle(project, {}, "media.peaks",
                       {**base, "artifact_id": bad_hash["id"]})
    bad_json = _artifact(project, sidecar="{")
    with pytest.raises(ValueError, match="SIDECAR_INVALID"):
        library.handle(project, {}, "media.peaks",
                       {**base, "artifact_id": bad_json["id"]})
    bad_shape = _artifact(project, sidecar=json.dumps({"schema_version": 1}))
    with pytest.raises(ValueError, match="SIDECAR_INVALID"):
        library.handle(project, {}, "media.peaks",
                       {**base, "artifact_id": bad_shape["id"]})
