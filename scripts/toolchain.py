"""P0a toolchain enrollment, verification and evidence recording.

Explicitly approved absolute tool paths only. This module installs nothing,
downloads nothing and does not approve licenses. All observations are
recorded locally and reported as candidates.

Usage (from repo root, explicit interpreter):
    python scripts/toolchain.py enroll --config .local/tools.json \
        --python "C:/.../python.exe" --node "C:/.../node.exe" \
        --ffmpeg "C:/.../ffmpeg.exe" --ffprobe "C:/.../ffprobe.exe" \
        --electron "C:/.../electron.exe"
    python scripts/toolchain.py verify --config .local/tools.json \
        --out .local/reports/<new-dir>
    python scripts/toolchain.py report --config .local/tools.json \
        --out .local/reports/<new-dir> [--npm-lock package-lock.json]

Exit codes:
    0  observations complete / enrollment written / verification passed
    2  verification failed (hash change, missing tool, SQLite/FFmpeg gate)
    3  configuration or input error (non-absolute path, existing target,
       invalid inputs, unsupported platform condition)
    4  unexpected internal error
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as md
import json
import os
import platform
from pathlib import Path
import re
import sqlite3
import struct
import subprocess
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / ".local" / "tools.json"
CONFIG_SCHEMA_VERSION = 1
TOOL_KEYS = ("python", "node", "ffmpeg", "ffprobe", "electron")
VERSION_ARGS: dict[str, tuple[str, ...]] = {
    "python": ("-c", "import sys,sqlite3;print('python',sys.version.split()[0]);print('sqlite',sqlite3.sqlite_version)"),
    "node": ("--version",),
    "ffmpeg": ("-version",),
    "ffprobe": ("-version",),
    "electron": ("--version",),
}
TOOL_TIMEOUT_SECONDS = 20
TOOL_LOG_LIMIT_BYTES = 1 << 20
NPM_LOCK_LIMIT_BYTES = 32 * (1 << 20)


class ToolchainError(Exception):
    """Raised for validated configuration/input problems (exit code 3)."""


class VerifyFailure(Exception):
    """Raised for verification gate failures (exit code 2)."""


# ---------------------------------------------------------------- hashing


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- paths


def validate_tool_path(value: str, key: str) -> Path:
    """Reject non-absolute, symlinked or non-regular paths. Windows: .exe only."""
    if not isinstance(value, str) or not value:
        raise ToolchainError(f"{key}: ABSOLUTE_TOOL_PATH_REQUIRED")
    p = Path(value)
    if not p.is_absolute():
        raise ToolchainError(f"{key}: ABSOLUTE_TOOL_PATH_REQUIRED")
    try:
        resolved = p.resolve(strict=True)
    except OSError as exc:
        raise ToolchainError(f"{key}: PATH_NOT_FOUND ({exc.__class__.__name__})") from exc
    if resolved != p and not _same_file(p, resolved):
        # Different path after resolution: probably a symlink/reparse; reject.
        if p.is_symlink():
            raise ToolchainError(f"{key}: SYMLINK_NOT_SUPPORTED")
    if resolved.is_symlink():
        raise ToolchainError(f"{key}: SYMLINK_NOT_SUPPORTED")
    if not resolved.is_file():
        raise ToolchainError(f"{key}: EXECUTABLE_REQUIRED")
    if os.name == "nt" and resolved.suffix.lower() != ".exe":
        raise ToolchainError(f"{key}: EXE_REQUIRED_ON_WINDOWS")
    if os.name == "nt":
        attrs = getattr(resolved.stat(), "st_file_attributes", 0)
        if attrs & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
            raise ToolchainError(f"{key}: REPARSE_POINT_NOT_SUPPORTED")
    return resolved


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# ---------------------------------------------------------------- run


def run_tool(path: Path, args: tuple[str, ...], out_dir: Path, name: str) -> tuple[int, str]:
    log_path = out_dir / f"{name}.log"
    if log_path.exists():
        raise ToolchainError(f"{name}: LOG_ALREADY_EXISTS ({log_path})")
    with log_path.open("xb") as fh:
        result = subprocess.run(
            [str(path), *args],
            cwd=str(out_dir),
            stdin=subprocess.DEVNULL,
            stdout=fh,
            stderr=subprocess.STDOUT,
            timeout=TOOL_TIMEOUT_SECONDS,
            check=False,
            shell=False,
        )
    size = log_path.stat().st_size
    if size > TOOL_LOG_LIMIT_BYTES:
        raise ToolchainError(f"{name}: LOG_LIMIT_EXCEEDED")
    text = log_path.read_text(encoding="utf-8", errors="replace")
    return result.returncode, text


# ---------------------------------------------------------------- sqlite gate


def sqlite_fix_candidate(version: str) -> bool:
    """Version-screen only; not proof of a patched/current build."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version or ""):
        return False
    major, minor, patch = (int(x) for x in version.split("."))
    if (major, minor, patch) >= (3, 51, 3):
        return True
    if (major, minor) == (3, 50) and patch >= 7:
        return True
    if (major, minor) == (3, 44) and patch >= 6:
        return True
    return False


