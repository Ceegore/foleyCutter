"""Auftraege, Namen und Undo gegen echte Projektdatenbank und echte Vertraege.

``Rpc`` ruft den echten Controller im selben Prozess auf: Parameter und
Ergebnisse laufen durch die ausgelieferten JSON-Schemas. Clips werden ohne
Rendern direkt angelegt; der letzte Test geht mit echtem Ton durch den
Controller-Prozess.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from foley_engine import controller, ledger, requests
from foley_engine.lib.rpc import ServiceError
from foley_engine.store import Project

CONTRACTS = Path(requests.__file__).resolve().parents[1] / "contracts"
H = "a" * 64


def _tok() -> str:
    return "t-" + uuid.uuid4().hex


class Rpc:
    def __init__(self, root: Path) -> None:
        root.mkdir()
        shared = CONTRACTS / "_shared"
        self.p = Project.create(root, name="t")
        self.ctl = controller.Controller(
            contract=controller._load_contract_map(CONTRACTS / "rpc.json", shared_dir=shared),
            tools={}, project=self.p,
            extra_contracts={"requests": controller._load_contract_map(
                CONTRACTS / "requests.json", shared_dir=shared)},
            extra_modules={"requests": requests.handle})
        self.n = 0

    def __call__(self, method: str, **params):
        return self.ctl.dispatch(method, params)

    def code(self, method: str, **params) -> str:
        with pytest.raises(ServiceError) as ctx:
            self(method, **params)
        # Jeder Fehler traegt Code und einen Text, der nicht nur der Code ist.
        assert str(ctx.value) != ctx.value.code
        return ctx.value.code

    # -- Daten ------------------------------------------------------------
    def source(self, name: str) -> dict:
        self.n += 1
        sid, aid, asg, trk = (str(uuid.uuid4()) for _ in range(4))
        sha = f"{self.n:064x}"
        self.p.db.execute(
            "INSERT INTO source VALUES(?,?,?,?,'copy','x',1,?,'copied',NULL,'t')",
            (sid, self.p.id, sha, name, self.n))
        self.p.db.execute("INSERT INTO source_alias VALUES(?,?,?,NULL,?,?,'t')",
                          (aid, sid, name, name.casefold(), self.n))
        self.p.db.execute(
            "INSERT INTO assignment(id,project_id,source_id,source_alias_id,request_id,"
            "stream_index,logical_key,order_index,state_version,created_at) "
            "VALUES(?,?,?,?,NULL,0,?,?,0,'t')", (asg, self.p.id, sid, aid, sid, self.n))
        self.p.db.execute(
            "INSERT INTO track(id,source_id,sample_rate,channel_count,frame_count,"
            "stream_index,created_at) VALUES(?,?,48000,1,48000,0,'t')", (trk, sid))
        return {"alias": aid, "asg": asg, "track": trk, "name": name}

    def clip(self, src: dict, stem: str, warnings=("LOUD",), decision=None) -> str:
        """Clip wie aus ``editor.commit``: Namensraum nach aktueller Zuordnung."""
        from foley_engine import cuts, rendering
        db = self.p.db
        self.n += 1
        cid, rev, art = (str(uuid.uuid4()) for _ in range(3))
        ns = cuts._namespace_for_assignment(db, src["asg"])
        variant, _, stem = rendering.choose_reserved_name(
            db, namespace=ns, prefix=None, base=stem, container="wav", candidate_id=None)
        with self.p.transaction():
            db.execute("INSERT INTO candidate(id,assignment_id,name_namespace,variant_no,"
                       "lifecycle,state_version,created_at) VALUES(?,?,?,?,'active',1,?)",
                       (cid, src["asg"], ns, variant, f"{self.n:06d}"))
            db.execute("INSERT INTO revision VALUES(?,?,1,NULL,?,0,100,'{}',?,'editor','t')",
                       (rev, cid, src["track"], H))
            db.execute("UPDATE candidate SET current_revision_id=? WHERE id=?", (rev, cid))
            db.execute("INSERT INTO name_reservation VALUES(?,?,?,?,?,'t')",
                       (str(uuid.uuid4()), ns, variant, cid, f"{stem}_v{variant:03d}"))
            db.execute("INSERT INTO artifact VALUES(?,'revision',?,'pcm_master','f',?,?,?,?,1,"
                       "'{}','published','t')", (art, rev, art + ".wav", art + ".json", H, H))
            for code in warnings or ("OK",):
                db.execute("INSERT INTO qc_result VALUES(?,?,?,'render',?,?,?,?,'{}','t')",
                           (str(uuid.uuid4()), rev, art, H, H,
                            "review" if warnings else "info", code))
        if decision:
            self.decide(cid, decision)
        return cid

    def row(self, cid: str):
        return self.p.db.execute("SELECT * FROM candidate WHERE id=?", (cid,)).fetchone()

    def decision(self, cid: str) -> tuple[str, list[str]]:
        r = self.p.db.execute(
            "SELECT decision, acknowledged_warning_ids_json a FROM review_decision "
            "WHERE candidate_id=? ORDER BY decision_no DESC LIMIT 1", (cid,)).fetchone()
        return (r["decision"], json.loads(r["a"])) if r else ("unreviewed", [])

    def decide(self, cid: str, decision: str) -> None:
        r = self.row(cid)
        self("review.set", candidate_id=cid, revision_id=r["current_revision_id"],
             expected_state_version=r["state_version"], decision=decision,
             mutation_token=_tok(), ack=["LOUD"] if decision == "accepted" else [])

    def names(self) -> dict[str, str]:
        from foley_engine import cuts
        return {r["id"]: cuts._candidate_name(self.p.db, r["id"])
                for r in self.p.db.execute("SELECT id FROM candidate")}

    # -- Ablaeufe ---------------------------------------------------------
    def commit(self, *rows) -> dict:
        text = json.dumps({"schema_version": 1, "requests": list(rows)})
        parsed = self("request.parse", json=text)
        return self("request.commit", json=text, mutation_token=_tok(),
                    expected_catalog_hash=parsed["catalog_hash"], confirmed_warnings=True)

    def list(self, **kw) -> dict:
        return self("request.list", limit=200, offset=0, **kw)

    def item(self, key: str) -> dict:
        return next(i for i in self.list()["items"] if i["external_key"] == key)

    def assign(self, src: dict, key, **kw) -> dict:
        listing = self.list()
        m = next(m for m in listing["mapping"] if m["alias_id"] == src["alias"])
        return self("request.assign", alias_id=src["alias"], request_external_key=key,
                    expected_state_version=m["state_version"],
                    preview_hash=listing["preview_hash"], mutation_token=_tok(), **kw)

    def rename(self, preview: dict, **kw):
        return dict(preview_hash=preview["preview_hash"], mutation_token=_tok(), items=[
            {"candidate_id": i["candidate_id"], "proposed_name": i["proposed_name"],
             "expected_state_version": i["current_state_version"]} for i in preview["items"]])


@pytest.fixture
def rpc(tmp_path):
    r = Rpc(tmp_path / "proj")
    yield r
    r.p.close()


# -- 5: Undo -----------------------------------------------------------------

def _bulk(rpc: Rpc, ids, decision):
    items = []
    for cid in ids:
        r = rpc.row(cid)
        items.append({"candidate_id": cid, "revision_id": r["current_revision_id"],
                      "expected_state_version": r["state_version"], "decision": decision})
    out = []
    for start in range(0, len(items), 200):
        out.append(rpc("review.bulk", items=items[start:start + 200], mutation_token=_tok()))
    return out


def _undo(rpc: Rpc, action, cid):
    return rpc("review.undo", action_id=action["action_id"], candidate_id=cid,
               expected_state_version=rpc.row(cid)["state_version"], mutation_token=_tok())


def test_undo_restores_exact_decisions_of_260_clips_over_two_chunks(rpc):
    src = rpc.source("a.wav")
    states = ("accepted", "deferred", "rejected", None)
    ids = [rpc.clip(src, "door", decision=states[i % 4]) for i in range(260)]
    before = {cid: rpc.decision(cid) for cid in ids}
    assert before[ids[0]] == ("accepted", ["LOUD"])
    actions = _bulk(rpc, ids, "rejected")
    assert [a["counts"]["applied"] for a in actions] == [200, 60]
    assert {rpc.decision(c)[0] for c in ids} == {"rejected"}
    for action in actions:
        for entry in action["applied_ids"]:
            out = _undo(rpc, action, entry["candidate_id"])
            assert out["restored_decision"] == before[entry["candidate_id"]][0]
    after = {cid: rpc.decision(cid) for cid in ids}
    # "undone" ist der gespeicherte Marker fuer ungeprueft.
    assert {c: (d.replace("undone", "unreviewed"), a) for c, (d, a) in after.items()} == before
    # Kein zweites Undo derselben Aktion.
    assert rpc.code("review.undo", action_id=actions[0]["action_id"], candidate_id=ids[0],
                    expected_state_version=rpc.row(ids[0])["state_version"],
                    mutation_token=_tok()) == "STALE_STATE_VERSION"


def test_undo_never_restores_acceptance_over_a_new_warning(rpc):
    cid = rpc.clip(rpc.source("a.wav"), "door", decision="accepted")
    action = _bulk(rpc, [cid], "rejected")[0]
    row = rpc.p.db.execute("SELECT * FROM qc_result").fetchone()
    rpc.p.db.execute("INSERT INTO qc_result VALUES(?,?,?,?,?,?,'review','NEW','{}',?)",
                     (str(uuid.uuid4()), row["revision_id"], row["artifact_id"], row["stage"],
                      row["profile_hash"], row["engine_hash"], row["checked_at"]))
    assert rpc.code("review.undo", action_id=action["action_id"], candidate_id=cid,
                    expected_state_version=rpc.row(cid)["state_version"],
                    mutation_token=_tok()) == "UNDO_QC_CHANGED"
    assert rpc.decision(cid)[0] == "rejected"


# -- 4: seltsame Quellnamen ----------------------------------------------------

def test_odd_source_names_leave_other_sources_usable(rpc):
    for name in ("take..2.wav", "ドア.wav", "Tür: zu?.wav", "CON.wav", "Glas.aiff", "ok.wav"):
        rpc.source(name)
    rpc.commit({"id": "OK", "label": "ok"}, {"id": "T2", "label": "take 2"},
               {"id": "G", "label": "Glas"})
    mapping = {m["basename"]: (m["status"], m["request_external_key"])
               for m in rpc.list()["mapping"]}
    assert mapping["ok.wav"] == ("matched", "OK")
    assert mapping["take..2.wav"] == ("matched", "T2")
    assert mapping["Glas.aiff"] == ("matched", "G")
    assert mapping["ドア.wav"] == ("unassigned", None)


# -- 2/3: Soll/Ist -------------------------------------------------------------

def test_counts_follow_the_request_across_catalog_edits(rpc):
    src = rpc.source("wooden_door.wav")
    door = {"id": "DOOR", "filename": "wooden_door.wav", "expected_count": 2}
    assert rpc.commit(door)["mapping_applied"] == 1
    listing = rpc.list()
    assert listing["mapping"][0]["applied"] and listing["mapping"][0]["rule"] == "stem"
    rpc.clip(src, "wooden_door", decision="accepted")
    assert (rpc.item("DOOR")["counts"]["accepted"], rpc.item("DOOR")["missing"]) == (1, 1)
    rpc.commit({**door, "expected_count": 3})
    item = rpc.item("DOOR")
    assert (item["revision"], item["counts"]["accepted"], item["missing"]) == (2, 1, 2)
    rpc.clip(src, "wooden_door", decision="accepted")
    assert rpc.item("DOOR")["missing"] == 1
    # Ein neuer Basisname im Katalog gilt fuer den naechsten Schnitt.
    from foley_engine import cuts
    rpc.commit({**door, "filename": "oak_door.wav", "source_names": ["wooden_door.wav"]})
    assert cuts._default_base_name(rpc.p.db, src["asg"]) == "oak_door"


def test_old_project_with_assignment_on_old_revision_is_repaired(rpc):
    src = rpc.source("x.wav")
    rpc.commit({"id": "D", "label": "door", "expected_count": 1})
    rpc.assign(src, "D")
    old = rpc.p.db.execute("SELECT id FROM request").fetchone()["id"]
    rpc.clip(src, "door", decision="accepted")
    rpc.commit({"id": "D", "label": "door", "expected_count": 2})
    rpc.p.db.execute("UPDATE assignment SET request_id=?, mapping_rule=NULL", (old,))
    assert rpc.item("D")["counts"]["accepted"] == 1
    assert rpc.p.db.execute("SELECT request_id FROM assignment").fetchone()[0] != old
    assert rpc.list()["mapping"][0]["rule"] == "manual"


def test_matches_apply_to_later_sources_and_stay_overridable(rpc):
    rpc.commit({"id": "DOOR", "label": "door"}, {"id": "WIND", "label": "wind"},
               {"id": "A", "label": "a", "source_names": ["both.wav"]},
               {"id": "B", "label": "b", "source_names": ["both.wav"]})
    src, both = rpc.source("door.wav"), rpc.source("both.wav")
    rows = {m["basename"]: m for m in rpc.list()["mapping"]}
    assert rows["door.wav"]["applied"] and rows["door.wav"]["state_version"] == 1
    assert rows["both.wav"]["status"] == "ambiguous" and not rows["both.wav"]["applied"]
    # Lesen ohne neue Lage schreibt nichts mehr.
    assert rpc.list()["preview_hash"] == rpc.list()["preview_hash"]
    rpc.assign(src, "WIND")
    rpc.commit({"id": "DOOR", "label": "door", "expected_count": 9})
    row = {m["basename"]: m for m in rpc.list()["mapping"]}["door.wav"]
    assert (row["request_external_key"], row["rule"]) == ("WIND", "manual")
    rpc.assign(src, None)
    row = {m["basename"]: m for m in rpc.list()["mapping"]}["door.wav"]
    assert (row["request_external_key"], row["applied"]) == (None, False)
    assert both


# -- 10: Geltungsbereich Quelle -------------------------------------------------

def test_scope_source_applies_target_to_every_source(rpc):
    one, two = rpc.source("one.wav"), rpc.source("two.wav")
    rpc.commit({"id": "A", "label": "x", "expected_count": 1, "scope": "source",
                "source_names": ["one.wav", "two.wav"]})
    rpc.clip(one, "x", decision="accepted")
    rpc.clip(one, "x", decision="accepted")
    item = rpc.item("A")
    assert (item["expected_total"], item["missing"], item["surplus"]) == (2, 1, 1)
    assert [(s["basename"], s["missing"], s["surplus"]) for s in item["per_source"]] == [
        ("one.wav", 0, 1), ("two.wav", 1, 0)]
    rpc.clip(two, "x", decision="accepted")
    assert rpc.item("A")["missing"] == 0


# -- 1b: Umbenennen --------------------------------------------------------------

def _deliver(rpc: Rpc, cid: str, name: str, state="committed") -> None:
    with rpc.p.transaction():
        ledger.ensure_schema(rpc.p)
        target = ledger.register_target(rpc.p, project_id=rpc.p.id, canonical_root_ref="r",
                                        logical_target_id="l", kind="managed", now="t")
        run = str(uuid.uuid4())
        rpc.p.db.execute("INSERT INTO delivery_run VALUES(?,?,?,'full',?,?,'t','t')",
                         (run, target, state, json.dumps({"entries": [cid]}), H))
        if state == "committed":
            ledger.commit_delivery(
                rpc.p, {"target_id": target, "logical_target_id": "l", "run_id": run},
                [{"candidate_id": cid, "name": name, "format_hash": H,
                  "stable_fingerprint": H, "audio_sha256": H, "sidecar_sha256": H}], "t")


def test_rename_one_clip_and_prefix_all(rpc):
    src = rpc.source("a.wav")
    first, second = rpc.clip(src, "door_slam"), rpc.clip(src, "door_slam")
    preview = rpc("naming.preview", renames=[{"candidate_id": second, "base_stem": "Door Close"}])
    assert [(i["current_name"], i["proposed_name"], i["locked"], i["conflict"])
            for i in preview["items"]] == [
        ("door_slam_v002.wav", "door_close_v002.wav", False, False)]
    assert rpc("naming.apply", **rpc.rename(preview))["committed"][0]["changed"] is True
    assert rpc.names() == {first: "door_slam_v001.wav", second: "door_close_v002.wav"}
    # Derselbe Preview ein zweites Mal ist veraltet.
    assert rpc.code("naming.apply", **rpc.rename(preview)) == "STALE_NAME"
    rpc("naming.apply", **rpc.rename(rpc("naming.preview", prefix="PK")))
    assert rpc.names() == {first: "pk_door_slam_v001.wav", second: "pk_door_close_v002.wav"}
    assert rpc.code("naming.preview", renames=[
        {"candidate_id": first, "base_stem": "a/b"}]) == "BAD_BASE_STEM"


def test_rename_conflict_is_shown_and_rejected_but_swap_works(rpc):
    a, b = rpc.source("a.wav"), rpc.source("b.wav")
    x, y = rpc.clip(a, "x"), rpc.clip(b, "y")
    preview = rpc("naming.preview", renames=[{"candidate_id": x, "base_stem": "y"}])
    assert preview["items"][0]["conflict"] and preview["items"][0]["note"]
    assert rpc.code("naming.apply", **rpc.rename(preview)) == "NAME_CONFLICT"
    swap = rpc("naming.preview", renames=[{"candidate_id": x, "base_stem": "y"},
                                          {"candidate_id": y, "base_stem": "x"}])
    assert not any(i["conflict"] for i in swap["items"])
    rpc("naming.apply", **rpc.rename(swap))
    assert rpc.names() == {x: "y_v001.wav", y: "x_v001.wav"}


def test_rename_after_export_is_explicit_and_locked_only_in_flight(rpc):
    src = rpc.source("a.wav")
    cid, other = rpc.clip(src, "door"), rpc.clip(rpc.source("b.wav"), "bell")
    _deliver(rpc, cid, "door_v001.wav")
    want = [{"candidate_id": cid, "base_stem": "gate"}]
    item = rpc("naming.preview", renames=want)["items"][0]
    assert item["exported_as"] == ["door_v001.wav"] and "door_v001.wav" in item["note"]
    assert item["locked"] is False
    rpc("naming.apply", **rpc.rename(rpc("naming.preview", renames=want)))
    assert rpc.names()[cid] == "gate_v001.wav"
    # Der ausgelieferte Name bleibt fuer andere Clips vergeben.
    assert rpc("naming.preview", renames=[
        {"candidate_id": other, "base_stem": "door"}])["items"][0]["conflict"]
    _deliver(rpc, cid, "gate_v001.wav", state="prepared")
    preview = rpc("naming.preview", renames=[{"candidate_id": cid, "base_stem": "late"}])
    assert preview["items"][0]["locked"]
    assert rpc.code("naming.apply", **rpc.rename(preview)) == "NAMED_ARTIFACT_LOCKED"


# -- 14: Quelle umhaengen ----------------------------------------------------------

def test_reassign_keeps_existing_clips_unless_moved(rpc):
    src = rpc.source("raw.wav")
    loose = rpc.clip(src, "raw", decision="accepted")  # noch ohne Auftrag
    rpc.commit({"id": "DOOR", "label": "door", "expected_count": 1},
               {"id": "WIND", "label": "wind", "expected_count": 1})
    rpc.assign(src, "DOOR")
    assert rpc.item("DOOR")["counts"]["accepted"] == 1
    named = rpc.clip(src, "door", decision="accepted")
    assert rpc.assign(src, "WIND")["moved"] == 0
    assert rpc.item("DOOR")["counts"]["accepted"] == 2
    assert rpc.item("WIND")["counts"]["active"] == 0
    assert rpc.names() == {loose: "raw_v001.wav", named: "door_v001.wav"}
    assert rpc.list()["mapping"][0]["clips"] == [{"request_external_key": "DOOR", "count": 2}]

    plan = rpc.list(assign_preview={"alias_id": src["alias"],
                                    "request_external_key": "WIND"})["assign_preview"]
    assert plan["movable"] == 2
    assert {c["current_name"]: c["name_if_moved"] for c in plan["clips"]} == {
        "raw_v001.wav": "wind_v001.wav", "door_v001.wav": "wind_v002.wav"}
    rpc.decide(named, "rejected")
    with pytest.raises(ServiceError) as ctx:
        rpc.assign(src, "WIND", move_existing=True, move_preview_hash=plan["move_preview_hash"])
    assert ctx.value.code == "STALE_MOVE_PREVIEW"
    plan = rpc.list(assign_preview={"alias_id": src["alias"],
                                    "request_external_key": "WIND"})["assign_preview"]
    assert rpc.assign(src, "WIND", move_existing=True,
                      move_preview_hash=plan["move_preview_hash"])["moved"] == 2
    assert set(rpc.names().values()) == {"wind_v001.wav", "wind_v002.wav"}
    assert rpc.item("DOOR")["counts"]["active"] == 0
    assert rpc.item("WIND")["counts"]["active"] == 2
    # Der naechste Schnitt setzt die Nummerierung fort.
    rpc.clip(src, "wind")
    assert "wind_v003.wav" in rpc.names().values()


# -- 6/7/9/12: Einlesen --------------------------------------------------------------

def _rows(out):
    return [(r["external_key"], r["base_name"], r["expected_count"]) for r in out["rows"]]


@pytest.mark.parametrize("label,base", [
    ("Tür: zu / auf?", "tuer_zu_auf"), ('Tür "laut"', "tuer_laut"),
    ("Schritte usw.", "schritte_usw"), ("Schritte... schnell", "schritte_schnell"),
    ("ドア", "request_a"),
])
def test_labels_are_display_text(rpc, label, base):
    out = rpc("request.parse", json=json.dumps(
        {"schema_version": 1, "requests": [{"id": "A", "label": label}]}))
    assert (out["rows"][0]["label"], out["rows"][0]["base_name"]) == (label, base)
    assert out["issues"][0]["id"] == "A" and out["skipped"] == 0


def test_long_label_fits_the_contract(rpc):
    for length in (201, 1024, 5000):
        out = rpc("request.parse", json=json.dumps(
            {"schema_version": 1, "requests": [{"id": "L", "label": "ü" * length}]}))
        assert len(out["rows"][0]["label"]) == min(length, 1024)
        assert ("LABEL_TRUNCATED" in out["warnings"]) == (length > 1024)
        assert len(out["rows"][0]["base_name"]) <= 100
    rpc.commit({"id": "L", "label": "ü" * 1024})
    assert rpc.item("L")["label"] == "ü" * 1024


def test_bad_rows_are_reported_with_line_and_others_import(rpc):
    text = ('{"schema_version": 1, "requests": [\n {"id": "A", "label": "a"},\n'
            ' {"id": "B", "label": "b", "expected_count": 0},\n {"id": "C"},\n'
            ' {"id": "A", "label": "nochmal"},\n]}')
    out = rpc("request.parse", json=text)
    assert _rows(out) == [("A", "a", None)] and out["skipped"] == 3
    assert [(i["code"], i["row"], i["id"], i["line"]) for i in out["issues"]
            if i["severity"] == "error"] == [
        ("BAD_EXPECTED_COUNT", 2, "B", 3), ("NAME_REQUIRED", 3, "C", 4),
        ("DUPLICATE_REQUEST_ID", 4, "A", 5)]
    assert "ROW_SKIPPED" in out["warnings"] and "JSON_TRAILING_COMMA" in out["warnings"]
    assert out["issues"][0]["message"].startswith("Zeile 3 (B): Die Sollzahl")
    assert rpc.code("request.commit", json=text, mutation_token=_tok(),
                    expected_catalog_hash=out["catalog_hash"]) == \
        "IMPORT_WARNINGS_REQUIRE_CONFIRMATION"
    rpc("request.commit", json=text, mutation_token=_tok(), confirmed_warnings=True,
        expected_catalog_hash=out["catalog_hash"])
    assert rpc.list()["total"] == 1


@pytest.mark.parametrize("text,rows", [
    ("Tür zu\nGlas klirrt\n", [("tuer_zu", "tuer_zu", None), ("glas_klirrt", "glas_klirrt", None)]),
    ("\ufeff1. Tür zu (3x)\r\n2. Glas klirrt, Anzahl: 2\r\n",
     [("tuer_zu", "tuer_zu", 3), ("glas_klirrt", "glas_klirrt", 2)]),
    ("- 3x Tür zu\n- Wind x4\n* Regen 5 Stück\n",
     [("tuer_zu", "tuer_zu", 3), ("wind", "wind", 4), ("regen", "regen", 5)]),
    ("DOOR - Tür zu, Soll 3\nPK-2: Glas\n[X] Wind\n",
     [("DOOR", "tuer_zu", 3), ("PK-2", "glas", None), ("X", "wind", None)]),
    ("id: DOOR Tür zu x3\nid: W, Name: Wind, count: 2\n",
     [("DOOR", "tuer_zu", 3), ("W", "wind", 2)]),
    ("Dateiname: tuer\nID: DOOR\nAnzahl: 3\nDateiname: glas\nID: G\nStück: 2\n",
     [("DOOR", "tuer", 3), ("G", "glas", 2)]),
    ("- ID: DOOR\n- **Name:** Tür: zuschlagen\n- Soll: 3x\n\n- ID: B\n- Name: b\n",
     [("DOOR", "tuer_zuschlagen", 3), ("B", "b", None)]),
    ("Hier der Katalog:\n```json\n{\"requests\": [{\"id\": \"A\", \"label\": \"x\"}]}\n```\n",
     [("A", "x", None)]),
    ("Raum 4x4\nTür: zu\n", [("raum_4x4", "raum_4x4", None), ("tuer_zu", "tuer_zu", None)]),
])
def test_text_as_people_write_it(rpc, text, rows):
    for q in ({"json": text}, {"input": {"kind": "txt", "raw": text}}):
        assert _rows(rpc("request.parse", **q)) == rows


def test_unknown_label_and_json_error_name_the_line(rpc):
    out = rpc("request.parse", json="ID: A\nName: x\nPriorität: hoch\n")
    issue = next(i for i in out["issues"] if i["code"] == "UNKNOWN_LABEL")
    assert issue["line"] == 3 and "Priorität" in issue["message"]
    with pytest.raises(ServiceError) as ctx:
        rpc("request.parse", json='{"requests": [\n {"id": "A" "label": "x"}\n]}')
    assert ctx.value.code == "JSON_BLOCK_INVALID" and "Zeile 2" in str(ctx.value)


def test_markdown_adapter_output_keeps_its_lines_and_issues(rpc):
    out = rpc("request.parse", input={
        "kind": "requests", "warnings": ["UNKNOWN_COLUMN"], "lines": [3, 4],
        "issues": [{"severity": "warning", "code": "UNKNOWN_COLUMN", "line": 1, "detail": "Notiz"}],
        "document": {"schema_version": 1, "requests": [
            {"id": "A", "label": "a"}, {"id": "B"}]}})
    assert [(i["code"], i["line"]) for i in out["issues"]] == [
        ("NAME_REQUIRED", 4), ("UNKNOWN_COLUMN", 1)]
    assert "Notiz" in out["issues"][1]["message"]


def test_duplicate_stem_warning_names_both_requests(rpc):
    out = rpc("request.parse", json=json.dumps({"schema_version": 1, "requests": [
        {"id": "A", "label": "Tür zu"}, {"id": "B", "label": "tuer_zu"}]}))
    issue = next(i for i in out["issues"] if i["code"] == "DUPLICATE_STEM")
    assert "A (" in issue["message"] and "B (" in issue["message"]
    rpc.commit({"id": "A", "label": "Tür zu"})
    out = rpc("request.parse", json='[{"id": "B", "label": "tuer_zu"}]')
    assert "DUPLICATE_STEM" in out["warnings"]


def test_full_size_catalog_commits(rpc):
    out = rpc.commit(*({"id": f"request-number-{i:04d}", "label": f"Sound {i}"}
                       for i in range(2000)))
    assert len(out["changed"]) == 2000 and rpc.list()["total"] == 2000


# -- echter Ton, echter Prozess --------------------------------------------------------

def test_real_controller_cut_count_rename_reassign(tmp_path):
    import test_rpc_product as product
    wav = tmp_path / "take..2.wav"
    product._impulse_wav(wav)
    ctl = product.ControllerProcess()
    try:
        ctl.ok("project.create", {"root": str(tmp_path / "p"), "name": "N"})
        ctl.ok("import.commit", {"paths": [str(wav)], "copy_mode": "copy", "recurse": False,
                                 "mutation_token": _tok()})
        track = ctl.ok("tracks.list", {"limit": 10, "offset": 0})["items"][0]
        text = "1. Take 2 (2x)\n2. Wind\n"
        parsed = ctl.ok("request.parse", {"input": text})
        assert ctl.ok("request.commit", {
            "input": text, "expected_catalog_hash": parsed["catalog_hash"],
            "confirmed_warnings": True, "mutation_token": _tok()})["mapping_applied"] == 1
        clip = ctl.ok("editor.commit", {
            "assignment_id": track["assignment_id"], "track_id": track["track_id"],
            "start_frame": 4800, "end_frame_exclusive": 14400, "mutation_token": _tok()})
        assert clip["name"] == "take_2_v001.wav"
        listing = ctl.ok("request.list", {"limit": 10, "offset": 0})
        assert [i["counts"]["active"] for i in listing["items"]] == [1, 0]
        preview = ctl.ok("naming.preview", {"renames": [
            {"candidate_id": clip["candidate_id"], "base_stem": "door_close"}]})
        ctl.ok("naming.apply", {
            "preview_hash": preview["preview_hash"], "mutation_token": _tok(), "items": [{
                "candidate_id": clip["candidate_id"], "proposed_name": "door_close_v001.wav",
                "expected_state_version": preview["items"][0]["current_state_version"]}]})
        assert ctl.ok("proposal.list", {"candidate_id": clip["candidate_id"]})[
            "proposals"][0]["name"] == "door_close_v001.wav"
        # Fehler kommen mit Code und lesbarem Text ueber die Leitung.
        error = ctl.request("naming.apply", {
            "preview_hash": preview["preview_hash"], "mutation_token": _tok(), "items": [{
                "candidate_id": clip["candidate_id"], "proposed_name": "door_close_v001.wav",
                "expected_state_version": 0}]})["error"]
        assert error["code"] == "STALE_NAME" and "Der Clip wurde" in error["message"]
    finally:
        ctl.close()
