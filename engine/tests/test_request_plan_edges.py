"""Rand- und Fehlerpfadtests fuer foley_engine.lib.request_plan."""

from __future__ import annotations

import json

import pytest

from foley_engine.lib import request_plan


def _source(**overrides):
    row = {"alias_id": "a1", "sha256": "a" * 64, "basename": "Foo.wav"}
    row.update(overrides)
    return row


def test_name_helpers():
    assert request_plan._strip_media_ext(None) is None
    assert request_plan._strip_media_ext("A.WAV") == "A"
    assert request_plan._strip_media_ext(".wav") == ".wav"
    assert request_plan.ident("r_1") == "r_1"
    with pytest.raises(ValueError, match="BAD_ID"):
        request_plan.ident("bad id")
    assert request_plan.text(None, 10) is None
    with pytest.raises(ValueError, match="BAD_TEXT"):
        request_plan.text(None, 10, optional=False)
    with pytest.raises(ValueError, match="BAD_TEXT"):
        request_plan.text("", 10)
    with pytest.raises(ValueError, match="BAD_TEXT"):
        request_plan.text("x" * 11, 10)
    with pytest.raises(ValueError, match="BAD_TEXT"):
        request_plan.text("a\x00b", 10)
    assert request_plan.text("a\nb", 10) == "a\nb"
    with pytest.raises(ValueError, match="UNSAFE_NAME"):
        request_plan.basename("bad/name")
    with pytest.raises(ValueError, match="UNSAFE_NAME"):
        request_plan.basename("bad.")
    with pytest.raises(ValueError, match="UNSAFE_NAME"):
        request_plan.basename("a\nb")
    assert request_plan.basename("Safe.wav") == "Safe.wav"


def test_normalize_errors_and_warnings():
    with pytest.raises(ValueError, match="BAD_REQUEST"):
        request_plan.normalize([])
    with pytest.raises(ValueError, match="BAD_REQUEST"):
        request_plan.normalize({})
    with pytest.raises(ValueError, match="NAME_REQUIRED"):
        request_plan.normalize({"id": "r1"})
    with pytest.raises(ValueError, match="BAD_EXPECTED_COUNT"):
        request_plan.normalize({"id": "r1", "label": "X", "expected_count": 0})
    with pytest.raises(ValueError, match="BAD_SCOPE_OR_LOOP"):
        request_plan.normalize({"id": "r1", "label": "X", "scope": "bad"})
    with pytest.raises(ValueError, match="BAD_SCOPE_OR_LOOP"):
        request_plan.normalize({"id": "r1", "label": "X", "loop": 1})
    with pytest.raises(ValueError, match="BAD_SOURCE_NAMES"):
        request_plan.normalize({"id": "r1", "label": "X", "source_names": "x"})
    with pytest.raises(ValueError, match="AMBIGUOUS_SOURCE_NAMES"):
        request_plan.normalize({"id": "r1", "label": "X",
                                "source_names": ["Foo.wav", "foo.wav"]})
    with pytest.raises(ValueError, match="UNSAFE_NAME"):
        request_plan.normalize({"id": "r1", "label": "X",
                                "prompt": "Filename: ../bad"})

    item, warnings = request_plan.normalize({
        "id": "r1", "filename": "Foo.wav", "extra": 1,
        "source_names": ["b.wav", "A.wav"]})
    assert item["base"] == "foo"
    assert warnings == ["UNKNOWN_FIELD:extra"]
    assert item["source_names"] == ["A.wav", "b.wav"]

    item2, warnings2 = request_plan.normalize({
        "id": "r2", "filename": "Foo.wav", "prompt": "Filename: Bar.wav"})
    assert "STRUCTURED_NAME_OVERRIDES_HINT" in warnings2
    item3, warnings3 = request_plan.normalize({
        "id": "r3", "filename": "Foo.wav", "prompt": "Filename: ../bad"})
    assert item3["base"] == "foo"
    assert "PROMPT_HINT_CONFLICT_OR_UNSAFE" in warnings3
    item4, _ = request_plan.normalize({
        "id": "r4", "label": "Label", "prompt": "Filename: Bar.wav"})
    assert item4["base"] == "bar"