def _loaded_sqlite_version() -> tuple[str, str]:
    with sqlite3.connect(":memory:") as con:
        source_id = con.execute("select sqlite_source_id()").fetchone()[0]
    return sqlite3.sqlite_version, source_id


# ---------------------------------------------------------------- ffmpeg


def parse_ffmpeg_config(text: str) -> str:
    conf_line = next(
        (line for line in text.splitlines() if line.strip().startswith("configuration:")),
        None,
    )
    if conf_line is None:
        return "unknown"
    flags = set(re.findall(r"(?<!\S)--[\w-]+(?=\s|$)", conf_line))
    if "--enable-nonfree" in flags:
        return "nonfree_blocked"
    if "--enable-gpl" in flags:
        return "gpl_review_required"
    return "lgpl_candidate_review_required"


# ---------------------------------------------------------------- config


def _load_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ToolchainError(f"CONFIG_NOT_FOUND: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolchainError(f"CONFIG_UNREADABLE: {exc.__class__.__name__}") from exc
    if not isinstance(data, dict):
        raise ToolchainError("CONFIG_NOT_OBJECT")
    if data.get("schema_version") != CONFIG_SCHEMA_VERSION:
        raise ToolchainError("CONFIG_SCHEMA_VERSION_MISMATCH")
    tools = data.get("tools")
    if not isinstance(tools, dict):
        raise ToolchainError("CONFIG_TOOLS_MISSING")
    for key in TOOL_KEYS:
        entry = tools.get(key)
        if not isinstance(entry, dict):
            raise ToolchainError(f"CONFIG_TOOL_MISSING: {key}")
        if not isinstance(entry.get("path"), str) or not entry["path"]:
            raise ToolchainError(f"CONFIG_PATH_INVALID: {key}")
        if not isinstance(entry.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise ToolchainError(f"CONFIG_SHA256_INVALID: {key}")
    return data


def _write_json_exclusive(path: Path, data: Any) -> None:
    if path.exists():
        raise ToolchainError(f"TARGET_EXISTS: {path}")
    with path.open("xb") as fh:
        fh.write((json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def _prepare_out(out: Path) -> Path:
    if out.exists():
        raise ToolchainError(f"TARGET_EXISTS: {out}")
    out.mkdir(parents=True)
    return out


# ---------------------------------------------------------------- commands


def cmd_enroll(args: argparse.Namespace) -> int:
    config_path = Path(args.config)
    if config_path.exists():
        raise ToolchainError(f"TARGET_EXISTS: {config_path}")
    config_path.parent.mkdir(parents=True, exist_ok=True)
    tools: dict[str, dict[str, str]] = {}
    for key in TOOL_KEYS:
        raw = getattr(args, key)
        resolved = validate_tool_path(raw, key)
        tools[key] = {"path": str(resolved), "sha256": sha256_file(resolved)}
    sqlite_version, source_id = _loaded_sqlite_version()
    python_path = Path(tools["python"]["path"])
    payload = {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python_bits": struct.calcsize("P") * 8,
        },
        "enrolled_with_python": {
            "executable": str(Path(sys.executable).resolve()),
            "version": platform.python_version(),
            "sqlite_version": sqlite_version,
            "sqlite_source_id": source_id,
        },
        "tools": tools,
    }
    # Sanity: python tool must be an executable we just hashed above.
    if not python_path.is_file():
        raise ToolchainError("PYTHON_TOOL_MISSING")
    _write_json_exclusive(config_path, payload)
    print(json.dumps({"enrolled": str(config_path), "tools": sorted(tools)}))
    return 0


def _observe_tool(
    key: str, entry: dict[str, Any], out_dir: Path
) -> dict[str, Any]:
    resolved = validate_tool_path(entry["path"], key)
    expected_sha = entry["sha256"]
    before_sha = sha256_file(resolved)
    record: dict[str, Any] = {
        "path": str(resolved),
        "expected_sha256": expected_sha,
        "observed_sha256": before_sha,
        "hash_match": before_sha == expected_sha,
    }
    code, text = run_tool(resolved, VERSION_ARGS[key], out_dir, key)
    record["exit_code"] = code
    first_line = text.splitlines()[0] if text else ""
    record["version_line"] = first_line
    if key in ("ffmpeg", "ffprobe"):
        buildcon = run_tool(resolved, ("-buildconf",), out_dir, f"{key}.buildconf")
        record["buildconf_exit_code"] = buildcon[0]
        record["build_screen"] = parse_ffmpeg_config(text)
        lic = run_tool(resolved, ("-L",), out_dir, f"{key}.license")
        record["license_exit_code"] = lic[0]
        record["license_text_head"] = "\n".join(lic[1].splitlines()[:40])
    after_sha = sha256_file(resolved)
    if after_sha != before_sha:
        raise ToolchainError(f"{key}: TOOL_CHANGED_DURING_PROBE")
    return record


def cmd_verify(args: argparse.Namespace) -> int:
    config_path = Path(args.config)
    cfg = _load_config(config_path)
    out_dir = _prepare_out(Path(args.out))
    problems: list[str] = []
    tools_obs: dict[str, Any] = {}
    for key in TOOL_KEYS:
        entry = cfg["tools"][key]
        try:
            obs = _observe_tool(key, entry, out_dir)
        except ToolchainError:
            raise
        except (OSError, subprocess.SubprocessError) as exc:
            obs = {
                "path": entry["path"],
                "expected_sha256": entry["sha256"],
                "error": f"{exc.__class__.__name__}: {exc}",
                "hash_match": False,
            }
        tools_obs[key] = obs
        if obs.get("exit_code", 1) != 0:
            problems.append(f"{key}: VERSION_PROBE_FAILED")
        if not obs.get("hash_match", False):
            problems.append(f"{key}: SHA256_MISMATCH")
        if key in ("ffmpeg", "ffprobe") and obs.get("build_screen") in (
            "nonfree_blocked",
            "unknown",
        ):
            problems.append(f"{key}: BUILD_SCREEN={obs.get('build_screen')}")
    sqlite_version, source_id = _loaded_sqlite_version()
    sqlite_ok = sqlite_fix_candidate(sqlite_version)
    if not sqlite_ok:
        problems.append(f"SQLITE_WAL_FIX_NOT_EVIDENCED (version={sqlite_version})")
    windows_x64 = (
        platform.system() == "Windows"
        and platform.machine().lower() in ("amd64", "x86_64")
        and struct.calcsize("P") == 8
    )
    if not windows_x64:
        problems.append("WINDOWS_X64_NOT_OBSERVED")
    if sys.version_info < (3, 12):
        problems.append("PYTHON_TOO_OLD")
    report = {
        "scope": "local observations only; no license or release approval",
        "schema_version": CONFIG_SCHEMA_VERSION,
        "platform": platform.platform(),
        "windows_x64": windows_x64,
        "python": {
            "executable": str(Path(sys.executable).resolve()),
            "version": platform.python_version(),
        },
        "sqlite": {
            "version": sqlite_version,
            "source_id": source_id,
            "wal_fix_version_candidate": sqlite_ok,
        },
        "tools": tools_obs,
        "problems": problems,
        "verified": not problems,
        "approved": False,
    }
    _write_json_exclusive(out_dir / "verify.json", report)
    print(
        json.dumps(
            {"verified": report["verified"], "problems": problems, "report": str(out_dir / "verify.json")}
        )
    )
    return 0 if not problems else 2


# ---------------------------------------------------------------- inventory


def collect_python_inventory() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for dist in md.distributions():
        meta = dist.metadata
        name = meta.get("Name") or ""
        rows.append(
            {
                "name": name,
                "version": dist.version,
                "license_expression_claim": meta.get("License-Expression"),
                "license_classifiers": [
                    v for v in (meta.get_all("Classifier") or []) if v.startswith("License ::")
                ],
                "requires": list(dist.requires or []),
                "review_status": "unreviewed",
            }
        )
    rows.sort(key=lambda r: ((r["name"] or "").lower(), r["version"] or ""))
    return {
        "scope": "candidate inventory only; no SPDX assertion or distribution approval",
        "python_executable": sys.executable,
        "python_version": platform.python_version(),
        "distributions": rows,
        "approved": False,
    }


def collect_npm_inventory(lock_path: Path) -> dict[str, Any]:
    if not lock_path.is_file():
        raise ToolchainError(f"NPM_LOCK_NOT_FOUND: {lock_path}")
    size = lock_path.stat().st_size
    if size > NPM_LOCK_LIMIT_BYTES:
        raise ToolchainError("NPM_LOCK_LIMIT_EXCEEDED")
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ToolchainError(f"NPM_LOCK_UNREADABLE: {exc.__class__.__name__}") from exc
    if (
        not isinstance(lock, dict)
        or lock.get("lockfileVersion") not in (2, 3)
        or not isinstance(lock.get("packages"), dict)
    ):
        raise ToolchainError("NPM_LOCK_V2_OR_V3_REQUIRED")
    packages = lock["packages"]
    rows: list[dict[str, Any]] = []
    for path_key, entry in sorted(packages.items()):
        if path_key == "":
            continue
        if not isinstance(entry, dict):
            raise ToolchainError("NPM_ENTRY_INVALID")
        rows.append(
            {
                "lock_path": path_key,
                "name_claim": entry.get("name") or path_key.rsplit("node_modules/", 1)[-1],
                "version": entry.get("version"),
                "resolved": entry.get("resolved"),
                "integrity": entry.get("integrity"),
                "license_claim": entry.get("license"),
                "dev": bool(entry.get("dev", False)),
                "optional": bool(entry.get("optional", False)),
                "link": bool(entry.get("link", False)),
                "review_status": "unreviewed",
            }
        )
    return {
        "scope": "candidate inventory only; no SPDX assertion or distribution approval",
        "lock_path": str(lock_path),
        "lock_sha256": sha256_file(lock_path),
        "lockfile_version": lock.get("lockfileVersion"),
        "entries": rows,
        "approved": False,
    }


def cmd_report(args: argparse.Namespace) -> int:
    config_path = Path(args.config)
    cfg = _load_config(config_path)
    out_dir = _prepare_out(Path(args.out))
    tools_obs: dict[str, Any] = {}
    for key in TOOL_KEYS:
        tools_obs[key] = _observe_tool(key, cfg["tools"][key], out_dir)
    sqlite_version, source_id = _loaded_sqlite_version()
    report = {
        "scope": "local observations only; no license or release approval",
        "schema_version": CONFIG_SCHEMA_VERSION,
        "platform": platform.platform(),
        "python": {
            "executable": str(Path(sys.executable).resolve()),
            "version": platform.python_version(),
        },
        "sqlite": {
            "version": sqlite_version,
            "source_id": source_id,
            "wal_fix_version_candidate": sqlite_fix_candidate(sqlite_version),
        },
        "tools": tools_obs,
        "approved": False,
    }
    _write_json_exclusive(out_dir / "doctor.json", report)
    _write_json_exclusive(out_dir / "python_inventory.json", collect_python_inventory())
    npm_lock = args.npm_lock
    npm_status = "skipped_no_lock"
    if npm_lock is not None:
        try:
            inv = collect_npm_inventory(Path(npm_lock))
        except ToolchainError:
            raise
        _write_json_exclusive(out_dir / "npm_inventory.json", inv)
        npm_status = "collected"
    print(
        json.dumps(
            {
                "report": str(out_dir / "doctor.json"),
                "python_inventory": str(out_dir / "python_inventory.json"),
                "npm_inventory": npm_status,
                "approved": False,
            }
        )
    )
    return 0


# ---------------------------------------------------------------- entry


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="command", required=True)

    enroll = sub.add_parser("enroll", help="Erzeuge .local/tools.json (Kandidat).")
    enroll.add_argument("--config", default=str(DEFAULT_CONFIG))
    for key in TOOL_KEYS:
        enroll.add_argument(f"--{key}", required=True, help=f"Absoluter Pfad zu {key}")
    enroll.set_defaults(func=cmd_enroll)

    verify = sub.add_parser("verify", help="Prüfe Enrollment gegen Realität.")
    verify.add_argument("--config", default=str(DEFAULT_CONFIG))
    verify.add_argument("--out", required=True)
    verify.set_defaults(func=cmd_verify)

    report = sub.add_parser("report", help="Schreibe Belege (doctor + inventories).")
    report.add_argument("--config", default=str(DEFAULT_CONFIG))
    report.add_argument("--out", required=True)
    report.add_argument("--npm-lock", default=None)
    report.set_defaults(func=cmd_report)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ToolchainError as exc:
        print(f"CONFIG_ERROR: {exc}", file=sys.stderr)
        return 3
    except VerifyFailure as exc:  # reserved for future gates
        print(f"VERIFY_ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("ABORTED", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 -- report as internal error, fail closed
        print(f"INTERNAL_ERROR: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
