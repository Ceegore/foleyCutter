"""Unit-/Fehlerpfadtests fuer foley_engine.rendering."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from foley_engine import rendering
from foley_engine.lib import render_media, render_recipe


def _cursor(row):
    return SimpleNamespace(fetchone=lambda: row, fetchall=lambda: [row] if row else [])


class _Conn:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        return _cursor(self.rows.pop(0) if self.rows else None)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _choose(monkeypatch, *, candidate_id=None, start_variant=1, taken=None,
            owns=True, name_available=None, ledger_taken=None):
    taken = taken or set()
    monkeypatch.setattr(rendering, "canonical_reserved_stem",
                        lambda *_a: "stem")
    monkeypatch.setattr(rendering, "preview_name",
                        lambda _prefix, stem, variant, extension=None:
                        f"{stem}_{variant}.{extension}")
    monkeypatch.setattr(rendering, "_variant_no_taken",
                        lambda _conn, _ns, variant: variant in taken)
    monkeypatch.setattr(rendering, "_candidate_owns_variant",
                        lambda *_a: owns)
    monkeypatch.setattr(rendering, "_namespace_name_available",
                        name_available or (lambda *_a: True))
    monkeypatch.setattr(rendering, "_exportledger_taken",
                        ledger_taken or (lambda *_a: False))
    return rendering.choose_reserved_name(
        None, namespace="ns", prefix=None, base="base", container="wav",
        candidate_id=candidate_id, start_variant=start_variant)


# ---------------------------------------------------------------------------
# Reine Helfer
# ---------------------------------------------------------------------------

def test_is_uuid_values():
    assert rendering._is_uuid("11111111-1111-4111-8111-111111111111") is True
    assert rendering._is_uuid("11111111-1111-1111-8111-111111111111") is False
    assert rendering._is_uuid("nicht-uuid") is False
    assert rendering._is_uuid(12) is False


def test_recipe_from_params_variants():
    assert rendering.recipe_from_params(None) == render_recipe.recipe()
    with pytest.raises(ValueError, match="RECIPE_INVALID"):
        rendering.recipe_from_params(["nicht", "mapping"])
    with pytest.raises(ValueError, match="RECIPE_UNKNOWN_KEY"):
        rendering.recipe_from_params({"gibt_es_nicht": 1})
    assert rendering.recipe_from_params({"bits": 16})["bits"] == 16


def test_apply_render_to_array_delegates(monkeypatch):
    called = {}

    def fake_apply(x, rate, start, end, recipe):
        called.update(x=x, rate=rate, start=start, end=end, recipe=recipe)
        return x, {"ok": True}

    monkeypatch.setattr(render_recipe, "apply", fake_apply)
    audio = np.zeros((4, 1), dtype=np.float32)
    out = rendering._apply_render_to_array(audio, 48000, 0, 4, {"a": 1})
    assert out[1] == {"ok": True} and called["rate"] == 48000


def test_render_warnings_dedup_and_filter():
    assert rendering.render_warnings({"warnings": ["a", "a", "", 5, "b", None]}) == ["a", "b"]
    assert rendering.render_warnings({"warnings": []}) == []
    assert rendering.render_warnings("kein-mapping") == []
    assert rendering.render_warnings({}) == []


def test_canonical_reserved_stem_variants():
    with pytest.raises(ValueError, match="BAD_NAME"):
        rendering.canonical_reserved_stem("p", "")
    with pytest.raises(ValueError, match="BAD_NAME"):
        rendering.canonical_reserved_stem(None, 5)
    with pytest.raises(ValueError, match="BAD_NAME"):
        rendering.canonical_reserved_stem(5, "base")
    assert rendering.canonical_reserved_stem(None, "Mein Name") == "mein_name"
    assert rendering.canonical_reserved_stem("", "Mein Name") == "mein_name"
    assert rendering.canonical_reserved_stem("pre", "base") == "pre_base"
    assert rendering.canonical_reserved_stem("pre", "pre_base") == "pre_base"
    assert rendering.canonical_reserved_stem("pre", "pre") == "pre"


def test_reservation_key():
    assert rendering._reservation_key("Clip.WAV", "wav") == "clip"
    assert rendering._reservation_key("Clip", "wav") == "clip"
    assert rendering._reservation_key("Clip.FLAC", "flac") == "clip"


def test_check_track_for_render_bounds():
    x = np.zeros((100, 1), dtype=np.float32)
    rendering._check_track_for_render(x, 10, 0, 100)
    for args in [
        (x, 0, 0, 10),
        (x, -1, 0, 10),
        (x, 10, 1.0, 10),
        (x, 10, -1, 10),
        (x, 10, 10, 10),
        (x, 10, 0, 101),
    ]:
        with pytest.raises(ValueError) as ctx:
            rendering._check_track_for_render(*args)
        assert ctx.value.args[0] in ("INVALID_TRACK", "INVALID_BOUNDS")
    # The limit is the length of the cut. The track it is cut from may be long.
    limit = rendering.MAX_CLIP_SECONDS
    long_track = np.zeros((10 * limit * 3, 1))
    rendering._check_track_for_render(long_track, 10, 5, 10 * limit + 5)
    with pytest.raises(ValueError, match="CLIP_TOO_LONG"):
        rendering._check_track_for_render(long_track, 10, 0, 10 * limit + 1)


def test_row_to_dict_variants():
    assert rendering._row_to_dict(None) == {}
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT 1 AS a, 'b' AS b").fetchone()
    assert rendering._row_to_dict(row) == {"a": 1, "b": "b"}
    conn.close()


def test_staging_root_and_artifact_dir(tmp_path):
    p = SimpleNamespace(root=tmp_path)
    staging = rendering._staging_root(p, "tag")
    assert staging == tmp_path / "scratch" / "render" / "tag" and staging.is_dir()
    with pytest.raises(ValueError, match="BAD_ARTIFACT_ID"):
        rendering._artifact_dir(p, "kaputt")
    valid = "11111111-1111-4111-8111-111111111111"
    assert rendering._artifact_dir(p, valid) == tmp_path / "artifacts" / valid


def test_safe_relative_and_relative_to_project(tmp_path):
    p = SimpleNamespace(root=tmp_path)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.wav").write_bytes(b"x")
    assert rendering._safe_relative(p, "sub/a.wav") == (tmp_path / "sub" / "a.wav").resolve()
    for rel in ("", None, "/abs", "\\abs", "../x", "a/../b"):
        with pytest.raises(ValueError, match="ARTIFACT_PATH_INVALID"):
            rendering._safe_relative(p, rel)
    assert rendering._relative_to_project(p, tmp_path / "sub" / "a.wav") == "sub/a.wav"
    with pytest.raises(ValueError, match="ARTIFACT_PATH_INVALID"):
        rendering._relative_to_project(p, tmp_path.parent / "outside.wav")


def test_safe_relative_rejects_escape_after_resolution(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    p = SimpleNamespace(root=root)
    original = Path.resolve

    def fake_resolve(self, *args, **kwargs):
        if self == root / "escape":
            return outside
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", fake_resolve)
    with pytest.raises(ValueError, match="ARTIFACT_PATH_INVALID"):
        rendering._safe_relative(p, "escape")


# ---------------------------------------------------------------------------
# Namenswahl-Konflikte
# ---------------------------------------------------------------------------

def test_choose_reserved_name_validation(monkeypatch):
    with pytest.raises(ValueError, match="BAD_NAMESPACE"):
        rendering.choose_reserved_name(None, namespace="", prefix=None,
                                       base="base", container="wav",
                                       candidate_id=None)
    with pytest.raises(ValueError, match="BAD_FORMAT"):
        rendering.choose_reserved_name(None, namespace="ns", prefix=None,
                                       base="base", container="mp3",
                                       candidate_id=None)
    monkeypatch.setattr(rendering, "canonical_reserved_stem", lambda *_a: "")
    with pytest.raises(ValueError, match="BAD_NAME"):
        rendering.choose_reserved_name(None, namespace="ns", prefix=None,
                                       base="base", container="wav",
                                       candidate_id=None)
    monkeypatch.setattr(rendering, "canonical_reserved_stem", lambda *_a: "stem")
    for bad in (0, 2**31):
        with pytest.raises(ValueError, match="BAD_VARIANT"):
            rendering.choose_reserved_name(None, namespace="ns", prefix=None,
                                           base="base", container="wav",
                                           candidate_id=None, start_variant=bad)


def test_choose_reserved_name_conflict_paths(monkeypatch):
    assert _choose(monkeypatch, taken={1}) == (2, "stem_2.wav", "stem")
    assert _choose(monkeypatch, taken={1}, candidate_id="c", owns=True) == \
        (1, "stem_1.wav", "stem")
    assert _choose(monkeypatch, taken={1}, candidate_id="c", owns=False) == \
        (2, "stem_2.wav", "stem")
    assert _choose(monkeypatch, name_available=lambda _c, key, _cid: not key.endswith("001")) == \
        (2, "stem_2.wav", "stem")
    assert _choose(monkeypatch,
                   ledger_taken=lambda _c, name: name == "stem_1.wav") == \
        (2, "stem_2.wav", "stem")


def test_choose_reserved_name_guard_exhaustion(monkeypatch):
    _choose(monkeypatch)  # konfiguriert die Helfer
    monkeypatch.setattr(rendering, "_variant_no_taken", lambda *_a: True)
    with pytest.raises(ValueError, match="NAME_CONFLICT"):
        rendering.choose_reserved_name(None, namespace="ns", prefix=None,
                                       base="base", container="wav",
                                       candidate_id=None)


# ---------------------------------------------------------------------------
# _load_track_parent
# ---------------------------------------------------------------------------

def _parent_fixture(tmp_path):
    root = tmp_path / "parent-project"
    root.mkdir()
    audio_bytes = b"audio"
    sidecar_bytes = b"{}"
    audio = root / "audio.wav"
    sidecar = root / "audio.wav.provenance.json"
    audio.write_bytes(audio_bytes)
    sidecar.write_bytes(sidecar_bytes)
    track_id = "11111111-1111-4111-8111-111111111111"
    artifact_id = "22222222-2222-4222-8222-222222222222"
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE track (
            id TEXT PRIMARY KEY, source_id TEXT, parent_track_id TEXT,
            artifact_id TEXT, sample_rate INTEGER, channel_count INTEGER,
            channel_layout TEXT, frame_count INTEGER, stream_index INTEGER
        );
        CREATE TABLE artifact (
            id TEXT PRIMARY KEY, owner_type TEXT, owner_id TEXT,
            artifact_role TEXT, relative_audio_path TEXT,
            relative_sidecar_path TEXT, audio_hash TEXT, sidecar_hash TEXT,
            size_bytes INTEGER, tech_json TEXT, state TEXT
        );
        """
    )
    conn.execute(
        "INSERT INTO track(id,source_id,parent_track_id,artifact_id,sample_rate,"
        "channel_count,channel_layout,frame_count,stream_index) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (track_id, "source-1", None, artifact_id, 48000, 1, "mono", 10, 0),
    )
    conn.execute(
        "INSERT INTO artifact(id,owner_type,owner_id,artifact_role,"
        "relative_audio_path,relative_sidecar_path,audio_hash,sidecar_hash,"
        "size_bytes,tech_json,state) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (artifact_id, "track", track_id, "pcm_master", "audio.wav",
         "audio.wav.provenance.json", _sha(audio_bytes), _sha(sidecar_bytes),
         len(audio_bytes), "{}", "published"),
    )
    p = SimpleNamespace(root=root, db=conn)
    return p, conn, track_id, artifact_id, audio, sidecar


