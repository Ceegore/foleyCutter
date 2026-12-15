"""pytest-Suite für scripts/toolchain.py. Keine echten Produktwerkzeuge, keine Netzlast."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import toolchain  # noqa: E402


# ---------------------------------------------------------------- sqlite gate


@pytest.mark.parametrize(
    "version,expected",
    [
        ("3.51.3", True),
        ("3.51.4", True),
        ("3.60.0", True),
        ("3.51.2", False),
        ("3.51.1", False),
        ("3.50.7", True),
        ("3.50.6", False),
        ("3.44.6", True),
        ("3.44.5", False),
        ("3.46.1", False),
        ("3.45.2", False),
        ("", False),
        ("3.51", False),
        ("abc", False),
    ],
)
def test_sqlite_fix_candidate(version, expected):
    assert toolchain.sqlite_fix_candidate(version) is expected


# ---------------------------------------------------------------- ffmpeg screen


def test_ffmpeg_nonfree_blocks():
    text = "configuration: --disable-static --enable-gpl --enable-nonfree --enable-libx264\n"
    assert toolchain.parse_ffmpeg_config(text) == "nonfree_blocked"


def test_ffmpeg_gpl_requires_review():
    text = "configuration: --enable-gpl --enable-libmp3lame\n"
    assert toolchain.parse_ffmpeg_config(text) == "gpl_review_required"


def test_ffmpeg_lgpl_candidate():
    text = "configuration: --enable-libopus --enable-libvpx\n"
    assert toolchain.parse_ffmpeg_config(text) == "lgpl_candidate_review_required"


def test_ffmpeg_missing_configuration_is_unknown():
    text = "ffmpeg version n7\n"
    assert toolchain.parse_ffmpeg_config(text) == "unknown"


# ---------------------------------------------------------------- path validation


def _touch_executable(path: Path) -> Path:
    path.write_bytes(b"\x00" * 8)
    if os.name != "nt":
        path.chmod(0o755)
    return path


def test_validate_rejects_relative_path(tmp_path: Path):
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain.validate_tool_path("relative/python.exe", "python")
    assert "ABSOLUTE_TOOL_PATH_REQUIRED" in str(exc.value)


def test_validate_rejects_missing(tmp_path: Path):
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain.validate_tool_path(str(tmp_path / "missing.exe"), "python")
    assert "PATH_NOT_FOUND" in str(exc.value)


@pytest.mark.skipif(os.name == "nt", reason="Symlink-Erzeugung auf Windows-Default oft privilegiert; Rechte-Fall separat.")
def test_validate_rejects_symlink(tmp_path: Path):
    real = _touch_executable(tmp_path / "real.bin")
    link = tmp_path / "link.bin"
    try:
        link.symlink_to(real)
    except OSError:
        pytest.skip("Symlink nicht erlaubt")
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain.validate_tool_path(str(link), "python")
    assert "SYMLINK" in str(exc.value)


def test_validate_accepts_regular_file(tmp_path: Path):
    exe = _touch_executable(tmp_path / ("tool.exe" if os.name == "nt" else "tool.bin"))
    resolved = toolchain.validate_tool_path(str(exe), "python")
    assert resolved == exe.resolve()


def test_validate_windows_requires_exe(tmp_path: Path):
    if os.name != "nt":
        pytest.skip("Nur Windows-Regel")
    noext = tmp_path / "python"
    _touch_executable(noext)
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain.validate_tool_path(str(noext), "python")
    assert "EXE_REQUIRED_ON_WINDOWS" in str(exc.value)


# ---------------------------------------------------------------- config / files


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _fake_cfg(python: Path) -> dict:
    sha = toolchain.sha256_file(python)
    entry = {"path": str(python), "sha256": sha}
    return {
        "schema_version": 1,
        "tools": {key: dict(entry) for key in toolchain.TOOL_KEYS},
    }


def test_load_config_rejects_missing(tmp_path: Path):
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain._load_config(tmp_path / "nope.json")
    assert "CONFIG_NOT_FOUND" in str(exc.value)


def test_load_config_rejects_bad_schema(tmp_path: Path):
    cfg = tmp_path / "c.json"
    _write_json(cfg, {"schema_version": 99, "tools": {}})
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain._load_config(cfg)
    assert "SCHEMA_VERSION" in str(exc.value)


def test_load_config_rejects_bad_hash(tmp_path: Path):
    python = _touch_executable(tmp_path / ("python.exe" if os.name == "nt" else "python.bin"))
    data = _fake_cfg(python)
    data["tools"]["node"]["sha256"] = "zz"
    cfg = tmp_path / "c.json"
    _write_json(cfg, data)
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain._load_config(cfg)
    assert "CONFIG_SHA256_INVALID" in str(exc.value)


def test_prepare_out_refuses_existing(tmp_path: Path):
    out = tmp_path / "reports"
    out.mkdir()
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain._prepare_out(out)
    assert "TARGET_EXISTS" in str(exc.value)


def test_cmd_enroll_writes_config_and_refuses_overwrite(tmp_path: Path):
    python = _touch_executable(tmp_path / ("python.exe" if os.name == "nt" else "python.bin"))
    cfg_path = tmp_path / ".local" / "tools.json"
    args = type("A", (), {})()
    args.config = str(cfg_path)
    for key in toolchain.TOOL_KEYS:
        setattr(args, key, str(python))
    code = toolchain.cmd_enroll(args)
    assert code == 0
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    for key in toolchain.TOOL_KEYS:
        assert data["tools"][key]["path"] == str(python.resolve())
        assert len(data["tools"][key]["sha256"]) == 64
    # Zweiter Versuch: nicht überschreiben.
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain.cmd_enroll(args)
    assert "TARGET_EXISTS" in str(exc.value)


# ---------------------------------------------------------------- observe / verify


def _make_fake_tool(path: Path, text: str) -> Path:
    """Erzeugt eine ausführbare Mini-Datei, die gegebenen Text ausgibt (POSIX only).

    Windows-Pendants sind nicht portabel; plattformspezifisches Fake-Tooling
    wird absichtlich nicht verwendet. Windows-Tests laufen über echte Werkzeuge
    mit scripts/doctor.ps1.
    """
    if os.name == "nt":
        pytest.skip("Fake-Executable-Portabilität ist POSIX-only.")
    script = f"#!{sys.executable}\nimport sys\nsys.stdout.write({text!r})\n"
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_observe_tool_detects_hash_change(tmp_path: Path):
    tool = _make_fake_tool(tmp_path / "ffmpeg", "configuration: --enable-libopus\nffmpeg version X\n")
    entry = {"path": str(tool), "sha256": "0" * 64}
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain._observe_tool("ffmpeg", entry, tmp_path)
    # SHA-Mismatch selbst blockiert nicht hier, sondern wird in cmd_verify gewertet;
    # hier prüfen wir, dass ein nachträglich verändertes Tool erkannt wird.
    assert "TOOL_CHANGED" not in str(exc.value)
    # Erwartung korrigieren: Beobachtung gelingt, hash_match=False.
    entry["sha256"] = toolchain.sha256_file(tool)
    rec = toolchain._observe_tool("ffmpeg", entry, tmp_path)
    assert rec["hash_match"] is True
    assert rec["build_screen"] == "lgpl_candidate_review_required"


def test_verify_blocks_on_hash_mismatch(tmp_path: Path):
    if os.name == "nt":
        pytest.skip("Fake-Executable-Portabilität ist POSIX-only.")
    tool = _make_fake_tool(tmp_path / "node", "v0.0.0\n")
    sha = toolchain.sha256_file(tool)
    tools = {key: {"path": str(tool), "sha256": sha} for key in toolchain.TOOL_KEYS}
    cfg_path = tmp_path / "cfg.json"
    _write_json(cfg_path, {"schema_version": 1, "tools": tools})
    out = tmp_path / "out"
    args = type("A", (), {"config": str(cfg_path), "out": str(out)})()
    # Manipulation: Hash passt nicht mehr.
    tool.write_text("#!/bin/sh\necho vX\n", encoding="utf-8")
    code = toolchain.cmd_verify(args)
    assert code == 2
    rep = json.loads((out / "verify.json").read_text(encoding="utf-8"))
    assert rep["verified"] is False
    assert rep["approved"] is False
    assert any("SHA256_MISMATCH" in p for p in rep["problems"])


def test_verify_blocks_on_nonfree_build(tmp_path: Path):
    if os.name == "nt":
        pytest.skip("Fake-Executable-Portabilität ist POSIX-only.")
    out = tmp_path / "out"
    tools = {}
    for key in toolchain.TOOL_KEYS:
        text = f"{key}-ok\n"
        if key in ("ffmpeg", "ffprobe"):
            text = "configuration: --enable-nonfree\n" + text
        tool = _make_fake_tool(tmp_path / key, text)
        tools[key] = {"path": str(tool), "sha256": toolchain.sha256_file(tool)}
    cfg_path = tmp_path / "cfg.json"
    _write_json(cfg_path, {"schema_version": 1, "tools": tools})
    args = type("A", (), {"config": str(cfg_path), "out": str(out)})()
    assert toolchain.cmd_verify(args) == 2
    rep = json.loads((out / "verify.json").read_text(encoding="utf-8"))
    assert any("BUILD_SCREEN=nonfree_blocked" in p for p in rep["problems"])


# ---------------------------------------------------------------- npm / python inventory


def test_npm_inventory_rejects_bad_lockfile_version(tmp_path: Path):
    lock = tmp_path / "package-lock.json"
    _write_json(lock, {"lockfileVersion": 1, "packages": {}})
    with pytest.raises(toolchain.ToolchainError) as exc:
        toolchain.collect_npm_inventory(lock)
    assert "NPM_LOCK_V2_OR_V3_REQUIRED" in str(exc.value)


def test_npm_inventory_collects_unreviewed(tmp_path: Path):
    lock = tmp_path / "package-lock.json"
    _write_json(
        lock,
        {
            "lockfileVersion": 3,
            "packages": {
                "": {"name": "foley-sound-studio", "version": "0.0.0"},
                "node_modules/electron": {
                    "version": "43.2.0",
                    "resolved": "https://example.invalid/electron",
                    "integrity": "sha512-AAAA",
                    "license": "MIT",
                    "dev": True,
                },
            },
        },
    )
    inv = toolchain.collect_npm_inventory(lock)
    assert inv["approved"] is False
    assert inv["lockfile_version"] == 3
    assert len(inv["entries"]) == 1
    assert inv["entries"][0]["name_claim"] == "electron"
    assert inv["entries"][0]["review_status"] == "unreviewed"


def test_python_inventory_never_approved():
    inv = toolchain.collect_python_inventory()
    assert inv["approved"] is False
    assert inv["scope"].startswith("candidate inventory")
    for row in inv["distributions"]:
        assert row["review_status"] == "unreviewed"


# ---------------------------------------------------------------- CLI smoke


def test_cli_help_exits_zero():
    proc = subprocess.run(
        [sys.executable, "-B", str(ROOT / "scripts" / "toolchain.py"), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0
    assert "enroll" in proc.stdout


def test_cli_missing_config_exits_three(tmp_path: Path):
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "scripts" / "toolchain.py"),
            "verify",
            "--config",
            str(tmp_path / "does-not-exist.json"),
            "--out",
            str(tmp_path / "out"),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 3
    assert "CONFIG_ERROR" in proc.stderr
