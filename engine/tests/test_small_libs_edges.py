"""Randpfadtests fuer kleine DSP-/Feature-/RPC-/Publication-Module."""

from __future__ import annotations

import io
import os
from types import SimpleNamespace

import numpy as np
import pytest

from foley_engine.lib import dsp, features, features_validate, publication, rpc, waveform


def test_dsp_validation_paths(monkeypatch):
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        dsp.signal(np.ones(3))
    with pytest.raises(ValueError, match="BAD_RATE"):
        dsp.resample(np.ones((10, 1)), 0, 24000)
    with pytest.raises(ValueError, match="BAD_RATE"):
        dsp.resample(np.ones((10, 1)), True, 24000)

    import scipy.signal
    monkeypatch.setattr(scipy.signal, "resample_poly",
                        lambda *a, **k: np.ones((1, 1)))
    with pytest.raises(ValueError, match="RESAMPLE_LENGTH"):
        dsp.resample(np.ones((10, 1)), 2, 3)
    same = dsp.resample(np.ones((3, 1)), 24000, 24000)
    assert same.shape == (3, 1)
    looped = dsp.loop(np.ones((10, 1)), 0)
    assert looped.shape == (10, 1)

    with pytest.raises(ValueError, match="FADE_BOUNDS"):
        dsp.fades(np.ones((10, 1)), -1, 2)
    with pytest.raises(ValueError, match="FADE_BOUNDS"):
        dsp.fades(np.ones((10, 1)), 6, 4)
    one = dsp.fades(np.ones((10, 1)), 0, 1)
    assert one[-1, 0] == 0.0
    partial = dsp.fades(np.ones((10, 1)), 2, 0)
    assert partial[0, 0] == 0.0

    with pytest.raises(ValueError, match="BIT_DEPTH"):
        dsp.quantize(np.ones((10, 1)) * 0.1, 8)
    with pytest.raises(ValueError, match="INVALID_PCM"):
        dsp.pcm_bytes(np.ones((10, 1)), 8)
    with pytest.raises(ValueError, match="INVALID_PCM"):
        dsp.pcm_bytes(np.ones((0, 1)), 16)
    with pytest.raises(ValueError, match="INVALID_PCM"):
        dsp.pcm_bytes(np.ones((10, 1)), 16)


def test_dsp_quantize_and_pcm_paths():
    q = dsp.quantize(np.array([[0.1], [-0.1]]), 16)
    assert dsp.pcm_bytes(q, 16)
    q24 = dsp.quantize(np.array([[0.1], [-0.1]]), 24)
    assert len(dsp.pcm_bytes(q24, 24)) == 6
    with pytest.raises(ValueError, match="STEREO_REQUIRED"):
        dsp.mono_energy_loss_db(np.ones((10, 1)))
    stereo = dsp.mono_energy_loss_db(np.ones((10, 2)))
    assert stereo <= 0.0


def test_features_validation_and_paths(monkeypatch):
    with pytest.raises(ValueError, match="INVALID_SIGNAL"):
        features._signal(np.ones(3))
    with pytest.raises(ValueError, match="BAD_FEATURE_CONFIG"):
        features._validate(3, 1)
    with pytest.raises(ValueError, match="BAD_FEATURE_CONFIG"):
        features.features(np.ones((4, 1)), window=3)
    with pytest.raises(ValueError, match="BAD_FEATURE_CONFIG"):
        features.features(np.ones((4, 1)), max_memory_bytes=1)
    assert features._frame_starts(0, 4, 1, 1024 * 1024) == 0

    monkeypatch.setattr(features, "_signal",
                        lambda _x: np.zeros((0, 1)))
    centers, rms, flux, rise = features.features(np.ones((1, 1)))
    assert len(centers) == 0 and len(rise) == 0

    monkeypatch.setattr(features, "_signal",
                        lambda _x: np.ones((2, 1)))
    monkeypatch.setattr(features, "_frame_starts",
                        lambda *a, **k: 1)
    centers, rms, flux, rise = features.features(np.ones((2, 1)),
                                                 window=4, hop=1)
    assert len(centers) == 2 and len(rms) == 2

    with pytest.raises(ValueError, match="NONFINITE_FEATURE"):
        monkeypatch.setattr(features, "_signal",
                            lambda _x: np.full((2, 1), np.inf))
        features.features(np.ones((2, 1)), window=4, hop=1)


