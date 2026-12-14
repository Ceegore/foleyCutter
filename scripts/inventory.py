"""P0b/P11a Lizenz- und Artefaktinventar (lokal, offline, ohne Freigaben).

Liest ausschliesslich lokale Quellen:
  - package.json / package-lock.json (Lock v2/v3) + installierter node_modules
  - .venv-Distributionen (importlib.metadata) inkl. license_files
  - .local/tools.json (absolute Toolpfade, SHA-256) fuer python/node/ffmpeg/ffprobe/electron
  - tatsaechliche FFmpeg-Ausgaben (-version, -buildconf, -L)

Erzeugt versionierte Artefakte ohne Benutzerpfade:
  third_party/inventory.json
  third_party/sbom.cdx.json
  third_party/NOTICES.txt
  third_party/NOTICES_LICENSE_INDEX.json

Alles ist "unreviewed". Keine Freigabe, keine SPDX-Behauptung, kein Netzwerk.
Exitcodes: 0 ok, 2 unerwarteter Zustand, 3 Eingabefehler, 4 interner Fehler.

Aufruf (Windows):
    .venv/Scripts/python scripts/inventory.py
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as md
import json
import os
import platform
import re
import sqlite3
import struct
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Iterable

REPO_ROOT = Path(__file__).resolve().parents[1]

TOOL_KEYS = ("python", "node", "ffmpeg", "ffprobe", "electron")
LOCK_LIMIT_BYTES = 32 * (1 << 20)
NOTICE_TEXT_LIMIT = 24 * 1024  # pro Lizenzdatei gekappt
TOOL_TIMEOUT_SECONDS = 20
TOOL_LOG_LIMIT_BYTES = 1 << 20
MAX_LICENSE_FILES_PER_DIST = 12
MAX_NATIVE_HASH_BYTES = 512 * (1 << 20)

OUT_DIR = REPO_ROOT / "third_party"
INVENTORY_PATH = OUT_DIR / "inventory.json"
SBOM_PATH = OUT_DIR / "sbom.cdx.json"
NOTICES_PATH = OUT_DIR / "NOTICES.txt"
INDEX_PATH = OUT_DIR / "NOTICES_LICENSE_INDEX.json"

FFMPEG_LICENSE_FLAGS = (
    ("--enable-nonfree", "nonfree_blocked"),
    ("--enable-gpl", "gpl_review_required"),
    ("--enable-version3", "version3_review_required"),
)


class InputError(Exception):
    """Validated input problem (exit 3)."""


# --------------------------------------------------------------- helpers


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def normalise_path(p: Path | str) -> str:
    """Projekt-relativ wo moeglich, sonst nur der Dateiname."""
    try:
        rel = Path(p).resolve().relative_to(REPO_ROOT)
        return rel.as_posix()
    except (ValueError, OSError):
        return f"<external>/{Path(str(p)).name}"


def redact_home(text: str) -> str:
    home = str(Path.home())
    if home and home in text:
        return text.replace(home, "<HOME>")
    return text


def bounded_text(path: Path, limit: int = NOTICE_TEXT_LIMIT) -> tuple[str, bool]:
    data = path.read_bytes()
    truncated = len(data) > limit
    snippet = data[:limit].decode("utf-8", errors="replace")
    return redact_home(snippet), truncated


def run_tool(name: str, path: Path, args: tuple[str, ...]) -> tuple[int, str]:
    proc = subprocess.run(
        [str(path), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        shell=False,
        timeout=TOOL_TIMEOUT_SECONDS,
        check=False,
    )
    text = proc.stdout[:TOOL_LOG_LIMIT_BYTES].decode("utf-8", errors="replace")
    return proc.returncode, text


def load_json(path: Path, limit: int = LOCK_LIMIT_BYTES) -> Any:
    if not path.is_file():
        raise InputError(f"FILE_NOT_FOUND: {path.name}")
    if path.stat().st_size > limit:
        raise InputError(f"FILE_TOO_LARGE: {path.name}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"JSON_INVALID({path.name}): {exc.__class__.__name__}") from exc


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------- tools.json


def load_tools(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        raise InputError(f"TOOLS_CONFIG_NOT_FOUND: {path.name}")
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("tools"), dict):
        raise InputError("TOOLS_CONFIG_INVALID")
    out: dict[str, dict[str, Any]] = {}
    for key in TOOL_KEYS:
        entry = data["tools"].get(key)
        if not isinstance(entry, dict):
            raise InputError(f"TOOLS_CONFIG_TOOL_MISSING: {key}")
        p = entry.get("path")
        h = entry.get("sha256")
        if not isinstance(p, str) or not Path(p).is_absolute():
            raise InputError(f"TOOLS_CONFIG_PATH_NOT_ABSOLUTE: {key}")
        if not isinstance(h, str) or not re.fullmatch(r"[0-9a-f]{64}", h):
            raise InputError(f"TOOLS_CONFIG_SHA256_INVALID: {key}")
        out[key] = {"path": Path(p), "declared_sha256": h}
    return out


def parse_ffmpeg(flags_conf_text: str) -> dict[str, str]:
    conf_line = next(
        (ln for ln in flags_conf_text.splitlines() if ln.strip().startswith("configuration:")),
        "",
    )
    flags = set(re.findall(r"(?<!\S)--[\w-]+(?=\s|$)", conf_line))
    screen = "lgpl_candidate_review_required"
    for needle, label in FFMPEG_LICENSE_FLAGS:
        if needle in flags:
            screen = label
            break
    if not conf_line:
        screen = "unknown"
    return {"build_config_flags": sorted(flags), "build_screen": screen}


# --------------------------------------------------------------- python runtime


def python_runtime_info(python_exe: Path | None) -> dict[str, Any]:
    exe = Path(python_exe) if python_exe else Path(sys.executable)
    info: dict[str, Any] = {
        "executable_name": exe.name,
        "version": platform.python_version(),
        "implementation": platform.python_implementation(),
        "architecture_bits": struct.calcsize("P") * 8,
        "sqlite_version": sqlite3.sqlite_version,
        "sqlite_source_id": None,
        "binary_sha256": None,
        "review_status": "unreviewed",
    }
    try:
        with sqlite3.connect(":memory:") as con:
            info["sqlite_source_id"] = con.execute("select sqlite_source_id()").fetchone()[0]
    except sqlite3.Error:
        pass
    try:
        if exe.is_file() and exe.stat().st_size <= MAX_NATIVE_HASH_BYTES:
            info["binary_sha256"] = sha256_file(exe)
    except OSError:
        pass
    return info


# --------------------------------------------------------------- node


def read_lock(lock_path: Path) -> dict[str, Any]:
    data = load_json(lock_path)
    if not isinstance(data, dict) or data.get("lockfileVersion") not in (2, 3):
        raise InputError("NPM_LOCK_V2_OR_V3_REQUIRED")
    if not isinstance(data.get("packages"), dict):
        raise InputError("NPM_LOCK_PACKAGES_MISSING")
    return data


def npm_entries(lock: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    packages = lock["packages"]
    rows: list[dict[str, Any]] = []
    nm_root = root / "node_modules"
    for lock_path_key, entry in sorted(packages.items()):
        if lock_path_key == "":
            continue
        if not isinstance(entry, dict):
            raise InputError("NPM_ENTRY_INVALID")
        if entry.get("link"):
            continue
        name = entry.get("name") or lock_path_key.rsplit("node_modules/", 1)[-1]
        installed_dir = root / lock_path_key
        installed = installed_dir.is_dir()
        license_claims: list[str] = []
        license_files: list[dict[str, Any]] = []
        pkg_json_license = None
        if installed:
            pkg_json_path = installed_dir / "package.json"
            if pkg_json_path.is_file():
                try:
                    pkg_meta = json.loads(pkg_json_path.read_text(encoding="utf-8"))
                    lic = pkg_meta.get("license")
                    if isinstance(lic, str):
                        pkg_json_license = lic
                    elif isinstance(lic, dict) and isinstance(lic.get("type"), str):
                        pkg_json_license = lic["type"]
                except (OSError, json.JSONDecodeError):
                    pkg_json_license = None
            for child in sorted(installed_dir.iterdir()):
                lname = child.name.lower()
                if child.is_file() and (
                    re.match(r"^(license|licence|notice|copying)", lname)
                    or lname in ("license", "licence")
                ):
                    if len(license_files) >= MAX_LICENSE_FILES_PER_DIST:
                        break
                    rel = normalise_path(child)
                    license_files.append(
                        {
                            "path": rel,
                            "sha256": sha256_file(child),
                            "size": child.stat().st_size,
                        }
                    )
        for claim in (entry.get("license"), pkg_json_license):
            if isinstance(claim, str) and claim not in license_claims:
                license_claims.append(claim)
        rows.append(
            {
                "lock_path": lock_path_key,
                "name_claim": name,
                "version": entry.get("version"),
                "resolved": entry.get("resolved"),
                "integrity": entry.get("integrity"),
                "license_claim": "; ".join(license_claims) if license_claims else None,
                "dev": bool(entry.get("dev", False)),
                "optional": bool(entry.get("optional", False)),
                "installed": installed,
                "license_files": license_files,
                "usage": "dev" if entry.get("dev", False) else ("runtime" if lock_path_key.startswith("node_modules/") else "transitive"),
                "review_status": "unreviewed",
                "redistribution_obligations": "unknown_pending_review",
            }
        )
    return rows


def node_runtime_info(node_path: Path | None) -> dict[str, Any]:
    info: dict[str, Any] = {
        "executable_name": node_path.name if node_path else None,
        "binary_sha256": None,
        "version_line": None,
        "review_status": "unreviewed",
        "notes": "build-time Node LTS; not the application runtime (Electron ships its own).",
    }
    if node_path and node_path.is_file():
        try:
            info["binary_sha256"] = sha256_file(node_path)
        except OSError:
            pass
        try:
            code, text = run_tool("node", node_path, ("--version",))
            if code == 0:
                info["version_line"] = text.strip().splitlines()[0] if text.strip() else None
        except (OSError, subprocess.SubprocessError):
            pass
    return info


def electron_binary_info(electron_path: Path | None, expected_sha: str | None) -> dict[str, Any]:
    base: dict[str, Any] = {
        "executable_name": electron_path.name if electron_path else None,
        "binary_sha256": None,
        "declared_sha256": expected_sha,
        "hash_match": None,
        "version_line": None,
        "chromium_version_claim": None,
        "node_version_claim": None,
        "review_status": "unreviewed",
        "notes": "Electron bundles Chromium, Node, V8 noticies; distribution notices not yet assembled.",
    }
    if not electron_path or not electron_path.is_file():
        return base
    try:
        base["binary_sha256"] = sha256_file(electron_path)
        base["hash_match"] = bool(expected_sha) and base["binary_sha256"] == expected_sha
    except OSError:
        pass
    try:
        code, version_text = run_tool("electron", electron_path, ("--version",))
        if code == 0 and version_text.strip():
            base["version_line"] = version_text.strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        code, node_text = run_tool(
            "electron-node", electron_path, ("-e", "console.log(process.versions.node)", "true")
        )
        if code == 0 and node_text.strip():
            base["node_version_claim"] = node_text.strip().splitlines()[-1]
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        code, chrome_text = run_tool(
            "electron-chrome",
            electron_path,
            ("-e", "console.log(process.versions.chrome)", "true"),
        )
        if code == 0 and chrome_text.strip():
            base["chromium_version_claim"] = chrome_text.strip().splitlines()[-1]
    except (OSError, subprocess.SubprocessError):
        pass
    return base


# --------------------------------------------------------------- python venv


def python_distributions() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    skip_roots = {Path.home()}
    for dist in md.distributions():
        meta = dist.metadata
        name = meta.get("Name") or ""
        classifiers = [v for v in (meta.get_all("Classifier") or []) if v.startswith("License ::")]
        license_files: list[dict[str, Any]] = []
        for f in dist.files or ():
            fname = f.name.lower()
            if not re.match(r"^(license|licence|notice|copying)([._-]|$)", fname):
                continue
            p = Path(dist.locate_file(f))
            if not p.is_file():
                continue
            if len(license_files) >= MAX_LICENSE_FILES_PER_DIST:
                break
            rel = normalise_path(p)
            if rel.startswith(".."):
                continue
            license_files.append(
                {
                    "path": rel,
                    "sha256": sha256_file(p),
                    "size": p.stat().st_size,
                }
            )
        rows.append(
            {
                "name": name,
                "version": dist.version,
                "license_expression_claim": meta.get("License-Expression"),
                "license_classifiers": classifiers,
                "requires": list(dist.requires or []),
                "license_files": license_files,
                "usage": "runtime",
                "review_status": "unreviewed",
                "redistribution_obligations": "unknown_pending_review",
            }
        )
    rows.sort(key=lambda r: ((r["name"] or "").lower(), r["version"] or ""))
    return rows


# --------------------------------------------------------------- ffmpeg


def ffmpeg_info(key: str, path: Path | None, expected_sha: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "executable_name": path.name if path else f"{key}.exe",
        "binary_sha256": None,
        "declared_sha256": expected_sha,
        "hash_match": None,
        "version_line": None,
        "configuration_line": None,
        "build_config_flags": [],
        "build_screen": "unknown",
        "license_text_sha256": None,
        "license_text_head": None,
        "review_status": "unreviewed",
        "notes": "LGPL/GPL build status is contract-bound; --enable-nonfree strictly blocked. "
        "Codec patent licensing is separate from open-source license terms.",
    }
    if not path or not path.is_file():
        return out
    try:
        out["binary_sha256"] = sha256_file(path)
        out["hash_match"] = bool(expected_sha) and out["binary_sha256"] == expected_sha
    except OSError:
        pass
    try:
        code, text = run_tool(key, path, ("-version",))
        if code == 0 and text:
            out["version_line"] = text.splitlines()[0]
        code, conf_text = run_tool(f"{key}-buildconf", path, ("-buildconf",))
        if code == 0:
            conf_line = next(
                (ln for ln in conf_text.splitlines() if ln.strip().startswith("configuration:")),
                None,
            )
            out["configuration_line"] = conf_line
            screen = parse_ffmpeg(conf_text)
            out["build_config_flags"] = screen["build_config_flags"]
            out["build_screen"] = screen["build_screen"]
        code, lic_text = run_tool(f"{key}-license", path, ("-L",))
        if code == 0 and lic_text:
            h = hashlib.sha256(lic_text.encode("utf-8")).hexdigest()
            out["license_text_sha256"] = h
            head = redact_home("\n".join(lic_text.splitlines()[:40]))
            out["license_text_head"] = head
    except (OSError, subprocess.SubprocessError):
        pass
    return out


# --------------------------------------------------------------- aggregate


def build_inventory(
    root: Path,
    tools_cfg: dict[str, dict[str, Any]],
    npm_rows: list[dict[str, Any]],
    npm_lock_sha: str | None,
    npm_lock_version: int | None,
    py_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    python_exe = tools_cfg.get("python", {}).get("path")
    node_exe = tools_cfg.get("node", {}).get("path")
    ffmpeg_exe = tools_cfg.get("ffmpeg", {}).get("path")
    ffprobe_exe = tools_cfg.get("ffprobe", {}).get("path")
    electron_exe = tools_cfg.get("electron", {}).get("path")

    ffmpeg_decl = tools_cfg.get("ffmpeg", {}).get("declared_sha256")
    ffprobe_decl = tools_cfg.get("ffprobe", {}).get("declared_sha256")
    electron_decl = tools_cfg.get("electron", {}).get("declared_sha256")

    return {
        "schema_version": 1,
        "scope": "P0b/P11a candidate inventory. No SPDX assertion, no license approval, no release permission.",
        "generated_by": "scripts/inventory.py",
        "platform": {
            "system": platform.system(),
            "machine": platform.machine(),
            "python_bits": struct.calcsize("P") * 8,
        },
        "policies": {
            "packaging_intent": "private_dev_only",
            "distribution": "not_evaluated",
            "network_access": "none",
            "auto_approval": False,
        },
        "caveats": [
            "All entries have review_status=unreviewed; nothing is approved.",
            "Packaging ist nur fuer private Entwicklungsnutzung deklariert; "
            "kommerzielle Weitergabe verlangt separate Rechtspruefung.",
            "Transitive notices (Chromium, Node, V8, BLAS, Python stdlib, zipfile, sqlite3) sind nicht vollstaendig.",
            "FFmpeg-Build-Screen ist Kandidat, keine Freigabe; Codec-Patente sind separat zu pruefen.",
            "Wheel-eigene native Bibliotheken (z.B. BLAS/LAPACK) sind nicht einzeln inventarisiert.",
        ],
        "model_registry": {
            "status": "not_released",
            "items": [],
            "notes": "ML-Runtime und Gewichte sind in P0 nicht freigegeben.",
        },
        "runtime": {
            "python": python_runtime_info(python_exe),
            "node_build": node_runtime_info(node_exe),
            "electron": electron_binary_info(electron_exe, electron_decl),
            "ffmpeg": ffmpeg_info("ffmpeg", ffmpeg_exe, ffmpeg_decl),
            "ffprobe": ffmpeg_info("ffprobe", ffprobe_exe, ffprobe_decl),
        },
        "python_packages": py_rows,
        "npm_packages": npm_rows,
        "npm_lock": {
            "file": "package-lock.json",
            "sha256": npm_lock_sha,
            "lockfile_version": npm_lock_version,
        },
        "summary": {
            "python_packages": len(py_rows),
            "npm_packages": len(npm_rows),
            "npm_packages_installed": sum(1 for r in npm_rows if r.get("installed")),
            "python_packages_with_license_files": sum(1 for r in py_rows if r.get("license_files")),
            "npm_packages_with_license_files": sum(1 for r in npm_rows if r.get("license_files")),
            "approved": False,
        },
    }


def to_cyclonedx(inv: dict[str, Any]) -> dict[str, Any]:
    components: list[dict[str, Any]] = []

    def add_component(
        name: str,
        version: str | None,
        ctype: str,
        hashes: list[dict[str, str]],
        licenses: list[str],
        scope: str,
        extra_props: dict[str, Any] | None = None,
    ) -> None:
        comp: dict[str, Any] = {
            "type": ctype,
            "name": name,
            "version": version or "unknown",
            "scope": scope,
            "licenses": [
                {"license": {"name": lc, "acknowledgement": "declared"}}
                for lc in licenses
            ]
            or [{"expression": "NOASSERTION"}],
            "hashes": hashes or [],
            "properties": [
                {"name": "review_status", "value": "unreviewed"},
            ],
        }
        if extra_props:
            for k, v in extra_props.items():
                if v is not None:
                    comp["properties"].append({"name": k, "value": str(v)})
        components.append(comp)

    rt = inv["runtime"]
    py = rt["python"]
    add_component(
        "python-runtime",
        py["version"],
        "platform",
        ([{"alg": "SHA-256", "content": py["binary_sha256"]}] if py.get("binary_sha256") else []),
        ["PSF-2.0 (declared, upstream)"],
        "runtime",
        {"implementation": py["implementation"], "sqlite_version": py["sqlite_version"]},
    )
    node = rt["node_build"]
    if node.get("version_line"):
        add_component(
            "node",
            node["version_line"].lstrip("v"),
            "platform",
            ([{"alg": "SHA-256", "content": node["binary_sha256"]}] if node.get("binary_sha256") else []),
            ["MIT (declared, upstream)"],
            "development",
        )
    el = rt["electron"]
    if el.get("binary_sha256") or el.get("version_line"):
        add_component(
            "electron",
            (el.get("version_line") or "").lstrip("v") or None,
            "platform",
            ([{"alg": "SHA-256", "content": el["binary_sha256"]}] if el.get("binary_sha256") else []),
            ["MIT (declared, upstream); Chromium/Node notices to be assembled"],
            "runtime",
            {
                "chromium_version_claim": el.get("chromium_version_claim"),
                "node_version_claim": el.get("node_version_claim"),
                "hash_match": el.get("hash_match"),
            },
        )
    for key in ("ffmpeg", "ffprobe"):
        rec = rt[key]
        if rec.get("binary_sha256"):
            add_component(
                key,
                (rec.get("version_line") or "").lstrip("v") or None,
                "application",
                [{"alg": "SHA-256", "content": rec["binary_sha256"]}],
                [f"{rec.get('build_screen')} (build-dependent, unreviewed)"],
                "runtime",
                {
                    "build_screen": rec.get("build_screen"),
                    "hash_match": rec.get("hash_match"),
                },
            )

    for pkg in inv["python_packages"]:
        lic = [x for x in [pkg.get("license_expression_claim")] if x]
        lic += pkg.get("license_classifiers") or []
        add_component(
            pkg["name"],
            pkg["version"],
            "library",
            [],
            lic,
            "optional" if pkg.get("usage") != "runtime" else "required",
            {"usage": pkg.get("usage"), "ecosystem": "pypi"},
        )

    for pkg in inv["npm_packages"]:
        if not pkg.get("installed"):
            continue
        hashes = []
        integrity = pkg.get("integrity") or ""
        if integrity.startswith("sha512-"):
            hashes.append({"alg": "SHA-512", "content": integrity[len("sha512-") :]})
        elif integrity.startswith("sha256-"):
            hashes.append({"alg": "SHA-256", "content": integrity[len("sha256-") :]})
        add_component(
            pkg["name_claim"],
            pkg.get("version"),
            "library",
            hashes,
            [pkg["license_claim"]] if pkg.get("license_claim") else [],
            "required" if not pkg.get("dev") else "optional",
            {"usage": pkg.get("usage"), "ecosystem": "npm", "dev": pkg.get("dev")},
        )

    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "foley-sound-studio:" + (inv["npm_lock"]["sha256"] or "no-lock"))),
        "version": 1,
        "metadata": {
            "tools": {
                "components": [
                    {
                        "type": "application",
                        "name": "scripts/inventory.py",
                        "version": "1",
                    }
                ]
            },
            "component": {
                "type": "application",
                "name": "foley-sound-studio",
                "version": "0.0.0",
            },
            "properties": [
                {"name": "review_status", "value": "unreviewed"},
                {"name": "presence", "value": "no-approval-no-release"},
                {"name": "packaging_intent", "value": "private_dev_only"},
            ],
        },
        "components": components,
        "dependencies": [
            {
                "ref": "foley-sound-studio",
                "dependsOn": [c["name"] for c in components],
            }
        ],
    }


def build_notices(inv: dict[str, Any], index_rows: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    lines.append("Foley Sound Studio - Notices (candidate, unreviewed)")
    lines.append("=" * 56)
    lines.append("")
    lines.append("WICHTIG:")
    lines.append("  - Kein Eintrag ist rechtlich freigegeben; alles review_status=unreviewed.")
    lines.append("  - Packaging-Intent ist 'private_dev_only'; kommerzielle Weitergabe ist offen.")
    lines.append("  - Upstream-Lizenzangaben sind Behauptungen (package.json, METADATA, Lockfile).")
    lines.append("  - Transitive Notices (Chromium, Node, V8, BLAS/LAPACK, Python stdlib,")
    lines.append("    zipfile, sqlite3, Wheel-eigene Binaries) sind NICHT vollstaendig.")
    lines.append("  - FFmpeg: buildabhaengig LGPL/GPL; --enable-nonfree blockiert; Codec-Patente")
    lines.append("    sind separat zu pruefen. Siehe third_party/inventory.json.")
    lines.append("")
    rt = inv["runtime"]
    lines.append("## Laufzeit / Build-Tools")
    lines.append("-" * 56)
    for key in ("python", "node_build", "electron", "ffmpeg", "ffprobe"):
        rec = rt[key]
        lines.append(f"[{key}] {rec.get('executable_name')}")
        for k in (
            "version",
            "version_line",
            "implementation",
            "sqlite_version",
            "sqlite_source_id",
            "binary_sha256",
            "declared_sha256",
            "hash_match",
            "chromium_version_claim",
            "node_version_claim",
            "build_screen",
        ):
            v = rec.get(k)
            if v is not None:
                lines.append(f"  {k}: {v}")
        if rec.get("configuration_line"):
            lines.append(f"  configuration: {redact_home(rec['configuration_line'])}")
        if rec.get("license_text_head"):
            lines.append("  license -L (head):")
            for ln in rec["license_text_head"].splitlines():
                lines.append(f"    {ln}")
        lines.append("")
    lines.append("## Python-Pakete (.venv)")
    lines.append("-" * 56)
    for pkg in inv["python_packages"]:
        lines.append(f"- {pkg['name']} {pkg['version']}  "
                     f"license={pkg.get('license_expression_claim') or 'unknown'}  "
                     f"(review_status=unreviewed)")
        for lf in pkg.get("license_files") or []:
            lines.append(f"    license file: {lf['path']}  sha256={lf['sha256']}")
    lines.append("")
    lines.append("## npm-Pakete (node_modules, installiert)")
    lines.append("-" * 56)
    for pkg in inv["npm_packages"]:
        if not pkg.get("installed"):
            continue
        lines.append(f"- {pkg['name_claim']} {pkg.get('version')}  "
                     f"license={pkg.get('license_claim') or 'unknown'}  "
                     f"dev={pkg['dev']}  (review_status=unreviewed)")
        for lf in pkg.get("license_files") or []:
            lines.append(f"    license file: {lf['path']}  sha256={lf['sha256']}")
    lines.append("")
    lines.append("## Modell-Registry")
    lines.append("-" * 56)
    lines.append("  Status: not_released (siehe §2 / §34 - ML ist in P0 nicht freigegeben).")
    lines.append("")
    lines.append(f"## Lizenzdatei-Index ({len(index_rows)} Eintraege)")
    lines.append("-" * 56)
    lines.append("  Siehe third_party/NOTICES_LICENSE_INDEX.json fuer {ecosystem, package, version,")
    lines.append("  path, sha256, byte_capped_snippet}.")
    lines.append("")
    return "\n".join(lines)


def build_license_index(inv: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pkg in inv["python_packages"]:
        for lf in pkg.get("license_files") or []:
            full = (REPO_ROOT / lf["path"])
            snippet, truncated = ("", False)
            if full.is_file():
                snippet, truncated = bounded_text(full)
            rows.append(
                {
                    "ecosystem": "pypi",
                    "package": pkg["name"],
                    "version": pkg["version"],
                    "path": lf["path"],
                    "sha256": lf["sha256"],
                    "size": lf["size"],
                    "truncated": truncated,
                    "snippet": snippet,
                    "review_status": "unreviewed",
                }
            )
    for pkg in inv["npm_packages"]:
        if not pkg.get("installed"):
            continue
        for lf in pkg.get("license_files") or []:
            full = (REPO_ROOT / lf["path"])
            snippet, truncated = ("", False)
            if full.is_file():
                snippet, truncated = bounded_text(full)
            rows.append(
                {
                    "ecosystem": "npm",
                    "package": pkg["name_claim"],
                    "version": pkg.get("version"),
                    "path": lf["path"],
                    "sha256": lf["sha256"],
                    "size": lf["size"],
                    "truncated": truncated,
                    "snippet": snippet,
                    "review_status": "unreviewed",
                }
            )
    return rows


# --------------------------------------------------------------- entry


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, default=REPO_ROOT / ".local" / "tools.json")
    parser.add_argument("--lock", type=Path, default=REPO_ROOT / "package-lock.json")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument(
        "--stdout-only",
        action="store_true",
        help="report only; do not write versioned files (useful for smoke tests).",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        tools_cfg = load_tools(args.tools)
        lock = read_lock(args.lock)
        npm_rows = npm_entries(lock, REPO_ROOT)
        py_rows = python_distributions()

        def maybe_read(rel: str) -> str | None:
            p = REPO_ROOT / rel
            if not p.is_file():
                return None
            try:
                return p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                return None

        inv = build_inventory(
            REPO_ROOT,
            tools_cfg,
            npm_rows,
            sha256_file(args.lock),
            lock.get("lockfileVersion"),
            py_rows,
        )

        sbom = to_cyclonedx(inv)
        index_rows = build_license_index(inv)
        notices = build_notices(inv, index_rows)

        if args.stdout_only:
            print(
                json.dumps(
                    {
                        "stdout_only": True,
                        "python_packages": inv["summary"]["python_packages"],
                        "npm_packages": inv["summary"]["npm_packages"],
                        "npm_packages_installed": inv["summary"]["npm_packages_installed"],
                        "components": len(sbom["components"]),
                        "license_index_entries": len(index_rows),
                        "approved": False,
                    }
                )
            )
            return 0

        out = args.out_dir
        write_json(out / "inventory.json", inv)
        write_json(out / "sbom.cdx.json", sbom)
        write_json(out / "NOTICES_LICENSE_INDEX.json", {"entries": index_rows, "approved": False})
        write_text(out / "NOTICES.txt", notices)
        print(
            json.dumps(
                {
                    "out_dir": str(out.relative_to(REPO_ROOT)) if out.is_relative_to(REPO_ROOT) else str(out),
                    "python_packages": inv["summary"]["python_packages"],
                    "npm_packages": inv["summary"]["npm_packages"],
                    "npm_packages_installed": inv["summary"]["npm_packages_installed"],
                    "components": len(sbom["components"]),
                    "license_index_entries": len(index_rows),
                    "approved": False,
                }
            )
        )
        return 0
    except InputError as exc:
        print(f"INPUT_ERROR: {exc}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("ABORTED", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001 - fail closed
        print(f"INTERNAL_ERROR: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