def test_load_track_parent_errors_and_success(tmp_path):
    p, conn, track_id, artifact_id, audio, sidecar = _parent_fixture(tmp_path)

    def expect(code, tid=track_id):
        with pytest.raises(ValueError) as ctx:
            rendering._load_track_parent(p, tid)
        assert ctx.value.args[0] == code

    expect("INVALID_TRACK_ID", "kaputt")
    expect("TRACK_NOT_FOUND", "33333333-3333-4333-8333-333333333333")
    conn.execute("UPDATE track SET artifact_id='bad' WHERE id=?", (track_id,))
    expect("TRACK_ARTIFACT_MISSING")
    conn.execute("UPDATE track SET artifact_id=? WHERE id=?", (artifact_id, track_id))
    conn.execute("DELETE FROM artifact")
    expect("ARTIFACT_NOT_FOUND")

    def restore_artifact(state="published", audio_hash=None, sidecar_hash=None):
        conn.execute(
            "INSERT INTO artifact(id,owner_type,owner_id,artifact_role,"
            "relative_audio_path,relative_sidecar_path,audio_hash,sidecar_hash,"
            "size_bytes,tech_json,state) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (artifact_id, "track", track_id, "pcm_master", "audio.wav",
             "audio.wav.provenance.json",
             audio_hash or _sha(b"audio"), sidecar_hash or _sha(b"{}"),
             len(b"audio"), "{}", state),
        )

    restore_artifact(state="pending")
    expect("ARTIFACT_NOT_PUBLISHED")
    conn.execute("DELETE FROM artifact")
    restore_artifact()

    audio.unlink()
    expect("ARTIFACT_MISSING")
    audio.write_bytes(b"audio")
    sidecar.unlink()
    expect("ARTIFACT_MISSING")
    sidecar.write_bytes(b"{}")
    conn.execute("UPDATE artifact SET audio_hash=? WHERE id=?",
                 ("0" * 64, artifact_id))
    expect("HASH_MISMATCH")
    conn.execute("UPDATE artifact SET audio_hash=? WHERE id=?",
                 (_sha(b"audio"), artifact_id))
    conn.execute("UPDATE artifact SET sidecar_hash=? WHERE id=?",
                 ("0" * 64, artifact_id))
    expect("SIDECAR_INVALID")
    conn.execute("UPDATE artifact SET sidecar_hash=? WHERE id=?",
                 (_sha(b"{}"), artifact_id))

    result = rendering._load_track_parent(p, track_id)
    assert result["track_id"] == track_id
    assert result["artifact_id"] == artifact_id
    assert result["frame_count"] == 10 and result["sample_rate"] == 48000
    assert result["audio_path"] == audio.resolve()
    assert result["sidecar_path"] == sidecar.resolve()
    conn.close()


