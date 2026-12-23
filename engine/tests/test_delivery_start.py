"""Start-Fehlerpfade der Delivery (Token, Preview, Ledger, Staging, Publish)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from foley_engine import delivery

UUID = "00000000-0000-4000-8000-000000000001"


class _DBError:
    def execute(self, *a, **k):
        raise delivery.ledger.LedgerError("corrupt")


class _P:
    id = UUID
    root = None

    def __init__(self, db=None):
        self.db = db

    def mutate(self, method, token, params, fn):
        return fn()


def _expected(hash_value="a" * 64, count=1):
    return {"preview_hash": hash_value, "count": count, "blocked": [],
            "unchanged_count": 0, "logical_target_id": "lid",
            "selected_count": 1}


def _start_env(monkeypatch, tmp_path, *, expected=None, kind="folder",
               schema_ready=False, p_db=None, pending_mut=None,
               stage_report=None, zip_report=None, final_report=None,
               publish_exc=None, load_state="prepared",
               create_target_name=False):
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    expected = expected or _expected()
    if create_target_name:
        (target / ("out.zip" if kind == "zip" else "out")).write_bytes(b"taken")
    args = {"candidate_ids": [], "target": target, "kind": kind,
            "mode": "full", "zip_name": None}
    final_name = "out.zip" if kind == "zip" else "out"
    stage_root = tmp_path / ("staging-" + uuid.uuid4().hex)
    stage_root.mkdir()
    monkeypatch.setattr(delivery, "_validate_preview_args",
                        lambda *a, **k: args)
    monkeypatch.setattr(delivery, "_lookup_receipt", lambda *a, **k: None)
    monkeypatch.setattr(delivery, "preview", lambda *a, **k: expected)
    monkeypatch.setattr(delivery.ledger, "schema_ready",
                        lambda *a, **k: schema_ready)
    monkeypatch.setattr(delivery, "_build_plan", lambda *a, **k: [])
    monkeypatch.setattr(delivery, "_would_create_name",
                        lambda *a, **k: final_name)
    monkeypatch.setattr(delivery, "_make_staging_root",
                        lambda *a, **k: stage_root)
    monkeypatch.setattr(delivery, "_materialize_plan", lambda *a, **k: [])
    monkeypatch.setattr(delivery, "_build_zip_from_stage", lambda *a, **k: None)
    monkeypatch.setattr(delivery, "_cleanup_staging", lambda *a, **k: None)

    def fake_verify(path):
        if path == target / final_name:
            return final_report or {"status": "ok"}
        if str(path).endswith(".staged.zip"):
            return zip_report or {"status": "ok"}
        return stage_report or {"status": "ok"}

    monkeypatch.setattr(delivery, "verify_export", fake_verify)
    if publish_exc is not None:
        monkeypatch.setattr(delivery, "_publish_no_replace",
                            lambda *a, **k: (_ for _ in ()).throw(publish_exc))
    else:
        monkeypatch.setattr(delivery, "_publish_no_replace", lambda *a, **k: None)
    monkeypatch.setattr(delivery.ledger, "ensure_schema", lambda *a, **k: None)
    monkeypatch.setattr(delivery.ledger, "register_target", lambda *a, **k: "tid")
    monkeypatch.setattr(delivery.ledger, "append_intent", lambda *a, **k: None)
    monkeypatch.setattr(delivery.ledger, "pending_intent",
                        lambda *a, **k: pending_mut)
    monkeypatch.setattr(delivery.ledger, "transition", lambda *a, **k: {})
    monkeypatch.setattr(delivery.ledger, "load_intent",
                        lambda *a, **k: {"state": load_state})
    monkeypatch.setattr(delivery.ledger, "commit_delivery", lambda *a, **k: None)
    return _P(p_db), target


def test_start_token_preview_and_count_paths(monkeypatch, tmp_path):
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(None, {}, {})
    assert caught.value.code == "BAD_TOKEN"

    target = tmp_path / "target"
    target.mkdir()
    monkeypatch.setattr(delivery, "_validate_preview_args", lambda *a, **k: {
        "candidate_ids": [], "target": target, "kind": "folder",
        "mode": "full", "zip_name": None})
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(None, {}, {"mutation_token": "t", "preview_hash": "bad"})
    assert caught.value.code == "BAD_PREVIEW_HASH"

    _start_env(monkeypatch, tmp_path, expected=_expected(count=0))
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(None, {}, {"mutation_token": "t",
                                  "preview_hash": "a" * 64})
    assert caught.value.code == "NOTHING_TO_EXPORT"

    p, target = _start_env(monkeypatch, tmp_path, create_target_name=True)
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "TARGET_NAME_TAKEN"


def test_start_ledger_and_stage_paths(monkeypatch, tmp_path):
    p, target = _start_env(monkeypatch, tmp_path, schema_ready=True,
                           p_db=_DBError())
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "LEDGER_CORRUPT"

    p, target = _start_env(monkeypatch, tmp_path,
                           stage_report={"status": "invalid"})
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "STAGE_VERIFY_FAILED"

    p, target = _start_env(monkeypatch, tmp_path, kind="zip",
                           zip_report={"status": "invalid"})
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "STAGE_VERIFY_FAILED"


def test_start_pending_publish_and_conflict_paths(monkeypatch, tmp_path):
    p, target = _start_env(monkeypatch, tmp_path,
                           pending_mut={"run_id": "old"})
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "DELIVERY_PENDING"
    assert caught.value.details == {"run_id": "old"}

    p, target = _start_env(monkeypatch, tmp_path,
                           publish_exc=OSError("publish"))
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "PUBLISH_FAILED"

    p, target = _start_env(monkeypatch, tmp_path,
                           final_report={"status": "invalid"})
    with pytest.raises(delivery.ExportError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "POST_PUBLISH_CONFLICT"

    p, target = _start_env(monkeypatch, tmp_path, load_state="committed")
    with pytest.raises(delivery.ledger.LedgerError) as caught:
        delivery.start(p, {}, {"mutation_token": "t",
                               "preview_hash": "a" * 64})
    assert caught.value.code == "STALE_RUN"
