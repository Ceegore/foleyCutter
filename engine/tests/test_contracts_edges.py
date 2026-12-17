"""Rand- und Fehlerpfadtests fuer foley_engine.lib.contracts."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from foley_engine.lib import contracts


def test_strict_json_error_paths():
    with pytest.raises(ValueError, match="DUPLICATE_KEY"):
        contracts.strict_json(b'{"a":1,"a":2}')
    with pytest.raises(ValueError, match="UNSAFE_INTEGER"):
        contracts.strict_json(str(contracts.MAX_SAFE + 1).encode())
    with pytest.raises(ValueError, match="NON_FINITE"):
        contracts.strict_json(b"NaN")
    with pytest.raises(ValueError, match="NON_FINITE"):
        contracts.strict_json(b"1e400")
    with pytest.raises(ValueError, match="UNSAFE_INTEGER"):
        contracts.strict_json(b"9007199254740992.0")
    with pytest.raises(ValueError, match="JSON_LIMIT"):
        contracts.strict_json(b"{}", limit=1)
    deep = ("[" * 66 + "0" + "]" * 66).encode()
    with pytest.raises(ValueError, match="JSON_DEPTH"):
        contracts.strict_json(deep)
    with pytest.raises(ValueError, match="BAD_JSON"):
        contracts.strict_json(b'"\\ud800"')
    with pytest.raises(ValueError, match="BAD_JSON"):
        contracts.strict_json(b"\xff")
    assert contracts.strict_json(b'{"a":[1,true,null]}') == {
        "a": [1, True, None]}


def test_canonical_hash_validation():
    assert len(contracts.canonical_hash({"b": 1, "a": [True, None, "x"]})) == 64
    for value in (1.0, contracts.MAX_SAFE + 1, [1.0], {1: "x"}, (1, 2)):
        with pytest.raises(ValueError, match="NON_CANONICAL_HASH_DTO"):
            contracts.canonical_hash(value)


def test_tool_identity_and_stat(tmp_path):
    base = dict(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4, st_ctime_ns=5)
    assert contracts._tool_identity(SimpleNamespace(**base))[-1] == -1
    assert contracts._tool_identity(SimpleNamespace(
        **base, st_birthtime_ns=123))[-1] == 123
    assert contracts._tool_identity(SimpleNamespace(
        **base, st_birthtime=1.5))[-1] == 1_500_000_000
    with pytest.raises(ValueError, match="TOOL_NOT_REGULAR"):
        contracts._tool_stat(tmp_path)
    file = tmp_path / "tool.bin"
    file.write_bytes(b"abc")
    assert len(contracts._tool_stat(file)) == 6


def test_tool_sha256_cache_and_change(tmp_path, monkeypatch):
    file = tmp_path / "tool.bin"
    file.write_bytes(b"abc")
    digest = hashlib.sha256(b"abc").hexdigest()
    contracts._TOOL_CACHE.clear()
    assert contracts.tool_sha256(file) == digest
    assert contracts.tool_sha256(file) == digest
    for i in range(17):
        other = tmp_path / f"other{i}.bin"
        other.write_bytes(b"x")
        contracts.tool_sha256(other)
    assert len(contracts._TOOL_CACHE) <= 16
    changed = tmp_path / "changed.bin"
    changed.write_bytes(b"old")

    def mutate(path):
        Path(path).write_bytes(b"new-long-content")
        return hashlib.sha256(b"new-long-content").hexdigest()

    monkeypatch.setattr(contracts, "sha256_file", mutate)
    with pytest.raises(ValueError, match="TOOL_CHANGED"):
        contracts.tool_sha256(changed)


def test_normalize_token_errors_and_normalization():
    with pytest.raises(ValueError, match="BAD_NAME"):
        contracts.normalize_token(None)
    with pytest.raises(ValueError, match="BAD_NAME"):
        contracts.normalize_token("x" * 4097)
    for bad in ("", ".", "..", "a..b", "a/b", "a:b", "a*b", "a\x00b",
                "a\nb", "a.", "CON", "con.txt", "LPT1"):
        with pytest.raises(ValueError, match="UNSAFE_NAME"):
            contracts.normalize_token(bad)
    with pytest.raises(ValueError, match="UNSAFE_NORMALIZED_NAME"):
        contracts.normalize_token("___")
    assert contracts.normalize_token(".wav") == "wav"
    assert contracts.normalize_token("Foo.WAV") == "foo"
    assert contracts.normalize_token("Foo.WAV", strip_extension=False) == "foo_wav"
    assert contracts.normalize_token("ÄÖÜß.wav") == "aeoeuess"
    assert contracts.normalize_token("a__b") == "a_b"
    assert contracts.normalize_token("Hello World.wav") == "hello_world"


def test_parse_filename_hint_paths():
    with pytest.raises(ValueError, match="PROMPT_LIMIT"):
        contracts.parse_filename_hint("x" * (contracts.MAX_LINE + 1))
    assert contracts.parse_filename_hint("Filename: Foo.wav") == "Foo.wav"
    assert contracts.parse_filename_hint("**Filename:** Foo.wav") == "Foo.wav"
    assert contracts.parse_filename_hint("Filename: `Foo.wav`") == "Foo.wav"
    fenced = "```\nFilename: Foo.wav\n```\nFilename: Bar.wav"
    assert contracts.parse_filename_hint(fenced) == "Bar.wav"
    assert contracts.parse_filename_hint(
        "```\n~~~~\nFilename: Foo.wav\n```") is None
    with pytest.raises(ValueError, match="AMBIGUOUS_HINT"):
        contracts.parse_filename_hint("Filename: Foo.wav\nFilename: Bar.wav")
    with pytest.raises(ValueError, match="UNSAFE_NAME"):
        contracts.parse_filename_hint("Filename: bad/name")


def test_preview_name_paths():
    for variant in (0, "1"):
        with pytest.raises(ValueError, match="BAD_VARIANT"):
            contracts.preview_name("", "Foo", variant)
    with pytest.raises(ValueError, match="BAD_FORMAT"):
        contracts.preview_name("", "Foo", 1, "mp3")
    assert contracts.preview_name("", "Foo", 1) == "foo_v001.wav"
    assert contracts.preview_name("kit", "Foo", 1) == "kit_foo_v001.wav"
    assert contracts.preview_name("kit", "kit_foo", 1) == "kit_foo_v001.wav"
    result = contracts.preview_name("", "a" * 120, 1)
    assert result.endswith("_v001.wav") and len(result) <= 100 + 4


def test_interval_and_time_helpers():
    assert contracts.interval(0, 1, 1) == (0, 1)
    for args in ((-1, 1, 1), (1, 1, 1), (0, 2, 1), (True, 1, 1)):
        with pytest.raises(ValueError, match="INVALID_BOUNDS"):
            contracts.interval(*args)
    assert contracts.proxy_interval(0, 100, 24000, 48000, 1000) == (0, 200)
    for args in ((-1, 1, 10, 10, 10), (1, 1, 10, 10, 10),
                 (0, 1, 0, 10, 10), (0, 1, 10, 0, 10)):
        with pytest.raises(ValueError, match="BAD_MAPPING"):
            contracts.proxy_interval(*args)
    assert contracts.seconds_to_frame("1.5", 48000) == 72000
    for seconds, rate in (("1e3", 48000), ("1", 0), ("1", True)):
        with pytest.raises(ValueError, match="BAD_TIME"):
            contracts.seconds_to_frame(seconds, rate)
    with pytest.raises(ValueError, match="BAD_TIME"):
        contracts.seconds_to_frame("999999999999", 48000)