# ---------------------------------------------------------------------------
# JSON/Fingerprint
# ---------------------------------------------------------------------------

def test_json_dump_and_format_fingerprint_errors():
    with pytest.raises(ValueError, match="ARTIFACT_TECH_INVALID"):
        rendering._json_dump({"x": object()})
    with pytest.raises(ValueError, match="ARTIFACT_TECH_INVALID"):
        rendering._format_fingerprint({})
    with pytest.raises(ValueError, match="ARTIFACT_TECH_INVALID"):
        rendering._format_fingerprint("kein Mapping")
    fingerprint = rendering._format_fingerprint({
        "trace": {"recipe_hash": "r"},
        "output": {"container": "wav", "codec": "pcm_s24le", "bits": 24},
        "recipe": {"container": "wav"},
    })
    assert isinstance(fingerprint, str) and len(fingerprint) == 64


# ---------------------------------------------------------------------------
# materialize_render
# ---------------------------------------------------------------------------

VALID_ARTIFACT = "44444444-4444-4444-8444-444444444444"


def _materialize_fixture(tmp_path):
    root = tmp_path / "materialize"
    root.mkdir()
    p = SimpleNamespace(root=root)
    track = {"audio_path": "audio.wav",
             "sidecar_path": "audio.wav.provenance.json", "frame_count": 100}
    recipe = {"container": "wav"}
    common = {
        "track": track, "recipe": recipe, "interval_start": 0,
        "interval_end": 100, "filename": "out.wav",
        "artifact_id": VALID_ARTIFACT,
    }
    return p, common


