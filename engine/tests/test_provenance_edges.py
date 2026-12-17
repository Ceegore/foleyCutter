"""Provenance-P1: Validator-/Decode-/Contract-/Trim-/Audio-/Parent-Fehler."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from foley_engine.lib import provenance_p1
from foley_engine.lib.contracts import canonical_hash

UUID1 = "00000000-0000-4000-8000-000000000001"
UUID2 = "00000000-0000-4000-8000-000000000002"


def hash_of_x():
    return hashlib.sha256(b"x").hexdigest()


class _Validator:
    def validate(self, meta):
        return None


def _decoded(tmp_path):
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"x")
    digest = hashlib.sha256(b"x").hexdigest()
    meta = {
        "schema_version": 1,
        "artifact_id": "A1",
        "artifact_type": "decoded_track",
        "project_id": "P1",
        "assignment_id": None,
        "candidate_id": None,
        "revision_id": None,
        "source": {"original_basename": "a.wav", "sha256": "s" * 64,
                   "size_bytes": 1, "stream_index": 0},
        "prompt": None,
        "track": {"artifact_id": "A1", "sample_rate": 48000,
                  "channels": 1, "frames": 1},
        "interval": {"start_frame": 0, "end_frame_exclusive": 1},
        "parents": [],
        "operations": [{
            "operation_id": "op1", "type": "decode",
            "software": "ffmpeg", "version": "1", "status": "applied",
            "params": {"stream_index": 0, "codec": "pcm_f32le",
                       "native_rate": 48000, "channels": 1},
        }],
        "qc": {"tests": [{"code": "x", "status": "pass"}]},
        "decision_at_creation": "unreviewed",
        "engine_build": "e",
        "render_recipe_hash": None,
        "profile_hash": None,
        "output": {"filename": "audio.wav", "sha256": digest,
                   "size_bytes": 1, "container": "wav",
                   "codec": "pcm_f32le", "sample_rate": 48000,
                   "channels": 1, "channel_layout": "mono", "frames": 1,
                   "duration_seconds": 1 / 48000},
        "created_at": "2026-01-01T00:00:00Z",
        "technical_fingerprint": "",
    }
    meta["technical_fingerprint"] = provenance_p1.fingerprint(meta)
    observed = {"container": "wav", "codec": "pcm_f32le",
                "sample_rate": 48000, "channels": 1, "frames": 1}
    return meta, audio, observed


def _candidate(tmp_path, *, auto=False, trim=None):
    meta, audio, observed = _decoded(tmp_path)
    meta["artifact_type"] = "candidate"
    meta["artifact_id"] = "C1"
    meta["candidate_id"] = "C1"
    meta["parents"] = [{"artifact_id": "A1", "sha256": hash_of_x()}]
    meta["output"].update({
        "codec": "pcm_s16le", "channel_layout": "mono"})
    observed["codec"] = "pcm_s16le"
    trim = trim or (
        {"start_frame": 0, "end_frame_exclusive": 1, "profile": "general",
         "review_codes": ["x"], "anchor_proxy_frame": 0,
         "profile_parameters": [1, 1, 1, 1, 1, 1],
         "segment_sha256": "a" * 64, "proxy_rate": 24000,
         "z_threshold_milli": 4000}
        if auto else {"start_frame": 0, "end_frame_exclusive": 1})
    meta["operations"] = [
        meta["operations"][0],
        {"operation_id": "op2",
         "type": "automatic_trim" if auto else "manual_trim",
         "params": trim},
        {"operation_id": "op3", "type": "encode",
         "params": {"codec": "pcm_s16le"}},
    ]
    if auto:
        ph = canonical_hash({
            k: trim[k] for k in ("profile", "profile_parameters",
                                 "segment_sha256", "proxy_rate",
                                 "z_threshold_milli")})
        meta["profile_hash"] = ph
        meta["render_recipe_hash"] = canonical_hash({
            "bounds": meta["interval"], "codec": "pcm_s16le",
            "profile_hash": ph})
    meta["technical_fingerprint"] = provenance_p1.fingerprint(meta)
    return meta, audio, observed


def test_valid_decoded_and_reuse_errors(tmp_path):
    meta, audio, observed = _decoded(tmp_path)
    assert provenance_p1.verify(meta, _Validator(), audio, observed)[
        "audio"] == "pass"
    bad = {**meta, "source": {**meta["source"], "original_basename": "."}}
    with pytest.raises(ValueError, match="BAD_BASENAME"):
        provenance_p1.verify(bad, _Validator(), audio, observed)
    bad = {**meta, "output": {**meta["output"], "filename": ".."}}
    with pytest.raises(ValueError, match="BAD_BASENAME"):
        provenance_p1.verify(bad, _Validator(), audio, observed)
    bad = {**meta, "operations": [{**meta["operations"][0], "params": {
        **meta["operations"][0]["params"], "stream_index": 1}}]}
    with pytest.raises(ValueError, match="DECODE_PARAMS_MISMATCH"):
        provenance_p1.verify(bad, _Validator(), audio, observed)
    with pytest.raises(ValueError, match="FAILED_REFERENCE_QC"):
        provenance_p1.verify(
            {**meta, "qc": {"tests": [{"status": "fail"}]}},
            _Validator(), audio, observed)

    params = meta["operations"][0]["params"]
    for reuse, code in (
        ({"artifact_id": "a"}, "DECODE_REUSE_PARAMS"),
        ({"artifact_id": UUID1, "operation_id": "op1",
          "native_sha256": "a" * 64}, "DECODE_REUSE_ID"),
        ({"artifact_id": "not-a-uuid", "operation_id": "op2",
          "native_sha256": "a" * 64}, "DECODE_REUSE_ID"),
        ({"artifact_id": UUID1, "operation_id": UUID2,
          "native_sha256": "x"}, "DECODE_REUSE_HASH"),
        ({"artifact_id": UUID1, "operation_id": UUID2,
          "native_sha256": "a" * 64}, "DECODE_REUSE_HASH"),
    ):
        bad = {**meta, "operations": [{**meta["operations"][0], "params": {
            **params, "reference_reuse": reuse}}]}
        with pytest.raises(ValueError, match=code):
            provenance_p1.verify(bad, _Validator(), audio, observed)


def test_contracts_and_trim_errors(tmp_path):
    meta, audio, observed = _candidate(tmp_path)
    assert provenance_p1.verify(meta, _Validator(), audio, observed)[
        "parents"] == "not_available"
    bad = {**meta, "parents": []}
    with pytest.raises(ValueError, match="CANDIDATE_CONTRACT"):
        provenance_p1.verify(bad, _Validator(), audio, observed)
    bad = {**meta, "artifact_type": "decoded_track", "track": {
        **meta["track"], "artifact_id": "other"}}
    with pytest.raises(ValueError, match="DECODE_CONTRACT"):
        provenance_p1.verify(bad, _Validator(), audio, observed)
    bad = {**meta, "artifact_type": "export"}
    with pytest.raises(ValueError, match="EXPORT_COPY_CONTRACT"):
        provenance_p1.verify(bad, _Validator(), audio, observed)

    auto, audio, observed = _candidate(tmp_path, auto=True)
    report = provenance_p1.verify(auto, _Validator(), audio, observed)
    assert report["parents"] == "not_available"
    bad_trim = {**auto["operations"][1]["params"], "profile": "bad"}
    bad_ops = [auto["operations"][0],
               {**auto["operations"][1], "params": bad_trim},
               auto["operations"][2]]
    with pytest.raises(ValueError, match="AUTOMATIC_TRIM_PARAMS"):
        provenance_p1.verify(
            {**auto, "operations": bad_ops}, _Validator(), audio, observed)
    bad_ops = [auto["operations"][0], auto["operations"][1],
               {**auto["operations"][2], "params": {"codec": "pcm_s24le"}}]
    with pytest.raises(ValueError, match="RENDER_PARAMS_MISMATCH"):
        provenance_p1.verify(
            {**auto, "operations": bad_ops}, _Validator(), audio, observed)
    wrong_hash = {**auto, "profile_hash": "bad"}
    with pytest.raises(ValueError, match="AUTOMATIC_RECIPE_MISMATCH"):
        provenance_p1.verify(
            {**wrong_hash, "operations": auto["operations"]},
            _Validator(), audio, observed)


def test_pcm_duration_audio_and_parent_errors(tmp_path):
    meta, audio, observed = _decoded(tmp_path)
    with pytest.raises(ValueError, match="P1_FRAME_CONTRACT"):
        provenance_p1.verify(
            {**meta, "output": {**meta["output"], "frames": 2}},
            _Validator(), audio, observed)
    with pytest.raises(ValueError, match="DURATION_OR_LAYOUT"):
        provenance_p1.verify(
            {**meta, "output": {**meta["output"],
                                "channel_layout": "stereo"}},
            _Validator(), audio, observed)
    audio.write_bytes(b"y")
    with pytest.raises(ValueError, match="AUDIO_BYTES_MISMATCH"):
        provenance_p1.verify(meta, _Validator(), audio, observed)
    audio.write_bytes(b"x")
    with pytest.raises(ValueError, match="ACTUAL_AUDIO_MISMATCH"):
        provenance_p1.verify(meta, _Validator(), audio,
                             {**observed, "frames": 2})

    meta2 = {**meta, "parents": [{"artifact_id": "P1", "sha256": "p" * 64}]}
    meta2["technical_fingerprint"] = provenance_p1.fingerprint(meta2)
    report = provenance_p1.verify(meta2, _Validator(), audio, observed)
    assert report["missing_parent_ids"] == ["P1"]


def test_provenance_reuse_chain_and_fingerprint(tmp_path):
    meta, audio, observed = _decoded(tmp_path)
    dup = {**meta, "operations": [meta["operations"][0],
                                  meta["operations"][0]]}
    with pytest.raises(ValueError, match="OPERATION_CHAIN"):
        provenance_p1.verify(dup, _Validator(), audio, observed)
    self_parent = {**meta, "parents": [{"artifact_id": "A1",
                                        "sha256": hash_of_x()}]}
    with pytest.raises(ValueError, match="PARENT_CHAIN"):
        provenance_p1.verify(self_parent, _Validator(), audio, observed)

    eq = {**meta, "artifact_id": UUID1}
    reuse = {"artifact_id": UUID1, "operation_id": UUID2,
             "native_sha256": hash_of_x()}
    ops = [{**meta["operations"][0], "params": {
        **meta["operations"][0]["params"], "reference_reuse": reuse}}]
    with pytest.raises(ValueError, match="DECODE_REUSE_ID"):
        provenance_p1.verify({**eq, "operations": ops}, _Validator(), audio,
                             observed)

    good_ops = [{**meta["operations"][0], "params": {
        **meta["operations"][0]["params"], "reference_reuse": reuse}}]
    good = {**meta, "operations": good_ops}
    good["technical_fingerprint"] = provenance_p1.fingerprint(good)
    assert provenance_p1.verify(good, _Validator(), audio, observed)[
        "audio"] == "pass"
    bad = {**meta, "technical_fingerprint": "bad"}
    with pytest.raises(ValueError, match="FINGERPRINT_MISMATCH"):
        provenance_p1.verify(bad, _Validator(), audio, observed)


def test_provenance_parent_checks_and_export_copy(tmp_path):
    import copy

    decoded, audio, observed = _decoded(tmp_path)
    candidate, audio, observed = _candidate(tmp_path)
    assert provenance_p1.verify(candidate, _Validator(), audio, observed,
                                parents={"A1": decoded})["parents"] == "pass"

    prev = copy.deepcopy(decoded)
    prev["project_id"] = "other"
    with pytest.raises(ValueError, match="PARENT_MISMATCH"):
        provenance_p1.verify(candidate, _Validator(), audio, observed,
                             parents={"A1": prev})
    prev = copy.deepcopy(decoded)
    prev["parents"] = [{"artifact_id": "C1"}]
    with pytest.raises(ValueError, match="PARENT_CYCLE"):
        provenance_p1.verify(candidate, _Validator(), audio, observed,
                             parents={"A1": prev})
    prev = copy.deepcopy(decoded)
    prev["operations"] = [{"operation_id": "x", "type": "other"}]
    with pytest.raises(ValueError, match="PARENT_OPERATIONS_MISMATCH"):
        provenance_p1.verify(candidate, _Validator(), audio, observed,
                             parents={"A1": prev})
    prev = copy.deepcopy(decoded)
    prev["artifact_type"] = "candidate"
    with pytest.raises(ValueError, match="CANDIDATE_PARENT_TYPE"):
        provenance_p1.verify(candidate, _Validator(), audio, observed,
                             parents={"A1": prev})

    export = copy.deepcopy(candidate)
    export["artifact_type"] = "export"
    export["artifact_id"] = "E1"
    export["decision_at_creation"] = "accepted"
    export["operations"] = export["operations"] + [{
        "operation_id": "op4", "type": "export_copy", "params": {}}]
    export["parents"] = [{"artifact_id": "C1", "sha256": hash_of_x()}]
    export["technical_fingerprint"] = provenance_p1.fingerprint(export)
    assert provenance_p1.verify(export, _Validator(), audio, observed,
                                parents={"C1": candidate})["parents"] == "pass"

    bad_export = copy.deepcopy(export)
    bad_export["parents"] = [{"artifact_id": "A1", "sha256": hash_of_x()}]
    bad_export["technical_fingerprint"] = provenance_p1.fingerprint(bad_export)
    with pytest.raises(ValueError, match="COPY_PARENT_MISMATCH"):
        provenance_p1.verify(bad_export, _Validator(), audio, observed,
                             parents={"A1": decoded})
