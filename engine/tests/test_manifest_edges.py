"""Rand- und Fehlerpfadtests fuer foley_engine.manifest."""

from __future__ import annotations

import copy

import pytest

from foley_engine import manifest

U1 = "00000000-0000-4000-8000-000000000001"
U2 = "00000000-0000-4000-8000-000000000002"
U3 = "00000000-0000-4000-8000-000000000003"


def _entry(**overrides):
    row = {
        "candidate_id": U1, "revision_id": U2, "artifact_id": U3,
        "format_hash": "a" * 64, "sample_rate": 48000, "channels": 2,
        "frames": 10, "name": "a.wav", "path": "a.wav",
        "audio_sha256": "b" * 64, "sidecar_sha256": "c" * 64,
        "size_bytes": 1, "sidecar_size_bytes": 1,
        "stable_fingerprint": "d" * 64, "action": "new",
    }
    row.update(overrides)
    return row


def _run():
    return {"run_id": U1, "project_id": U2, "target_id": U3,
            "logical_target_id": "target", "delivery_kind": "folder",
            "mode": "full", "created_at": "2026-01-01T00:00:00Z"}


def test_manifest_error_and_member_name_errors():
    err = manifest.ManifestError("CODE", "message")
    assert err.code == "CODE" and str(err) == "message"
    assert str(manifest.ManifestError("CODE")) == "CODE"
    for args, code in (
        ((None,), "BAD_MEMBER"), (("a" * 241,), "BAD_MEMBER"),
        (("e\u0301",), "BAD_MEMBER_NFC"), (("a\\b",), "BAD_MEMBER_SEPARATOR"),
        (("a:b",), "BAD_MEMBER_SEPARATOR"), (("/a",), "BAD_MEMBER_SEPARATOR"),
        (("a/",), "BAD_MEMBER_SEPARATOR"), (("a//b",), "BAD_MEMBER_COMPONENT"),
        (("a" * 101,), "BAD_MEMBER_COMPONENT"), (("a.",), "BAD_MEMBER_DOT"),
        (("a ",), "BAD_MEMBER_DOT"), (("a..b",), "BAD_MEMBER_DOTDOT"),
        (("CON.txt",), "BAD_MEMBER_RESERVED"), (("a b",), "BAD_MEMBER_CHARSET"),
    ):
        with pytest.raises(manifest.ManifestError) as caught:
            manifest.member_name(*args)
        assert caught.value.code == code
    assert manifest.member_name("A/B.wav") == "a/b.wav"


def test_pair_and_member_set_errors():
    with pytest.raises(manifest.ManifestError, match="BAD_AUDIO_NAME"):
        manifest.check_pair_names(None)
    with pytest.raises(manifest.ManifestError, match="BAD_AUDIO_EXT"):
        manifest.check_pair_names("a.mp3")
    with pytest.raises(manifest.ManifestError, match="BAD_AUDIO_NFC"):
        manifest.check_pair_names("e\u0301.wav")
    with pytest.raises(manifest.ManifestError, match="FLAT_FILE_NAME"):
        manifest.check_pair_names("dir/a.wav")
    manifest.check_pair_names("a.wav")
    with pytest.raises(manifest.ManifestError, match="NAME_COLLISION"):
        manifest.check_member_set(["a.wav", "A.wav"])
    with pytest.raises(manifest.ManifestError, match="FILE_DIRECTORY_COLLISION"):
        manifest.check_member_set(["a", "a/b"])
    manifest.check_member_set(["a.wav", "dir/b.wav"])


def test_parse_errors():
    with pytest.raises(manifest.ManifestError, match="BAD_RAW"):
        manifest.parse("not bytes")
    with pytest.raises(manifest.ManifestError, match="MANIFEST_LIMIT"):
        manifest.parse(b"{}", limit=1)
    with pytest.raises(manifest.ManifestError, match="MANIFEST_UTF8"):
        manifest.parse(b"\xff")
    with pytest.raises(manifest.ManifestError, match="DUPLICATE_KEY"):
        manifest.parse(b'{"a":1,"a":2}')
    with pytest.raises(manifest.ManifestError, match="NON_FINITE"):
        manifest.parse(b"NaN")
    with pytest.raises(manifest.ManifestError, match="MANIFEST_JSON"):
        manifest.parse(b"{")
    with pytest.raises(manifest.ManifestError, match="MANIFEST_ROOT"):
        manifest.parse(b"[]")
    assert manifest.parse(b'{"a":1}') == {"a": 1}
    assert manifest._finite_float("1.5") == 1.5
    with pytest.raises(manifest.ManifestError, match="NON_FINITE"):
        manifest._finite_float("inf")