def test_materialize_render_validation_errors(tmp_path):
    p, common = _materialize_fixture(tmp_path)
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        rendering.materialize_render(p, {"ffmpeg": "ff"}, **common)
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        rendering.materialize_render(p, {"ffprobe": "fp"}, **common)
    tools = {"ffmpeg": "ff", "ffprobe": "fp"}
    with pytest.raises(ValueError, match="BAD_ARTIFACT_ID"):
        rendering.materialize_render(
            p, tools, **{**common, "artifact_id": "kaputt"})
    for bad_name in ("", None, "dir/out.wav"):
        with pytest.raises(ValueError, match="BAD_NAME"):
            rendering.materialize_render(
                p, tools, **{**common, "filename": bad_name})
    with pytest.raises(ValueError, match="BAD_FORMAT"):
        rendering.materialize_render(
            p, tools, **{**common, "filename": "out.flac"})
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        rendering.materialize_render(
            p, tools, **{**common, "interval_start": -1})
    work = p.root / "scratch" / "render" / VALID_ARTIFACT / "render"
    work.mkdir(parents=True)
    with pytest.raises(ValueError, match="RENDER_STAGING_CONFLICT"):
        rendering.materialize_render(p, tools, **common)


def test_materialize_render_verify_paths(tmp_path, monkeypatch):
    p, common = _materialize_fixture(tmp_path)
    tools = {"ffmpeg": "ff", "ffprobe": "fp"}
    monkeypatch.setattr(render_media, "materialize",
                        lambda *_a, **_k: {"receipt": True})

    def raise_verify(*_a):
        raise ValueError("VERIFY_BOOM")

    monkeypatch.setattr(render_media, "verify_render", raise_verify)
    with pytest.raises(ValueError, match="VERIFY_BOOM"):
        rendering.materialize_render(p, tools, **common)

    monkeypatch.setattr(render_media, "verify_render", lambda *_a: {})
    with pytest.raises(ValueError, match="RENDER_VERIFY_FAILED"):
        rendering.materialize_render(p, tools, **common)

    monkeypatch.setattr(render_media, "verify_render",
                        lambda *_a: {"recipe_replay": "pass", "audio": "fail"})
    with pytest.raises(ValueError, match="RENDER_VERIFY_FAILED"):
        rendering.materialize_render(p, tools, **common)

    monkeypatch.setattr(render_media, "verify_render",
                        lambda *_a: {"recipe_replay": "pass", "audio": "pass"})
    result = rendering.materialize_render(p, tools, **common)
    expected_work = p.root / "scratch" / "render" / VALID_ARTIFACT / "render"
    assert result["staging_dir"] == expected_work
    assert result["audio"] == expected_work / "out.wav"
    assert result["sidecar"] == expected_work / "out.wav.provenance.json"
    assert result["format_receipt"] == {"receipt": True}
    assert result["verification"]["recipe_replay"] == "pass"