def test_features_validate_all_errors():
    centers = np.array([0, 1])
    rms = np.array([1.0, 2.0])
    flux = np.array([0.1, 0.2])
    rise = np.array([0.0, 0.1])
    assert features_validate.validate_features(centers, rms, flux, rise,
                                               1, 4, 10) is True
    empty = np.zeros(0)
    assert features_validate.validate_features(empty, empty, empty, empty,
                                               1, 4, 0) is True
    with pytest.raises(ValueError, match="BAD_FEATURE_CONFIG"):
        features_validate.validate_features(centers, rms, flux, rise, 0, 4, 10)
    with pytest.raises(ValueError, match="FEATURE_SHAPE"):
        features_validate.validate_features(np.ones((2, 1)), rms, flux, rise,
                                            1, 4, 10)
    with pytest.raises(ValueError, match="FEATURE_SHAPE"):
        features_validate.validate_features(centers, rms, flux, np.ones(3),
                                            1, 4, 10)
    with pytest.raises(ValueError, match="FEATURE_ANCHOR"):
        features_validate.validate_features(np.array([1, 2]), rms, flux, rise,
                                            1, 4, 10)
    with pytest.raises(ValueError, match="FEATURE_STEP"):
        features_validate.validate_features(np.array([0, 2]), rms, flux, rise,
                                            1, 4, 10)
    with pytest.raises(ValueError, match="FEATURE_BEYOND_TRACK"):
        features_validate.validate_features(np.array([0, 1]), rms, flux, rise,
                                            1, 4, -1)
    bad = np.array([np.inf, 1.0])
    with pytest.raises(ValueError, match="NONFINITE_FEATURE"):
        features_validate.validate_features(centers, bad, flux, rise,
                                            1, 4, 10)


def test_waveform_viewport_errors():
    with pytest.raises(ValueError, match="BAD_CHANNELS"):
        waveform.peaks(np.ones((10, 3)), 0, 1, 1)
    with pytest.raises(ValueError, match="BAD_CHANNELS"):
        waveform.peaks(np.ones(10), 0, 1, 1)
    for args in ([True, 1, 1], [0, 11, 1], [0, 1, 0], [0, 1, 4097]):
        with pytest.raises(ValueError, match="BAD_VIEWPORT"):
            waveform.peaks(np.ones((10, 1)), *args)


def test_rpc_reading_and_dispatch_errors(monkeypatch):
    assert rpc.read_message(io.BytesIO(b"")) is None
    with pytest.raises(rpc.TransportError, match="FRAME_LIMIT_OR_TRUNCATED"):
        rpc.read_message(io.BytesIO(b"123456"), limit=5)
    with pytest.raises(rpc.TransportError, match="FRAME_LIMIT_OR_TRUNCATED"):
        rpc.read_message(io.BytesIO(b"1234567890"))
    with pytest.raises(rpc.TransportError, match="INVALID_JSON_FRAME"):
        rpc.read_message(io.BytesIO(b"{\n"))
    with pytest.raises(rpc.TransportError, match="INVALID_ENVELOPE"):
        rpc.read_message(io.BytesIO(b"null\n"))
    assert rpc.read_message(io.BytesIO(b'{"a":1}\n')) == {"a": 1}

    for obj in (None, [], {"id": ""}, {"id": 4}, {"id": "x" * 129}):
        with pytest.raises(rpc.TransportError, match="UNBOUND_REQUEST_ID"):
            rpc.dispatch_request(obj, {})

    def ok(_params):
        return {"ok": True}

    def service_error(_params):
        raise rpc.ServiceError("E", "message", True, {"d": 1})

    def broken(_params):
        raise RuntimeError("boom")

    base = {"v": 1, "type": "request", "id": "1", "method": "ok", "params": {}}
    assert rpc.dispatch_request(base, {"ok": ok})["result"] == {"ok": True}
    assert rpc.dispatch_request(base, {"ok": service_error})["error"][
        "retryable"] is True
    assert rpc.dispatch_request(base, {"ok": broken})["error"][
        "code"] == "INTERNAL"
    for bad in ({"v": 2, "type": "request", "id": "1", "method": "ok",
                 "params": {}},
                {**base, "method": "nope"},
                {**base, "params": []},
                {**base, "extra": 1}):
        assert rpc.dispatch_request(bad, {"ok": ok})["error"]["code"] in (
            "BAD_ENVELOPE", "UNKNOWN_METHOD", "BAD_PARAMS")


def test_publication_publish_posix_paths(tmp_path, monkeypatch):
    staged = tmp_path / "staged"
    final = tmp_path / "final"
    staged.write_bytes(b"data")
    real_os = publication.os
    fake_os = SimpleNamespace(
        name="posix",
        fsync=os.fsync,
        link=lambda src, dst, follow_symlinks=False: dst.write_bytes(
            src.read_bytes()),
    )
    monkeypatch.setattr(publication, "os", fake_os)
    publication.publish_new(staged, final)
    assert final.read_bytes() == b"data" and not staged.exists()

    staged_dir = tmp_path / "staged-dir"
    final_dir = tmp_path / "final-dir"
    staged_dir.mkdir()
    final_dir.mkdir()
    with pytest.raises(NotImplementedError):
        publication.publish_new(staged_dir, final_dir, directory=True)
    monkeypatch.setattr(publication, "os", real_os)