def test_dumps_and_hash_errors():
    assert manifest.sha256_bytes(b"x") == manifest.sha256_bytes(b"x")
    assert manifest.dumps({"b": 1, "a": 2}) == b'{"a":2,"b":1}'
    with pytest.raises(manifest.ManifestError, match="MANIFEST_SERIALIZE"):
        manifest.dumps({"a": object()})
    with pytest.raises(manifest.ManifestError, match="MANIFEST_SERIALIZE"):
        manifest.dumps({"a": float("nan")})


def test_validate_entry_errors():
    manifest.validate_entry(_entry())
    with pytest.raises(manifest.ManifestError, match="ENTRY_TYPE"):
        manifest.validate_entry([])
    with pytest.raises(manifest.ManifestError, match="ENTRY_KEYS"):
        manifest.validate_entry({"candidate_id": U1})
    for key, code in (("candidate_id", "ENTRY_CANDIDATE"),
                      ("revision_id", "ENTRY_REVISION"),
                      ("artifact_id", "ENTRY_ARTIFACT")):
        with pytest.raises(manifest.ManifestError) as caught:
            manifest.validate_entry(_entry(**{key: "x"}))
        assert caught.value.code == code
    for key, code in (("format_hash", "ENTRY_FORMAT_HASH"),
                      ("audio_sha256", "ENTRY_AUDIO_SHA"),
                      ("sidecar_sha256", "ENTRY_SIDECAR_SHA"),
                      ("stable_fingerprint", "ENTRY_FINGERPRINT")):
        with pytest.raises(manifest.ManifestError) as caught:
            manifest.validate_entry(_entry(**{key: "x"}))
        assert caught.value.code == code
    for key, value, code in (
        ("sample_rate", 0, "ENTRY_RATE"),
        ("channels", 0, "ENTRY_CHANNELS"),
        ("frames", -1, "ENTRY_FRAMES"),
        ("size_bytes", -1, "ENTRY_SIZE"),
        ("sidecar_size_bytes", -1, "ENTRY_SIDECAR_SIZE"),
        ("action", "bad", "ENTRY_ACTION"),
    ):
        with pytest.raises(manifest.ManifestError) as caught:
            manifest.validate_entry(_entry(**{key: value}))
        assert caught.value.code == code
    with pytest.raises(manifest.ManifestError, match="BAD_AUDIO_EXT"):
        manifest.validate_entry(_entry(name="a.txt", path="a.txt"))
    with pytest.raises(manifest.ManifestError, match="ENTRY_PATH_NAME"):
        manifest.validate_entry(_entry(path="b.wav"))


def test_validate_errors_and_build_expected_members():
    entry = _entry()
    built = manifest.build(_run(), [entry])
    assert built["entries"][0]["name"] == "a.wav"
    manifest.validate(built)
    manifest.validate(built, expected_members=[
        "a.wav", "a.wav.provenance.json"])
    expected = manifest.expected_members(built)
    assert expected["a.wav"]["sha256"] == entry["audio_sha256"]
    assert expected["a.wav.provenance.json"]["size_bytes"] == 1
    assert manifest.expected_members(built)["a.wav"]["size_bytes"] == 1

    with pytest.raises(manifest.ManifestError, match="ROOT_TYPE"):
        manifest.validate([])
    bad = copy.deepcopy(built)
    bad["extra"] = 1
    with pytest.raises(manifest.ManifestError, match="ROOT_KEYS"):
        manifest.validate(bad)
    for key, value, code in (
        ("schema", "bad", "SCHEMA"), ("run_id", "x", "RUN_ID"),
        ("project_id", "x", "PROJECT_ID"), ("target_id", "x", "TARGET_ID"),
        ("logical_target_id", "", "LOGICAL_ID"),
        ("delivery_kind", "bad", "DELIVERY_KIND"), ("mode", "bad", "MODE"),
        ("created_at", "bad", "CREATED_AT"),
    ):
        bad = copy.deepcopy(built)
        bad[key] = value
        with pytest.raises(manifest.ManifestError) as caught:
            manifest.validate(bad)
        assert caught.value.code == code
    bad = copy.deepcopy(built)
    bad["entries"] = "x"
    with pytest.raises(manifest.ManifestError, match="ENTRIES"):
        manifest.validate(bad)
    bad["entries"] = [entry] * 100001
    with pytest.raises(manifest.ManifestError, match="ENTRIES"):
        manifest.validate(bad)
    second = _entry(name="b.wav", path="b.wav")
    dup = copy.deepcopy(built)
    dup["entries"] = [entry, second]
    with pytest.raises(manifest.ManifestError, match="DUPLICATE_CANDIDATE"):
        manifest.validate(dup)
    with pytest.raises(manifest.ManifestError, match="MEMBER_SET_MISMATCH"):
        manifest.validate(built, expected_members=["x"])