# ---------------------------------------------------------------------------
# verify_artifact
# ---------------------------------------------------------------------------

def _artifact_fixture(tmp_path):
    audio = tmp_path / "audio.wav"
    sidecar = tmp_path / "audio.wav.provenance.json"
    audio.write_bytes(b"audio")
    sidecar.write_bytes(b"{}")
    row = {
        "id": "55555555-5555-4555-8555-555555555555",
        "state": "published",
        "relative_audio_path": "audio.wav",
        "relative_sidecar_path": "audio.wav.provenance.json",
        "audio_hash": _sha(b"audio"),
        "sidecar_hash": _sha(b"{}"),
        "size_bytes": 5,
        "tech_json": json.dumps(
            {"track_id": "66666666-6666-4666-8666-666666666666"}),
    }
    return audio, sidecar, row


def _verify(monkeypatch, p, row, artifact_id="55555555-5555-4555-8555-555555555555",
            tools=None):
    p.db = _Conn([row]) if row is not None else _Conn([])
    monkeypatch.setattr(rendering, "_load_track_parent",
                        lambda *_a: {"audio_path": p.root / "audio.wav",
                                     "sidecar_path": p.root / "audio.wav.provenance.json"})
    return rendering.verify_artifact(
        p, tools if tools is not None else {"ffmpeg": "ff", "ffprobe": "fp"},
        artifact_id)


