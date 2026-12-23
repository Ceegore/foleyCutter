"""Fehler-, Replay- und Randpfadtests fuer foley_engine.cuts."""

from __future__ import annotations

import hashlib
import json
import uuid
from types import SimpleNamespace

import pytest

from foley_engine import cuts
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


class MutateProject:
    def __init__(self, conn):
        self.db = conn

    def mutate(self, method, token, params, fn):
        return fn()


class ReplayProject:
    def __init__(self, conn, response):
        self.db = conn
        self.response = response

    def mutate(self, method, token, params, fn):
        return self.response


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    p = Project.create(root, name="Cuts Edge")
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


def _insert_candidate(p, assignment_id, *, lifecycle="active",
                      state_version=0):
    cid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO candidate(id,assignment_id,name_namespace,variant_no,"
        "current_revision_id,lifecycle,state_version,created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (cid, assignment_id, f"ns-{uuid.uuid4().hex}", 1, None, lifecycle,
         state_version, CLOCK()))
    return cid


def _insert_revision(p, candidate_id, track_id):
    rid = str(uuid.uuid4())
    p.db.execute(
        "INSERT INTO revision(id,candidate_id,revision_no,parent_revision_id,"
        "track_id,start_frame,end_frame_exclusive,recipe_json,recipe_hash,"
        "origin,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (rid, candidate_id, 1, None, track_id, 0, 50, "{}", "0" * 64,
         "editor", CLOCK()))
    return rid


def _insert_reservation(p, candidate_id, stem="test"):
    namespace = p.db.execute(
        "SELECT name_namespace FROM candidate WHERE id=?", (candidate_id,)
    ).fetchone()["name_namespace"]
    variant = p.db.execute(
        "SELECT variant_no FROM candidate WHERE id=?", (candidate_id,)
    ).fetchone()["variant_no"]
    p.db.execute(
        "INSERT INTO name_reservation(id,namespace,variant_no,candidate_id,"
        "canonical_name_key,created_at) VALUES(?,?,?,?,?,?)",
        (str(uuid.uuid4()), namespace, variant, candidate_id,
         f"{stem}_v{int(variant):03d}", CLOCK()))


def _seed_context(p):
    sid = _insert_source(p)
    aid = _insert_assignment(p, sid)
    tid = _insert_track(p, sid)
    return {"source": sid, "assignment": aid, "track": tid}


def _seed_graph(p):
    ctx = _seed_context(p)
    cid = _insert_candidate(p, ctx["assignment"])
    rid = _insert_revision(p, cid, ctx["track"])
    p.db.execute("UPDATE candidate SET current_revision_id=? WHERE id=?",
                 (rid, cid))
    _insert_reservation(p, cid)
    return {**ctx, "candidate": cid, "revision": rid}


_STAGING = {
    "verification": {"recipe_replay": "pass"},
    "format_receipt": {
        "recipe": {"container": "wav"},
        "trace": {"recipe_hash": "0" * 64},
        "output": {},
        "encoding": "pcm_s16le",
        "tools": {},
        "parent": {"source_sha256": "a" * 64, "source_basename": "take.wav"},
    },
}


def _patch_rendering(monkeypatch, *, filename="test_v001.wav", stem="test",
                     container="wav", staging=None, materialize=None):
    staging = _STAGING if staging is None else staging
    monkeypatch.setattr(cuts.rendering, "recipe_from_params",
                        lambda _raw: {"container": container})
    monkeypatch.setattr(cuts.rendering, "_load_track_parent",
                        lambda _p, tid: {"id": tid})
    monkeypatch.setattr(cuts.rendering, "choose_reserved_name",
                        lambda *_a, **_k: (1, filename, stem))
    monkeypatch.setattr(cuts.rendering, "materialize_render",
                        materialize if materialize is not None
                        else (lambda *_a, **_k: staging))
    monkeypatch.setattr(cuts.rendering, "persist_render_artifact",
                        lambda *_a, **kw: {"artifact_id": kw["artifact_id"]})
    monkeypatch.setattr(cuts.rendering, "render_warnings", lambda _trace: [])
    # The artifact row is not really written here (persist is stubbed), so no
    # QC rows that would reference it.
    monkeypatch.setattr(cuts.rendering, "render_qc", lambda _trace: [])