def test_parse_errors_and_warnings():
    valid = {"schema_version": 1, "requests": [{"id": "r1", "label": "X"}]}
    with pytest.raises(ValueError, match="BAD_REQUEST_DOCUMENT"):
        request_plan.parse(b"[]")
    with pytest.raises(ValueError, match="BAD_REQUEST_DOCUMENT"):
        request_plan.parse(json.dumps({"schema_version": 2, "requests": []}).encode())
    with pytest.raises(ValueError, match="REQUEST_LIMIT"):
        request_plan.parse(json.dumps({"schema_version": 1, "requests": []}).encode())
    with pytest.raises(ValueError, match="REQUEST_LIMIT"):
        request_plan.parse(json.dumps({"schema_version": 1, "requests": "x"}).encode())
    dup = {"schema_version": 1, "requests": [{"id": "r1", "label": "X"},
                                             {"id": "r1", "label": "Y"}]}
    # Der erste Eintrag gilt, der zweite wird mit Zeile und Kennung gemeldet.
    parsed = request_plan.parse(json.dumps(dup).encode())
    assert [r["label"] for r in parsed["requests"]] == ["X"]
    assert parsed["issues"] == [{"row": 2, "id": "r1", "line": None,
                                 "severity": "error", "code": "DUPLICATE_REQUEST_ID"}]
    with pytest.raises(ValueError, match="BAD_ID"):
        request_plan.parse(json.dumps({
            "schema_version": 1, "requests": [{"id": "ü", "label": "X"}]}).encode())
    result = request_plan.parse(json.dumps(valid).encode())
    assert result["requests"][0]["id"] == "r1"
    warnings = request_plan.parse(json.dumps({
        "schema_version": 1,
        "requests": [{"id": "r1", "label": "X", "extra": 1}]}).encode())
    assert warnings["warnings"][0]["code"] == "UNKNOWN_FIELD:extra"


def test_source_validation():
    with pytest.raises(ValueError, match="BAD_SOURCE"):
        request_plan.source([])
    with pytest.raises(ValueError, match="BAD_SOURCE"):
        request_plan.source({"alias_id": "a1"})
    with pytest.raises(ValueError, match="BAD_ID"):
        request_plan.source(_source(alias_id="bad id"))
    # Beobachtete Namen werden nie wie neu anzulegende geprueft.
    for name in ("take..2.wav", "ドア.wav", "Tür: zu?.wav", "CON"):
        assert request_plan.source(_source(basename=name))["basename"] == name
    with pytest.raises(ValueError, match="BAD_SOURCE"):
        request_plan.source(_source(basename=""))
    with pytest.raises(ValueError, match="BAD_SHA"):
        request_plan.source(_source(sha256="x"))
    assert request_plan.source(_source())["alias_id"] == "a1"


def test_mapping_rules_and_errors():
    sources = [_source()]
    requests = [{"id": "r1", "source_names": ["Foo.wav"], "base": "foo"}]
    assert request_plan.mapping(sources, requests)[0]["status"] == "matched"
    assert request_plan.mapping([_source(basename="Foo.flac")],
                                [{"id": "r1", "source_names": [],
                                  "base": "foo"}])[0]["rule"] == "stem"
    equal = [{"id": "r1", "source_names": ["Foo.wav"], "base": "foo"},
             {"id": "r2", "source_names": ["Foo.wav"], "base": "foo"}]
    assert request_plan.mapping(sources, equal)[0]["status"] == "ambiguous"
    assert request_plan.mapping([_source(basename="Other.json")],
                                requests)[0]["status"] == "unassigned"
    manual = request_plan.mapping(sources, requests, {"a1": "r1"})[0]
    assert manual["rule"] == "manual" and manual["status"] == "matched"
    manual_none = request_plan.mapping(sources, requests, {"a1": None})[0]
    assert manual_none["rule"] == "manual" and manual_none["status"] == "unassigned"
    with pytest.raises(ValueError, match="DUPLICATE_REQUEST_ID"):
        request_plan.mapping([], [{"id": "r1"}, {"id": "r1"}])
    with pytest.raises(ValueError, match="SOURCE_LIMIT_OR_DUPLICATE"):
        request_plan.mapping([_source(), _source()], requests)
    with pytest.raises(ValueError, match="UNKNOWN_MAPPING_ID"):
        request_plan.mapping(sources, requests, {"missing": None})
    with pytest.raises(ValueError, match="UNKNOWN_MAPPING_ID"):
        request_plan.mapping(sources, requests, {"a1": "missing"})