def test_verify_artifact_precheck_errors(tmp_path, monkeypatch):
    audio, sidecar, row = _artifact_fixture(tmp_path)
    p = SimpleNamespace(root=tmp_path)
    with pytest.raises(ValueError, match="BAD_ARTIFACT_ID"):
        rendering.verify_artifact(p, {}, "kaputt")
    with pytest.raises(ValueError, match="ARTIFACT_NOT_FOUND"):
        _verify(monkeypatch, p, None)
    with pytest.raises(ValueError, match="ARTIFACT_NOT_PUBLISHED"):
        _verify(monkeypatch, p, {**row, "state": "pending"})
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        _verify(monkeypatch, p, {**row, "audio_hash": "0" * 64})
    with pytest.raises(ValueError, match="SIDECAR_INVALID"):
        _verify(monkeypatch, p, {**row, "sidecar_hash": "0" * 64})
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        _verify(monkeypatch, p, {**row, "size_bytes": 6})
    with pytest.raises(ValueError, match="TRACK_ARTIFACT_MISSING"):
        _verify(monkeypatch, p, {**row, "tech_json": "{}"})

    audio.unlink()
    with pytest.raises(ValueError, match="ARTIFACT_MISSING"):
        _verify(monkeypatch, p, row)
    audio.write_bytes(b"audio")
    sidecar.unlink()
    with pytest.raises(ValueError, match="ARTIFACT_MISSING"):
        _verify(monkeypatch, p, row)
    sidecar.write_bytes(b"{}")

    with pytest.raises(ValueError, match="TOOL_MISSING"):
        _verify(monkeypatch, p, row, tools={})


def test_verify_artifact_verify_paths(tmp_path, monkeypatch):
    audio, sidecar, row = _artifact_fixture(tmp_path)
    p = SimpleNamespace(root=tmp_path)

    def known(*_a, **_k):
        raise ValueError("PARENT_OR_BUILD_MISMATCH")

    monkeypatch.setattr(render_media, "verify_render", known)
    with pytest.raises(ValueError) as ctx:
        _verify(monkeypatch, p, row)
    assert str(ctx.value) == "PARENT_OR_BUILD_MISMATCH"

    def unknown(*_a, **_k):
        raise ValueError("irgendein_fehler")

    monkeypatch.setattr(render_media, "verify_render", unknown)
    with pytest.raises(ValueError, match="RENDER_VERIFY_FAILED"):
        _verify(monkeypatch, p, row)

    for status in (
        {"recipe_replay": "fail", "audio": "pass"},
        {"recipe_replay": "pass", "audio": "fail"},
        {"recipe_replay": "pass", "audio": "pass", "output": "pass"},
    ):
        monkeypatch.setattr(render_media, "verify_render",
                            lambda *_a, status=status, **_k: status)
        with pytest.raises(ValueError, match="RENDER_VERIFY_FAILED"):
            _verify(monkeypatch, p, row)

    # An artifact rendered by an earlier engine build stays verifiable: the
    # caller allows it explicitly and accepts the "other_build" status.
    seen = {}

    def other_build(*_a, **k):
        seen.update(k)
        return {"recipe_replay": "other_build", "audio": "pass"}

    monkeypatch.setattr(render_media, "verify_render", other_build)
    assert _verify(monkeypatch, p, row)["verification"]["recipe_replay"] == "other_build"
    assert seen == {"allow_other_build": True}

    monkeypatch.setattr(render_media, "verify_render",
                        lambda *_a, **_k: {"recipe_replay": "pass", "audio": "pass"})
    result = _verify(monkeypatch, p, row)
    assert result["artifact_id"] == row["id"]
    assert result["sha256"] == row["audio_hash"]
    assert result["sidecar_sha256"] == row["sidecar_hash"]
    assert result["audio"] == audio.resolve()
    assert result["verification"]["audio"] == "pass"


# ---------------------------------------------------------------------------
# persist_render_artifact
# ---------------------------------------------------------------------------