def _cut_q(**overrides):
    q = {"mutation_token": "tok", "assignment_id": UUID1,
         "track_id": UUID2, "start_frame": 0, "end_frame_exclusive": 10}
    q.update(overrides)
    return q


# ---------------------------------------------------------------------------
# Helfer
# ---------------------------------------------------------------------------

def test_dumps_and_loads_errors():
    assert cuts._dumps({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    with pytest.raises(ValueError, match="JSON_INVALID"):
        cuts._dumps({"x": object()})
    assert cuts._loads(None) is None
    assert cuts._loads('{"a":1}') == {"a": 1}
    with pytest.raises(ValueError, match="DB_JSON_INVALID"):
        cuts._loads(123)
    with pytest.raises(ValueError, match="DB_JSON_INVALID"):
        cuts._loads("{")


def test_winner_decision_variants():
    def run(row):
        return cuts._winner_decision(Conn(row) if row else Conn(), UUID1, UUID2)

    assert run(None) == ("unreviewed", None)
    for decision in ("undone", "deferred", "other"):
        assert run({"id": "d1", "decision": decision}) == ("unreviewed", "d1")
    assert run({"id": "d1", "decision": "accepted"}) == ("accepted", "d1")
    assert run({"id": "d1", "decision": "rejected"}) == ("rejected", "d1")


def test_warnings_for_revision_filters_and_deduplicates():
    conn = Conn([{"code": "B"}, {"code": ""}, {"code": None},
                 {"code": "A"}, {"code": "B"}])
    assert cuts._warnings_for_revision(conn, UUID1) == ["B", "A"]


def test_candidate_dto_validation_and_missing_track():
    with pytest.raises(ValueError, match="INVALID_CANDIDATE"):
        cuts._candidate_dto(Conn(), None, {"id": UUID2})
    with pytest.raises(ValueError, match="INVALID_CANDIDATE"):
        cuts._candidate_dto(Conn(), {"id": UUID1}, None)
    with pytest.raises(ValueError, match="TRACK_NOT_FOUND"):
        cuts._candidate_dto(Conn(None, [], None), {"id": UUID1},
                            {"id": UUID2, "track_id": UUID3})


def test_candidate_name_errors_and_artifact_branch():
    with pytest.raises(ValueError, match="CANDIDATE_NOT_FOUND"):
        cuts._candidate_name(Conn(), UUID1)
    with pytest.raises(ValueError, match="NAME_RESERVATION_MISSING"):
        cuts._candidate_name(Conn([{"name_namespace": "ns", "variant_no": 1}]),
                             UUID1)
    cand = {"name_namespace": "ns", "variant_no": 1}
    stem = {"canonical_name_key": "custom_v001"}
    # The name is the reservation plus the format of the current revision, not
    # the file name inside the artifact folder: that is what lets a rename work.
    expected = cuts.preview_name("", "custom", 1, "wav")
    art = {"relative_audio_path": "media/rendered-under-another-name.wav"}
    assert cuts._candidate_name(Conn([cand], [stem], [art]), UUID1) == expected
    flac = {"relative_audio_path": "media/rendered-under-another-name.FLAC"}
    assert cuts._candidate_name(Conn([cand], [stem], [flac]), UUID1) == \
        cuts.preview_name("", "custom", 1, "flac")
    assert cuts._candidate_name(Conn([cand], [stem], [None]), UUID1) == expected


def test_require_helpers():
    assert cuts._require_uuid({"x": UUID1}, "x") == UUID1
    for value in (None, 1, "x"):
        with pytest.raises(ValueError, match="BAD_X"):
            cuts._require_uuid({"x": value}, "x")
    assert cuts._require_int({"x": 0}, "x") == 0
    for value in (True, None, "1", -1):
        with pytest.raises(ValueError, match="BAD_X"):
            cuts._require_int({"x": value}, "x")


def test_load_track_context_errors():
    track = {"id": UUID1, "source_id": "s1", "parent_track_id": None,
             "artifact_id": None, "sample_rate": 48000, "channel_count": 1,
             "channel_layout": None, "frame_count": 100, "stream_index": 0}
    assignment = {"id": UUID2, "project_id": "p", "source_id": "s1",
                  "source_alias_id": None, "request_id": None,
                  "exception_code": None}
    with pytest.raises(ValueError, match="BAD_TRACK_ID"):
        cuts._load_track_context(Conn(), "x", UUID1)
    with pytest.raises(ValueError, match="BAD_ASSIGNMENT_ID"):
        cuts._load_track_context(Conn(), UUID1, "x")
    with pytest.raises(ValueError, match="TRACK_NOT_FOUND"):
        cuts._load_track_context(Conn(), UUID1, UUID2)
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        cuts._load_track_context(Conn(track, None), UUID1, UUID2)
    with pytest.raises(ValueError, match="TRACK_NOT_ASSIGNED"):
        cuts._load_track_context(Conn(track, {**assignment, "source_id": "s2"}),
                                 UUID1, UUID2)
    assert cuts._load_track_context(Conn(track, assignment),
                                    UUID1, UUID2)["track_id"] == UUID1


def test_default_base_name_paths():
    assign_req = {"request_id": "r1", "source_id": "s1",
                  "source_alias_id": None}
    assign_req_alias = {**assign_req, "source_alias_id": "a1"}
    assign_no_req = {"request_id": None, "source_id": "s1",
                     "source_alias_id": None}
    assign_no_req_alias = {**assign_no_req, "source_alias_id": "a1"}
    source = {"original_basename": "source take.wav"}
    alias = {"observed_basename": "Alias.wav"}
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        cuts._default_base_name(Conn(), "p1")
    assert cuts._default_base_name(
        Conn(assign_req, {"base_name": "Req Name.wav"}), "p1"
    ) == cuts.normalize_token("Req Name.wav")
    assert cuts._default_base_name(
        Conn(assign_req, {"base_name": "  "}, source), "p1"
    ) == cuts.normalize_token(source["original_basename"])
    assert cuts._default_base_name(
        Conn(assign_req, None, source), "p1"
    ) == cuts.normalize_token(source["original_basename"])
    assert cuts._default_base_name(
        Conn(assign_req_alias, {"base_name": "  "}, alias), "p1"
    ) == cuts.normalize_token("Alias.wav")
    assert cuts._default_base_name(
        Conn(assign_no_req_alias, alias), "p1"
    ) == cuts.normalize_token("Alias.wav")
    assert cuts._default_base_name(
        Conn(assign_no_req_alias, None, source), "p1"
    ) == cuts.normalize_token(source["original_basename"])
    assert cuts._default_base_name(
        Conn(assign_no_req_alias, {"observed_basename": "  "}, source), "p1"
    ) == cuts.normalize_token(source["original_basename"])
    assert cuts._default_base_name(
        Conn(assign_no_req, source), "p1"
    ) == cuts.normalize_token(source["original_basename"])
    # No usable name anywhere: the clip is named after the source id instead
    # of failing the cut.
    assert cuts._default_base_name(Conn(assign_no_req), "p1") == "clip_s1"
    assert cuts._default_base_name(
        Conn(assign_no_req, {"original_basename": " "}), "p1") == "clip_s1"
    # A source file name that is valid on disk but not as an output token is
    # sanitised, not rejected.
    assert cuts._default_base_name(
        Conn(assign_no_req, {"original_basename": "take..2.wav"}), "p1") == "take_2"
    assert cuts._default_base_name(
        Conn(assign_no_req, {"original_basename": "T\u00fcr: zu?.mov"}), "p1") == "tuer_zu"
    assert cuts._default_base_name(
        Conn(assign_no_req, {"original_basename": "\u30c9\u30a2.wav"}), "p1") == "clip_s1"


def test_namespace_for_assignment_paths():
    with pytest.raises(ValueError, match="ASSIGNMENT_NOT_FOUND"):
        cuts._namespace_for_assignment(Conn(), "a1")
    with pytest.raises(ValueError, match="REQUEST_MISSING"):
        cuts._namespace_for_assignment(
            Conn({"request_id": "r1"}), "a1")
    assert cuts._namespace_for_assignment(
        Conn({"request_id": "r1"}, {"project_id": "p1", "external_key": "K1"}),
        "a1") == "req:p1:K1"
    assert cuts._namespace_for_assignment(
        Conn({"request_id": None}), "a1") == "asg:a1"


def test_fresh_dto_after_replay_errors_and_success(monkeypatch):
    p = SimpleNamespace(db=Conn())
    with pytest.raises(ValueError, match="REVISION_MISSING"):
        cuts._fresh_dto_after_replay(p, {"revision_id": UUID1,
                                         "candidate_id": UUID2})
    revision = {"id": UUID1, "track_id": UUID2}
    candidate = {"id": UUID2}
    monkeypatch.setattr(cuts, "_candidate_dto", lambda *a, **k: {"marker": 1})
    p2 = SimpleNamespace(db=Conn(revision, candidate))
    assert cuts._fresh_dto_after_replay(
        p2, {"revision_id": UUID1, "candidate_id": UUID2}) == {"marker": 1}


# ---------------------------------------------------------------------------
# editor.commit: Validierung, Rendererfehler, Replay
# ---------------------------------------------------------------------------

def test_cut_validation_errors():
    with pytest.raises(ValueError, match="BAD_QUERY"):
        cuts.cut(None, {}, [])
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        cuts.cut(None, {}, _cut_q(mutation_token=""))
    with pytest.raises(ValueError, match="BAD_ASSIGNMENT_ID"):
        cuts.cut(None, {}, _cut_q(assignment_id="x"))
    with pytest.raises(ValueError, match="BAD_TRACK_ID"):
        cuts.cut(None, {}, _cut_q(track_id="x"))
    with pytest.raises(ValueError, match="BAD_START_FRAME"):
        cuts.cut(None, {}, _cut_q(start_frame=-1))
    with pytest.raises(ValueError, match="BAD_END_FRAME_EXCLUSIVE"):
        cuts.cut(None, {}, _cut_q(end_frame_exclusive=True))
    with pytest.raises(ValueError, match="BAD_ORIGIN"):
        cuts.cut(None, {}, _cut_q(origin="x"))
    with pytest.raises(ValueError, match="BAD_MODE"):
        cuts.cut(None, {}, _cut_q(mode="nope"))
    with pytest.raises(ValueError, match="BAD_PREFIX"):
        cuts.cut(None, {}, _cut_q(prefix=3))
    with pytest.raises(ValueError, match="BAD_BASE_NAME"):
        cuts.cut(None, {}, _cut_q(base_name=3))
    with pytest.raises(ValueError, match="BAD_CANDIDATE_ID"):
        cuts.cut(None, {}, _cut_q(candidate_id="x"))
    with pytest.raises(ValueError, match="BAD_BASE_REVISION_ID"):
        cuts.cut(None, {}, _cut_q(base_revision_id="x"))
    for value in (True, -1, "1"):
        with pytest.raises(ValueError, match="BAD_EXPECTED_STATE_VERSION"):
            cuts.cut(None, {}, _cut_q(expected_state_version=value))
    with pytest.raises(ValueError, match="MODE_CONFLICT"):
        cuts.cut(None, {}, _cut_q(candidate_id=UUID3))
    with pytest.raises(ValueError, match="CANDIDATE_REQUIRED"):
        cuts.cut(None, {}, _cut_q(mode="existing"))


def test_cut_invalid_bounds(project):
    g = _seed_context(project)
    with pytest.raises(ValueError, match="INVALID_BOUNDS"):
        cuts.cut(project, {}, _cut_q(assignment_id=g["assignment"],
                                    track_id=g["track"],
                                    end_frame_exclusive=101))


def test_cut_candidate_path_errors(project, monkeypatch):
    g = _seed_graph(project)
    monkeypatch.setattr(cuts.rendering, "_load_track_parent",
                        lambda _p, tid: {"id": tid})
    base = {"mutation_token": "tok-cand", "mode": "existing",
            "assignment_id": g["assignment"], "track_id": g["track"],
            "start_frame": 0, "end_frame_exclusive": 10}
    with pytest.raises(ValueError, match="CANDIDATE_NOT_FOUND"):
        cuts.cut(project, {}, {**base, "candidate_id": str(uuid.uuid4())})
    other_assignment = _insert_assignment(project, g["source"])
    with pytest.raises(ValueError, match="CANDIDATE_ASSIGNMENT_MISMATCH"):
        cuts.cut(project, {}, {**base, "assignment_id": other_assignment,
                               "candidate_id": g["candidate"]})
    project.db.execute("UPDATE candidate SET lifecycle='retired' WHERE id=?",
                       (g["candidate"],))
    with pytest.raises(ValueError, match="CANDIDATE_RETIRED"):
        cuts.cut(project, {}, {**base, "candidate_id": g["candidate"]})
    project.db.execute("UPDATE candidate SET lifecycle='active' WHERE id=?",
                       (g["candidate"],))
    with pytest.raises(ValueError, match="STALE_REVISION"):
        cuts.cut(project, {}, {**base, "candidate_id": g["candidate"],
                               "expected_state_version": 1})
    with pytest.raises(ValueError, match="STALE_REVISION"):
        cuts.cut(project, {}, {**base, "candidate_id": g["candidate"],
                               "base_revision_id": str(uuid.uuid4())})
    cid_no_name = _insert_candidate(project, g["assignment"])
    with pytest.raises(ValueError, match="NAME_RESERVATION_MISSING"):
        cuts.cut(project, {}, {**base, "candidate_id": cid_no_name})


def test_now_sql_and_cut_default_base_name(project, monkeypatch):
    assert cuts._now_sql() == "datetime('now')"
    g = _seed_context(project)
    _patch_rendering(monkeypatch)
    monkeypatch.setattr(cuts, "_default_base_name", lambda *_a: "fallback")
    with pytest.raises(ValueError, match="STOP"):
        monkeypatch.setattr(cuts.rendering, "materialize_render",
                            lambda *_a, **_k: (_ for _ in ()).throw(
                                ValueError("STOP")))
        cuts.cut(project, {}, _cut_q(assignment_id=g["assignment"],
                                    track_id=g["track"]))
    monkeypatch.setattr(cuts, "_default_base_name", lambda *_a: "")
    with pytest.raises(ValueError, match="BAD_BASE_NAME"):
        cuts.cut(project, {}, _cut_q(assignment_id=g["assignment"],
                                    track_id=g["track"]))


def test_cut_render_errors(project, monkeypatch):
    g = _seed_context(project)

    def boom(*_a, **_k):
        raise ValueError("BOOM")

    _patch_rendering(monkeypatch, filename="test.wav", container="flac",
                     materialize=boom)
    with pytest.raises(ValueError, match="BOOM"):
        cuts.cut(project, {}, _cut_q(assignment_id=g["assignment"],
                                    track_id=g["track"], base_name="test"))

    _patch_rendering(monkeypatch, staging={"verification": {}})
    with pytest.raises(ValueError, match="RENDER_VERIFY_FAILED"):
        cuts.cut(project, {}, _cut_q(assignment_id=g["assignment"],
                                    track_id=g["track"], base_name="test"))


def test_cut_replay_returns_fresh_dto(project, monkeypatch):
    g = _seed_context(project)
    _patch_rendering(monkeypatch)
    q = _cut_q(mutation_token="b83-replay",
               assignment_id=g["assignment"], track_id=g["track"],
               base_name="test")
    first = cuts.cut(project, {}, q)
    second = cuts.cut(project, {}, q)
    assert second["revision_id"] == first["revision_id"]
    assert second["candidate_id"] == first["candidate_id"]
    assert second["state_version"] == first["state_version"]


# ---------------------------------------------------------------------------
# proposal.list / dispatch
# ---------------------------------------------------------------------------

def test_list_proposals_errors():
    with pytest.raises(ValueError, match="BAD_QUERY"):
        cuts.list_proposals(None, [])
    p = SimpleNamespace(db=Conn([], []))
    with pytest.raises(ValueError, match="CANDIDATE_NOT_FOUND"):
        cuts.list_proposals(p, {"candidate_id": UUID1})


def test_handle_unknown_method():
    with pytest.raises(ValueError, match="UNKNOWN_METHOD"):
        cuts.handle(None, {}, "nope", {})


# ---------------------------------------------------------------------------
# proposal.adopt / proposal.dismiss
# ---------------------------------------------------------------------------

def _prop(**overrides):
    row = {"id": UUID1, "candidate_id": UUID2, "revision_id": UUID3,
           "base_revision_id": None, "state": "pending", "state_version": 0}
    row.update(overrides)
    return row


def _candrow(**overrides):
    row = {"id": UUID2, "assignment_id": UUID4, "name_namespace": "ns",
           "variant_no": 1, "current_revision_id": UUID3, "lifecycle": "active",
           "state_version": 0}
    row.update(overrides)
    return row


def _revrow():
    return {"id": UUID3, "revision_no": 1, "track_id": UUID4,
            "start_frame": 0, "end_frame_exclusive": 10}


def _adopt_q(**overrides):
    q = {"mutation_token": "tok", "proposal_id": UUID1,
         "expected_state_version": 0}
    q.update(overrides)
    return q


def _dismiss_q(**overrides):
    q = {"mutation_token": "tok", "proposal_id": UUID1,
         "expected_state_version": 0}
    q.update(overrides)
    return q


def test_adopt_validation_and_inner_errors():
    with pytest.raises(ValueError, match="BAD_QUERY"):
        cuts.adopt_proposal(None, [])
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        cuts.adopt_proposal(None, _adopt_q(mutation_token=""))
    with pytest.raises(ValueError, match="BAD_DECISION"):
        cuts.adopt_proposal(None, _adopt_q(decision="maybe"))
    for ack in ("x", [1]):
        with pytest.raises(ValueError, match="BAD_ACK"):
            cuts.adopt_proposal(None, _adopt_q(ack=ack))
    with pytest.raises(ValueError, match="PROPOSAL_NOT_FOUND"):
        cuts.adopt_proposal(MutateProject(Conn()), _adopt_q())
    with pytest.raises(ValueError, match="PROPOSAL_STATE"):
        cuts.adopt_proposal(
            MutateProject(Conn(_prop(state="adopted"))), _adopt_q())
    with pytest.raises(ValueError, match="CANDIDATE_NOT_FOUND"):
        cuts.adopt_proposal(
            MutateProject(Conn(_prop(), None)), _adopt_q())
    with pytest.raises(ValueError, match="CANDIDATE_RETIRED"):
        cuts.adopt_proposal(
            MutateProject(Conn(_prop(), _candrow(lifecycle="retired"))),
            _adopt_q())
    with pytest.raises(ValueError, match="STALE_REVISION"):
        cuts.adopt_proposal(
            MutateProject(Conn(
                _prop(base_revision_id=UUID4),
                _candrow(current_revision_id=UUID3))),
            _adopt_q())
    with pytest.raises(ValueError, match="REVISION_MISSING"):
        cuts.adopt_proposal(
            MutateProject(Conn(_prop(), _candrow(current_revision_id=None), None)),
            _adopt_q())
    with pytest.raises(ValueError, match="RENDER_MISSING"):
        cuts.adopt_proposal(
            MutateProject(Conn(_prop(), _candrow(), _revrow(), None)),
            _adopt_q())
    with pytest.raises(ValueError, match="QC_HARD_BLOCK"):
        cuts.adopt_proposal(
            MutateProject(Conn(_prop(), _candrow(), _revrow(), {"id": UUID4},
                               {"code": "HARD"})),
            _adopt_q())
    with pytest.raises(ValueError, match="ACK_REQUIRED"):
        cuts.adopt_proposal(
            MutateProject(Conn(_prop(), _candrow(), _revrow(), {"id": UUID4},
                               [], {"code": "REVIEW"})),
            _adopt_q(decision="accepted", ack=[]))


def test_dismiss_validation_and_inner_errors(monkeypatch):
    with pytest.raises(ValueError, match="BAD_QUERY"):
        cuts.dismiss_proposal(None, [])
    with pytest.raises(ValueError, match="BAD_MUTATION_TOKEN"):
        cuts.dismiss_proposal(None, _dismiss_q(mutation_token=""))
    with pytest.raises(ValueError, match="BAD_EXPECTED_STATE_VERSION"):
        cuts.dismiss_proposal(None, {"mutation_token": "tok",
                                     "proposal_id": UUID1})
    with pytest.raises(ValueError, match="PROPOSAL_NOT_FOUND"):
        cuts.dismiss_proposal(MutateProject(Conn()), _dismiss_q())
    with pytest.raises(ValueError, match="PROPOSAL_STATE"):
        cuts.dismiss_proposal(
            MutateProject(Conn(_prop(state="adopted"))), _dismiss_q())
    with pytest.raises(ValueError, match="CANDIDATE_NOT_FOUND"):
        cuts.dismiss_proposal(
            MutateProject(Conn(_prop(), None)), _dismiss_q())
    with pytest.raises(ValueError, match="STALE_REVISION"):
        cuts.dismiss_proposal(
            MutateProject(Conn(_prop(), _candrow(state_version=1))),
            _dismiss_q())
    with pytest.raises(ValueError, match="REVISION_MISSING"):
        cuts.dismiss_proposal(
            MutateProject(Conn(_prop(), _candrow(), None)), _dismiss_q())

    monkeypatch.setattr(cuts, "_fresh_dto_after_replay",
                        lambda *_a: {"revision_id": UUID3,
                                     "artifact_id": None})
    p = ReplayProject(Conn({"id": UUID4}), {})
    dto = cuts.dismiss_proposal(p, _dismiss_q())
    assert dto["artifact_id"] == UUID4
    p2 = ReplayProject(Conn(), {})
    dto2 = cuts.dismiss_proposal(p2, _dismiss_q())
    assert dto2["artifact_id"] is None


# ---------------------------------------------------------------------------
# editor.commit: Apply-Races
# ---------------------------------------------------------------------------

class RaceProject:
    def __init__(self, project, race):
        self.db = project.db
        self.race = race

    def mutate(self, method, token, params, fn):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.race(self.db)
            result = fn()
            self.db.execute("COMMIT")
            return result
        except BaseException:
            self.db.execute("ROLLBACK")
            raise


def _race_cut(project, race, q):
    p = RaceProject(project, race)
    return cuts.cut(p, {}, q)


def test_cut_apply_reload_stale_track(project, monkeypatch):
    g = _seed_context(project)
    _patch_rendering(monkeypatch)

    def race(conn):
        conn.execute("UPDATE track SET frame_count=5 WHERE id=?", (g["track"],))

    with pytest.raises(ValueError, match="STALE_REVISION"):
        _race_cut(project, race, _cut_q(
            mutation_token="race-1", assignment_id=g["assignment"],
            track_id=g["track"], base_name="test"))


def test_cut_apply_candidate_state_races(project, monkeypatch):
    g = _seed_graph(project)
    _patch_rendering(monkeypatch)
    base = {"mutation_token": "race-c", "mode": "existing",
            "assignment_id": g["assignment"], "track_id": g["track"],
            "candidate_id": g["candidate"], "base_revision_id": g["revision"]}

    def retire(conn):
        conn.execute("UPDATE candidate SET lifecycle='retired' WHERE id=?",
                     (g["candidate"],))

    with pytest.raises(ValueError, match="STALE_REVISION"):
        _race_cut(project, retire, {**base, "start_frame": 0,
                                    "end_frame_exclusive": 10})

    def state_bump(conn):
        conn.execute("UPDATE candidate SET state_version=1 WHERE id=?",
                     (g["candidate"],))

    with pytest.raises(ValueError, match="STALE_REVISION"):
        _race_cut(project, state_bump, {**base, "start_frame": 0,
                                        "end_frame_exclusive": 10,
                                        "expected_state_version": 0})

    def clear_current(conn):
        conn.execute("UPDATE candidate SET current_revision_id=NULL WHERE id=?",
                     (g["candidate"],))

    with pytest.raises(ValueError, match="STALE_REVISION"):
        _race_cut(project, clear_current, {**base, "start_frame": 0,
                                           "end_frame_exclusive": 10})