def test_progress_groups_and_unassigned():
    requests = [
        {"revision_id": "rev1", "id": "r1", "scope": "request",
         "expected_count": 2},
        {"revision_id": "rev2", "id": "r2", "scope": "source",
         "expected_count": None},
    ]
    assignments = [
        {"assignment_id": "a1", "revision_id": "rev1", "source_sha256": "h1"},
        {"assignment_id": "a2", "revision_id": "rev2", "source_sha256": "h2"},
        {"assignment_id": "a3", "revision_id": None, "source_sha256": None},
    ]
    active = [
        {"candidate_id": "c1", "assignment_id": "a1",
         "decision": "accepted", "export_ready": True},
        {"candidate_id": "c2", "assignment_id": "a2",
         "decision": "unreviewed", "export_ready": False},
        {"candidate_id": "c3", "assignment_id": "a3",
         "decision": "deferred", "export_ready": False},
    ]
    result = request_plan.progress(requests, assignments, active)
    assert result["unassigned_candidates"] == ["c3"]
    assert len(result["groups"]) == 2
    first = result["groups"][0]
    assert first["revision_id"] == "rev1" and first["missing"] == 1
    source_group = next(g for g in result["groups"]
                        if g["revision_id"] == "rev2")
    assert source_group["scope_key"] == "h2"
    assert source_group["missing"] is None and source_group["surplus"] is None


def test_progress_errors_and_unmapped():
    requests = [{"revision_id": "rev1", "id": "r1", "scope": "request",
                 "expected_count": 1}]
    assignments = [{"assignment_id": "a1", "revision_id": "rev1",
                    "source_sha256": "h1"}]
    active = [{"candidate_id": "c1", "assignment_id": "a1",
               "decision": "unreviewed", "export_ready": False}]
    with pytest.raises(ValueError, match="DUPLICATE_ID"):
        request_plan.progress([requests[0], requests[0]], [], [])
    with pytest.raises(ValueError, match="DUPLICATE_ID"):
        request_plan.progress(requests, [assignments[0], assignments[0]], [])
    with pytest.raises(ValueError, match="UNKNOWN_REQUEST_REVISION"):
        request_plan.progress(requests, [
            {"assignment_id": "a2", "revision_id": "rev2",
             "source_sha256": "h"}], [])
    with pytest.raises(ValueError, match="DUPLICATE_ACTIVE_CANDIDATE"):
        request_plan.progress(requests, assignments, [active[0], active[0]])
    for row in (
        {**active[0], "assignment_id": "missing"},
        {**active[0], "decision": "bad"},
        {**active[0], "export_ready": 1},
        {**active[0], "decision": "rejected", "export_ready": True},
    ):
        with pytest.raises(ValueError, match="BAD_ACTIVE_ROW"):
            request_plan.progress(requests, assignments, [row])
    unmapped = request_plan.progress(
        [{"revision_id": "rev1", "id": "r1", "scope": "source",
          "expected_count": 1}], [], [])
    assert unmapped["unmapped_source_scope_revisions"] == ["rev1"]