def _persist_fixture(tmp_path, name="persist"):
    root = tmp_path / name
    root.mkdir()
    stage = tmp_path / (name + "-stage")
    stage.mkdir()
    audio = stage / "clip.wav"
    sidecar = stage / "clip.wav.provenance.json"
    audio.write_bytes(b"audio")
    sidecar.write_bytes(b"{}")
    p = SimpleNamespace(root=root)
    common = dict(
        artifact_id=VALID_ARTIFACT, owner_type="assignment", owner_id="a-1",
        track_id="track-1", staging={"audio": audio, "sidecar": sidecar},
        tech={"trace": {}, "output": {}, "recipe": {}}, source={},
    )
    return p, common, stage, root / "artifacts" / VALID_ARTIFACT


class _RecordConn:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=()):
        self.calls.append((sql, params))


class _FailConn:
    def execute(self, *_a, **_k):
        raise RuntimeError("db kaputt")


def test_persist_render_artifact_exists_and_sidecar_rollback(tmp_path, monkeypatch):
    p, common, stage, target = _persist_fixture(tmp_path, "persist-exists")
    target.mkdir(parents=True)
    with pytest.raises(ValueError, match="ARTIFACT_EXISTS"):
        rendering.persist_render_artifact(_RecordConn(), p, **common)

    p2, common2, stage2, target2 = _persist_fixture(tmp_path, "persist-sidecar")
    original = os.replace
    calls = {"n": 0}

    def flaky(source, destination):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("sidecar")
        return original(source, destination)

    monkeypatch.setattr(rendering.os, "replace", flaky)
    with pytest.raises(ValueError, match="PUBLISH_FAILED"):
        rendering.persist_render_artifact(_RecordConn(), p2, **common2)
    assert common2["staging"]["audio"].is_file()
    assert common2["staging"]["sidecar"].is_file()


def test_persist_render_artifact_db_failure_rolls_back(tmp_path):
    p, common, stage, target = _persist_fixture(tmp_path, "persist-db")
    with pytest.raises(RuntimeError, match="db kaputt"):
        rendering.persist_render_artifact(_FailConn(), p, **common)
    assert common["staging"]["audio"].is_file()
    assert common["staging"]["sidecar"].is_file()
    assert not target.exists()


def test_persist_render_artifact_db_failure_with_rollback_error(tmp_path, monkeypatch):
    p, common, stage, target = _persist_fixture(tmp_path, "persist-db2")
    original = os.replace
    calls = {"n": 0}

    def flaky(source, destination):
        calls["n"] += 1
        if calls["n"] > 2:
            raise OSError("rollback")
        return original(source, destination)

    monkeypatch.setattr(rendering.os, "replace", flaky)
    with pytest.raises(RuntimeError, match="db kaputt"):
        rendering.persist_render_artifact(_FailConn(), p, **common)
    assert target.exists()


def test_persist_render_artifact_db_failure_with_missing_target_files(tmp_path):
    p, common, stage, target = _persist_fixture(tmp_path, "persist-db3")

    class DeleteThenFail:
        def execute(self, *_a, **_k):
            (target / "clip.wav").unlink(missing_ok=True)
            (target / "clip.wav.provenance.json").unlink(missing_ok=True)
            raise RuntimeError("db kaputt")

    with pytest.raises(RuntimeError, match="db kaputt"):
        rendering.persist_render_artifact(DeleteThenFail(), p, **common)
    assert not target.exists()


def test_persist_render_artifact_success_and_source_fields(tmp_path):
    p, common, stage, target = _persist_fixture(tmp_path, "persist-ok")
    conn = _RecordConn()
    result = rendering.persist_render_artifact(
        conn, p, **{**common, "publish": False,
                    "source": {"assignment_id": "a-1",
                               "source_sha256": "s" * 64,
                               "source_original_basename": "orig.wav"}})
    assert result["artifact_id"] == VALID_ARTIFACT
    assert result["audio"] == target / "clip.wav"
    assert result["sidecar"] == target / "clip.wav.provenance.json"
    assert result["audio_hash"] == _sha(b"audio")
    assert result["sidecar_hash"] == _sha(b"{}")
    assert result["size_bytes"] == 5 and result["track_id"] == "track-1"
    assert len(conn.calls) == 1
    stored = json.loads(conn.calls[0][1][10])
    assert stored["assignment_id"] == "a-1"
    assert stored["source_sha256"] == "s" * 64
    assert stored["source_original_basename"] == "orig.wav"
    assert conn.calls[0][1][11] == "pending"

    p2, common2, stage2, target2 = _persist_fixture(tmp_path, "persist-ok2")
    conn2 = _RecordConn()
    result2 = rendering.persist_render_artifact(conn2, p2, **common2)
    assert result2["artifact_id"] == VALID_ARTIFACT
    assert len(conn2.calls) == 1


