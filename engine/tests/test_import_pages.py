"""Paging-/Idempotenz-Tests fuer ``import.commit`` ueber den echten stdio-RPC.

Nutzt dieselben Fixtures wie ``test_rpc_product`` (``workdir``, ``media``) und
spricht ausschliesslich JSON Lines mit dem Controller-Subprozess. Kein Mock,
keine Interna-Imports.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from test_rpc_product import media, workdir  # noqa: F401  (Pytest-Fixtures)


def _copy_sources(media: Path, tmp_path: Path) -> tuple[Path, list[str]]:
    folder = tmp_path / "nested"
    folder.mkdir(parents=True, exist_ok=True)
    names = [f"impuls-{i}.mkv" for i in range(1, 6)]
    for name in names:
        shutil.copyfile(media, folder / name)
    return folder, names


def test_import_commit_pagination(workdir: dict, media: Path, tmp_path: Path) -> None:
    ctl = workdir["ctl"]
    ctl.ok("hello", {"protocol_version": 1})
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "Pages"})

    folder, _names = _copy_sources(media, tmp_path)
    base = {"paths": [str(folder)], "recurse": True, "copy_mode": "copy"}

    first_token = "pg-" + uuid.uuid4().hex
    first = ctl.ok("import.commit", {
        **base, "file_offset": 0, "file_limit": 2,
        "mutation_token": first_token,
    })
    assert len(first["items"]) == 2 and not first["errors"]
    assert first["file_total"] == 5
    listing_id = first["listing_id"]
    assert isinstance(listing_id, str) and len(listing_id) == 64

    # Idempotenter Replay der ersten Seite mit exakt demselben mutation_token:
    # identische Antwort, keine Duplikate.
    replay = ctl.ok("import.commit", {
        **base, "file_offset": 0, "file_limit": 2,
        "mutation_token": first_token,
    })
    assert replay == first

    second = ctl.ok("import.commit", {
        **base, "file_offset": 2, "file_limit": 2, "listing_id": listing_id,
        "mutation_token": "pg-" + uuid.uuid4().hex,
    })
    assert len(second["items"]) == 2 and not second["errors"]
    third = ctl.ok("import.commit", {
        **base, "file_offset": 4, "file_limit": 2, "listing_id": listing_id,
        "mutation_token": "pg-" + uuid.uuid4().hex,
    })
    assert len(third["items"]) == 1 and not third["errors"]

    # Wiederholter Lauf einer Folgeseite bleibt idempotent.
    again = ctl.ok("import.commit", {
        **base, "file_offset": 2, "file_limit": 2, "listing_id": listing_id,
        "mutation_token": "pg-" + uuid.uuid4().hex,
    })
    assert [i["assignment_id"] for i in again["items"]] == \
        [i["assignment_id"] for i in second["items"]]

    tracks = ctl.ok("tracks.list", {"limit": 100, "offset": 0})
    seen = {i["assignment_id"] for i in first["items"] + second["items"] + third["items"]}
    assert len(seen) == 5
    assert len(tracks["items"]) == 5
    assert {i["assignment_id"] for i in tracks["items"]} == seen


def test_import_commit_paging_guard(workdir: dict, media: Path, tmp_path: Path) -> None:
    ctl = workdir["ctl"]
    ctl.ok("hello", {"protocol_version": 1})
    ctl.ok("project.create", {"root": str(workdir["project"]), "name": "Guards"})

    folder, _names = _copy_sources(media, tmp_path)
    base = {"paths": [str(folder)], "recurse": True, "copy_mode": "copy"}

    first = ctl.ok("import.commit", {
        **base, "file_offset": 0, "file_limit": 2,
        "mutation_token": "gd-" + uuid.uuid4().hex,
    })
    listing_id = first["listing_id"]
    assert len(first["items"]) == 2

    # listing_id fehlt bei file_offset > 0 -> struktureller Fehler.
    missing = ctl.request("import.commit", {
        **base, "file_offset": 2, "file_limit": 2,
        "mutation_token": "gd-" + uuid.uuid4().hex,
    })
    assert "error" in missing, missing

    # Malformed Paging-Parameter werden abgewiesen.
    for bad in (
        {"file_offset": None, "file_limit": 2},
        {"file_offset": 2, "file_limit": 0},
        {"file_offset": 2, "file_limit": 33},
        {"file_offset": -1, "file_limit": 2},
        {"file_offset": 2, "file_limit": 2, "listing_id": "zz"},
        {"listing_id": listing_id},
    ):
        msg = ctl.request("import.commit", {
            **base, "mutation_token": "gd-" + uuid.uuid4().hex, **bad,
        })
        assert "error" in msg, (bad, msg)

    before_stale = ctl.ok("tracks.list", {"limit": 100, "offset": 0})
    assert len(before_stale["items"]) == 2

    # Zweite Seite: Ordering ist stabil; dazu eine ungueltige Datei einsortiert,
    # damit die Fehlermeldung der Seite zurueckkommt.
    (folder / "zz-broken.mkv").write_bytes(b"not-media-bytes")
    total = ctl.ok("import.commit", {
        **base, "file_offset": 0, "file_limit": 1,
        "mutation_token": "gd-" + uuid.uuid4().hex,
    })
    assert total["file_total"] == 6

    # Geaenderte Ordner-Liste gegen alte listing_id -> Fehler vor Schreibvorgang.
    stale = ctl.request("import.commit", {
        **base, "file_offset": 2, "file_limit": 2, "listing_id": listing_id,
        "mutation_token": "gd-" + uuid.uuid4().hex,
    })
    assert "error" in stale, stale
    after_stale = ctl.ok("tracks.list", {"limit": 100, "offset": 0})
    assert after_stale == before_stale

    # Frische Liste mit 6 Eintraegen: Seite 2 (Offset 2, Limit 2) mit 2 Dateien,
    # Seite 3 (Offset 4) traegt eine valide Datei und die kaputte Datei.
    fresh_id = total["listing_id"]
    page2 = ctl.ok("import.commit", {
        **base, "file_offset": 2, "file_limit": 2, "listing_id": fresh_id,
        "mutation_token": "gd-" + uuid.uuid4().hex,
    })
    assert len(page2["items"]) == 2 and not page2["errors"]
    page3 = ctl.ok("import.commit", {
        **base, "file_offset": 4, "file_limit": 2, "listing_id": fresh_id,
        "mutation_token": "gd-" + uuid.uuid4().hex,
    })
    assert page3["errors"], page3
    assert any(e["basename"] == "zz-broken.mkv" for e in page3["errors"])
    assert len(page3["items"]) == 1

    # Nach dem Fehler bleibt der Bestand unveraendert (2 + 2 + 1 = 5 valide Aliase).
    tracks = ctl.ok("tracks.list", {"limit": 100, "offset": 0})
    assert len(tracks["items"]) == 5
    assert {i["assignment_id"] for i in tracks["items"]} == {
        i["assignment_id"]
        for i in first["items"] + page2["items"] + page3["items"]
    }