# ---------------------------------------------------------------------------
# DB-/Namenshelfer (Fake-Connections)
# ---------------------------------------------------------------------------

def test_namespace_and_variant_helpers():
    no_row = _Conn([])
    assert rendering._namespace_name_available(no_row, "k", None) is True

    row = {"candidate_id": "cand-1"}
    assert rendering._namespace_name_available(_Conn([row]), "k", None, "cand-1") is True
    assert rendering._namespace_name_available(_Conn([row]), "k", "cand-1") is True
    assert rendering._namespace_name_available(_Conn([row]), "k", "cand-2") is False
    assert rendering._namespace_name_available(_Conn([row]), "k", None) is False

    assert rendering._variant_no_taken(_Conn([]), "ns", 1) is False
    assert rendering._variant_no_taken(_Conn([(1,)]), "ns", 1) is True
    assert rendering._exportledger_taken(_Conn([]), "f.wav") is False
    assert rendering._exportledger_taken(_Conn([(1,)]), "f.wav") is True

    assert rendering._candidate_owns_variant(_Conn([]), "c", "ns", 1) is False
    match = {"name_namespace": "ns", "variant_no": "1"}
    mismatch = {"name_namespace": "andere", "variant_no": "1"}
    assert rendering._candidate_owns_variant(_Conn([match]), "c", "ns", 1) is True
    assert rendering._candidate_owns_variant(_Conn([mismatch]), "c", "ns", 1) is False


# ---------------------------------------------------------------------------
# Parent-Aufloesung / render_slice
# ---------------------------------------------------------------------------

def test_resolve_parent_for_render_variants(monkeypatch):
    track = {
        "audio_path": "a.wav", "sidecar_path": "a.wav.provenance.json",
        "artifact_id": "11111111-1111-4111-8111-111111111111",
        "sample_rate": 48000, "channel_count": 2, "frame_count": 100,
    }
    with pytest.raises(ValueError, match="TOOL_MISSING"):
        rendering._resolve_parent_for_render(None, {}, track)
    tools = {"ffmpeg": "ff", "ffprobe": "fp"}

    def fail(*_a):
        raise ValueError("PARENT_MISSING")

    monkeypatch.setattr(render_media, "parent", fail)
    with pytest.raises(ValueError, match="PARENT_MISSING"):
        rendering._resolve_parent_for_render(None, tools, track)

    info = {"artifact_id": track["artifact_id"], "sample_rate": 48000,
            "channels": 2, "frames": 100}
    x = object()
    monkeypatch.setattr(render_media, "parent", lambda *_a: (dict(info), x, "native"))
    assert rendering._resolve_parent_for_render(None, tools, track) == (x, info, "native")

    for key, value in (("artifact_id", "andere"), ("sample_rate", 44100),
                       ("channels", 1), ("frames", 99)):
        bad = dict(info)
        bad[key] = value
        monkeypatch.setattr(render_media, "parent",
                            lambda *_a, bad=bad: (bad, x, "native"))
        with pytest.raises(ValueError, match="PARENT_MISMATCH"):
            rendering._resolve_parent_for_render(None, tools, track)


def test_render_slice_validation_and_delegation(monkeypatch):
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        rendering.render_slice([0.0] * 10, 10, 0, 10, {})
    audio = np.zeros((100, 1), dtype=np.float32)
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        rendering.render_slice(audio, 10, 0, 101, {})

    sentinel = (audio, {"trace": []})
    monkeypatch.setattr(rendering, "_apply_render_to_array",
                        lambda *_a: sentinel)
    assert rendering.render_slice(audio, 10, 0, 100, {"bits": 16}) is sentinel
