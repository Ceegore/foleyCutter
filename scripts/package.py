#!/usr/bin/env python3
"""Offline-Packager fuer portables Windows-x64-Foley-Studio.

Aufruf (aus dem Projekt-venv):
    .venv/Scripts/python.exe -B scripts/package.py build --output out/Dev1

Erzeugt einen portablen FOLDER `--output` (atomar: Aufbau in temporaeres
Geschwisterverzeichnis, abschliessendes Umbenennen; keine Ueberschreibung).

Strikt offline: kein Download, kein Netzwerk. Alle benoetigten Artefakte
muessen bereits im Repo vorhanden sein. Exitcode 0 nur bei vollstaendigem,
verifiziertem Ergebnis.

Sicherheitsregeln:
- Zielpfad muss neu sein (existiert nicht).
- Keine rekursiven Loeschungen; nur eigene temporaere Buildverzeichnisse.
- Reparse-Points (Symlinks/Junctions) werden beim Kopieren uebersprungen.
- Manifest: sortierte relative Pfade, SHA-256 gestreamt.
- Keine absoluten Pfade, Logs oder Nutzerdaten im Paket.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SCHEMA_VERSION = 1
EXCLUDE_SUFFIX = (".pyc", ".pyo")
EXCLUDE_DIR_NAMES = {
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "tests",
}
EXCLUDE_FILE_SUFFIX = (".log", ".pyc", ".pyo", ".whl")
EXCLUDE_FILE_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}

MAIN_MODULE_ROOTS = ("ajv", "unified", "remark-parse", "remark-gfm")
MIN_NODE_MODULE_DIRS = ("node_modules",)

TOOL_KEYS = ("python", "node", "ffmpeg", "ffprobe", "electron")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
WIN_FORBIDDEN_ABS = re.compile(r"^[A-Za-z]:[\\/]")


class PackageError(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def log(msg: str) -> None:
    sys.stdout.write(msg + "\n")
    sys.stdout.flush()


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------


def sha256_file_streamed(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Reparse-Erkennung (Windows: FILE_ATTRIBUTE_REPARSE_POINT)
# ---------------------------------------------------------------------------


def is_reparse(st: os.stat_result) -> bool:
    attr = getattr(st, "st_file_attributes", 0)
    return bool(attr & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def iter_files(root: Path):
    """Liefert (rel_posix, absolute) fuer regulaere Dateien; ueberspringt Reparse."""
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        # deterministische Reihenfolge
        dirnames.sort()
        filenames.sort()
        cur = Path(dirpath)
        new_dirs = []
        for name in dirnames:
            p = cur / name
            try:
                st = p.lstat()
            except OSError:
                continue
            if is_reparse(st):
                continue
            if name in EXCLUDE_DIR_NAMES and cur == root:
                continue
            new_dirs.append(name)
        dirnames[:] = new_dirs
        for name in filenames:
            p = cur / name
            try:
                st = p.lstat()
            except OSError:
                continue
            if is_reparse(st):
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = p.relative_to(root).as_posix()
            yield rel, p


# ---------------------------------------------------------------------------
# Kopier-Helfer (deterministisch, Reparse-sicher)
# ---------------------------------------------------------------------------


def ensure_parent(dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)


def copy_file(src: Path, dst: Path) -> None:
    ensure_parent(dst)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while True:
            chunk = fin.read(1024 * 1024)
            if not chunk:
                break
            fout.write(chunk)


def copy_tree_filtered(
    src_root: Path,
    dst_root: Path,
    *,
    skip_names: frozenset[str] = frozenset(),
    skip_suffixes: tuple[str, ...] = (),
    skip_dir_names: frozenset[str] = frozenset(),
    allow_rel_prefixes: tuple[str, ...] | None = None,
) -> None:
    if not src_root.is_dir():
        raise PackageError("COPY_SRC_MISSING", src_root.name)
    src_root = src_root.resolve()
    for rel, src in iter_files(src_root):
        parts = rel.split("/")
        if any(p in skip_dir_names for p in parts[:-1]):
            continue
        if any(p in skip_names for p in parts):
            continue
        if skip_suffixes and paths_endswith(rel, skip_suffixes):
            continue
        if allow_rel_prefixes is not None and not any(
            rel == pre or rel.startswith(pre + "/") for pre in allow_rel_prefixes
        ):
            continue
        copy_file(src, dst_root / rel)


def paths_endswith(rel: str, suffixes: tuple[str, ...]) -> bool:
    low = rel.lower()
    return any(low.endswith(sfx) for sfx in suffixes)


# ---------------------------------------------------------------------------
# Tool-Pins pruefen (.local/tools.json)
# ---------------------------------------------------------------------------


def load_tool_pins(repo: Path) -> dict[str, dict]:
    cfg_path = repo / ".local" / "tools.json"
    if not cfg_path.is_file():
        raise PackageError("TOOLS_JSON_MISSING", ".local/tools.json")
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PackageError("TOOLS_JSON_INVALID", str(exc))
    tools = data.get("tools")
    if not isinstance(tools, dict):
        raise PackageError("TOOLS_JSON_INVALID", "tools")
    out: dict[str, dict] = {}
    for key in TOOL_KEYS:
        entry = tools.get(key)
        if not isinstance(entry, dict):
            raise PackageError("TOOL_PIN_MISSING", key)
        path = entry.get("path")
        sha = entry.get("sha256")
        if not isinstance(path, str) or not path:
            raise PackageError("TOOL_PIN_INVALID", key)
        if not isinstance(sha, str) or not SHA256_RE.match(sha):
            raise PackageError("TOOL_PIN_INVALID", key)
        out[key] = {"path": path, "sha256": sha}
    return out


def verify_tool_pins(pins: dict[str, dict]) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    for key, entry in pins.items():
        p = Path(entry["path"])
        if not p.is_absolute():
            raise PackageError("TOOL_PIN_NOT_ABSOLUTE", key)
        if not p.is_file():
            raise PackageError("TOOL_PIN_NOT_FOUND", key)
        if p.is_symlink():
            raise PackageError("TOOL_PIN_REPARSE", key)
        actual = sha256_file_streamed(p)
        if actual != entry["sha256"]:
            raise PackageError("TOOL_PIN_SHA256_MISMATCH", key)
        resolved[key] = p
    return resolved


# ---------------------------------------------------------------------------
# Python-Runtime ermitteln
# ---------------------------------------------------------------------------


def python_base_prefix() -> Path:
    base = Path(sys.base_prefix)
    if not base.is_dir():
        raise PackageError("PYTHON_BASE_PREFIX_MISSING", base.name)
    return base.resolve()


def copy_python_runtime(base: Path, dst: Path) -> None:
    exe = base / "python.exe"
    if not exe.is_file():
        raise PackageError("PYTHON_EXE_MISSING", "python.exe")
    copy_file(exe, dst / "python.exe")

    required_dlls = ["python3.dll"]
    major, minor = sys.version_info.releaselevel, None
    py_dll = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
    required_dlls.append(py_dll)
    for name in required_dlls:
        p = base / name
        if not p.is_file():
            raise PackageError("PYTHON_DLL_MISSING", name)
        copy_file(p, dst / name)

    for name in ("vcruntime140.dll", "vcruntime140_1.dll"):
        p = base / name
        if p.is_file():
            copy_file(p, dst / name)

    lic = base / "LICENSE.txt"
    if not lic.is_file():
        raise PackageError("PYTHON_LICENSE_MISSING", "LICENSE.txt")
    copy_file(lic, dst / "LICENSE.txt")

    dlls = base / "DLLs"
    if not dlls.is_dir():
        raise PackageError("PYTHON_DLLS_MISSING", "DLLs")
    copy_tree_filtered(
        dlls,
        dst / "DLLs",
        skip_names=frozenset(EXCLUDE_FILE_NAMES),
        skip_suffixes=EXCLUDE_SUFFIX,
        skip_dir_names=frozenset(EXCLUDE_DIR_NAMES),
    )
    lib = base / "Lib"
    if not lib.is_dir():
        raise PackageError("PYTHON_LIB_MISSING", "Lib")
    copy_tree_filtered(
        lib,
        dst / "Lib",
        skip_dir_names=frozenset(EXCLUDE_DIR_NAMES | {"site-packages"}),
        skip_names=frozenset(EXCLUDE_FILE_NAMES),
        skip_suffixes=EXCLUDE_SUFFIX,
    )
    # os.py & Co. stellen sicher, dass doctest/idle/etc. uebersprungen wurden.
    if not (dst / "Lib" / "os.py").is_file():
        raise PackageError("PYTHON_STDLIB_INCOMPLETE", "os.py")


# ---------------------------------------------------------------------------
# site-packages kopieren (ohne Caches, ohne Wheel-Archive)
# ---------------------------------------------------------------------------


def copy_site_packages(site_root: Path, dst: Path) -> None:
    if not site_root.is_dir():
        raise PackageError("SITE_PACKAGES_MISSING", "site-packages")
    skip_suffix = (".pyc", ".pyo", ".whl", ".log")
    copy_tree_filtered(
        site_root,
        dst,
        skip_names=frozenset(EXCLUDE_FILE_NAMES),
        skip_suffixes=skip_suffix,
        skip_dir_names=frozenset(
            {
                "__pycache__",
                ".pytest_cache",
                ".ruff_cache",
                ".mypy_cache",
            }
        ),
    )


def verify_python_isolated(payload: Path) -> None:
    """Startet gebuendelte python.exe mit -I und prueft Kernimporte."""
    exe = payload / "python.exe"
    if not exe.is_file():
        raise PackageError("PAYLOAD_PYTHON_MISSING", "python.exe")
    # Isolierter Modus: keine User-site, keine PYTHONPATH-Effekte.
    code = (
        "import sys, json\n"
        "import sqlite3, numpy, scipy, jsonschema\n"
        "prefix = sys.prefix\n"
        "print(json.dumps({'prefix': prefix,\n"
        "  'numpy': numpy.__version__,\n"
        "  'scipy': scipy.__version__,\n"
        "  'jsonschema': jsonschema.__version__ if hasattr(jsonschema,'__version__') else '',\n"
        "  'sqlite': sqlite3.sqlite_version}))\n"
    )
    env = _minimal_env(payload)
    try:
        proc = subprocess.run(
            [str(exe), "-I", "-B", "-c", code],
            cwd=str(payload),
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PackageError("PYTHON_VERIFY_SPAWN_FAILED", type(exc).__name__)
    if proc.returncode != 0:
        err = (proc.stderr or "").strip().splitlines()
        tail = err[-1] if err else "unknown"
        raise PackageError("PYTHON_VERIFY_FAILED", tail[:200])
    try:
        info = json.loads(proc.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        raise PackageError("PYTHON_VERIFY_BAD_OUTPUT")
    want_prefix = str(payload.resolve())
    got_prefix = str(Path(info.get("prefix", "")).resolve())
    if got_prefix.lower() != want_prefix.lower():
        raise PackageError("PYTHON_SYS_PREFIX_MISMATCH", "prefix")


def _minimal_env(payload: Path) -> dict[str, str]:
    env = {
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
        "PATH": str(payload),
    }
    for k in ("TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "COMSPEC"):
        if k in os.environ:
            env[k] = os.environ[k]
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONHASHSEED"] = "0"
    return env


# ---------------------------------------------------------------------------
# package-lock v3: minimale Abhaengigkeits-Closure der Main-Module
# ---------------------------------------------------------------------------


def resolve_nested(base: Path, name: str) -> Path | None:
    candidate = base / name
    if candidate.is_dir():
        return candidate
    return None


def find_package_dir(node_modules: Path, name: str) -> Path | None:
    """Sucht `name` (ggf. @scope/x) in node_modules und Elternknoten."""
    parts = name.split("/")
    cur = node_modules
    # Node-Aufloesung: von tiefstem zu hoechstem node_modules
    while True:
        cand = cur.joinpath(*parts)
        if cand.is_dir():
            return cand
        parent = cur.parent
        if parent == cur or cur.name != "node_modules":
            # cur ist z.B. repo/node_modules -> ausserhalb pruefen wir ggf. weiter
            if cur.name != "node_modules":
                if parent == cur:
                    break
                cur = parent
                continue
            break
        break
    return None


def load_lock_packages(lock_path: Path) -> dict[str, dict]:
    if not lock_path.is_file():
        raise PackageError("PACKAGE_LOCK_MISSING", "package-lock.json")
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PackageError("PACKAGE_LOCK_INVALID", str(exc))
    if lock.get("lockfileVersion") != 3:
        raise PackageError("PACKAGE_LOCK_VERSION_UNSUPPORTED")
    packages = lock.get("packages")
    if not isinstance(packages, dict):
        raise PackageError("PACKAGE_LOCK_PACKAGES_MISSING")
    return packages


def resolve_module_closure(
    repo: Path, lock_packages: dict[str, dict], roots: tuple[str, ...]
) -> set[str]:
    """Ermittelt minimale Closure ueber package-lock v3 packages-Keys.

    Gibt relative Pfade (POSIX) zurueck, wie sie unter repo/node_modules liegen.
    """
    nm_root = repo / "node_modules"
    result: set[str] = set()
    seen_keys: set[str] = set()
    # Queue: (key in lock.packages, aufgeloester Basispfad fuer node_modules)
    queue: list[tuple[str, Path | None]] = []

    for name in roots:
        queue.append(("node_modules/" + name, nm_root))

    # Auch transitive nested-Pakete werden ueber ihren lock-Key gefunden.
    while queue:
        key, _unused = queue.pop()
        if key in seen_keys:
            continue
        seen_keys.add(key)
        entry = lock_packages.get(key)
        if not isinstance(entry, dict):
            raise PackageError("LOCK_ENTRY_MISSING", key)
        if entry.get("link") is True:
            raise PackageError("LOCK_LINK_NOT_SUPPORTED", key)
        # Realer Pfad unter repo (package-lock keys sind repo-relativ)
        rel = key
        abs_dir = repo / rel
        if not abs_dir.is_dir():
            raise PackageError("NODE_MODULE_DIR_MISSING", rel.rsplit("/", 1)[-1])
        result.add(rel)
        deps = entry.get("dependencies")
        if isinstance(deps, dict):
            for dep_name in sorted(deps.keys()):
                # Node-Aufloesung: zuerst nested innerhalb dieses Pakets
                nested = key + "/node_modules/" + dep_name
                if nested in lock_packages:
                    queue.append((nested, None))
                    continue
                # sonst auf hoechster node_modules-Ebene
                top = "node_modules/" + dep_name
                if top in lock_packages:
                    queue.append((top, None))
                    continue
                # Fallback: zu Fuss hoechste node_modules ermitteln
                hops = key.split("/node_modules/")
                placed = False
                for depth in range(len(hops) - 1, -1, -1):
                    ancestor = "/node_modules/".join(hops[: depth + 1])
                    cand_key = ancestor + "/node_modules/" + dep_name
                    if cand_key in lock_packages:
                        queue.append((cand_key, None))
                        placed = True
                        break
                if not placed:
                    raise PackageError("DEP_NOT_RESOLVED", dep_name)
    return result


def copy_node_modules_closure(
    repo: Path, rel_dirs: set[str], dst_node_modules: Path
) -> None:
    nm_root = repo / "node_modules"
    for rel in sorted(rel_dirs):
        src = repo / rel
        # Zielpfad: relativ zu node_modules beibehalten (nested erhalten)
        sub = Path(rel).relative_to("node_modules")
        dst = dst_node_modules / sub
        for frel, fsrc in iter_files(src):
            if frel.endswith(EXCLUDE_FILE_SUFFIX):
                continue
            if any(part in EXCLUDE_DIR_NAMES for part in frel.split("/")):
                continue
            if frel.split("/")[-1] in EXCLUDE_FILE_NAMES:
                continue
            copy_file(fsrc, dst / frel)


# ---------------------------------------------------------------------------
# Electron-Dist kopieren
# ---------------------------------------------------------------------------


def copy_electron_dist(repo: Path, dst_dist: Path) -> None:
    src = repo / "node_modules" / "electron" / "dist"
    if not src.is_dir():
        raise PackageError("ELECTRON_DIST_MISSING", "node_modules/electron/dist")
    copy_tree_filtered(src, dst_dist)


# ---------------------------------------------------------------------------
# Manifest bauen
# ---------------------------------------------------------------------------


def build_manifest(payload: Path, tools_map: dict[str, str]) -> dict:
    files: dict[str, str] = {}
    for rel, path in iter_files(payload):
        if _forbidden_path(rel):
            continue
        files[rel] = sha256_file_streamed(path)
    ordered = {k: files[k] for k in sorted(files.keys())}
    return {
        "schema_version": SCHEMA_VERSION,
        "files": ordered,
        "tools": {k: tools_map[k] for k in sorted(tools_map.keys())},
    }


def _forbidden_path(rel: str) -> bool:
    if WIN_FORBIDDEN_ABS.search(rel):
        return True
    if rel.startswith("/"):
        return True
    parts = rel.split("/")
    if any(p in (".", "..") for p in parts):
        return True
    return False


# ---------------------------------------------------------------------------
# Atomarer Aufbau
# ---------------------------------------------------------------------------


def build(repo: Path, destination: Path) -> None:
    repo = repo.resolve()
    dest = destination
    if dest.exists():
        raise PackageError("DEST_EXISTS", dest.name)
    dest_parent = dest.parent
    dest_parent.mkdir(parents=True, exist_ok=True)

    # Tools Pins pruefen (noch vor jedem Kopieren).
    pins = load_tool_pins(repo)
    resolved_tools = verify_tool_pins(pins)
    log("tools: 5 SHA256 geprueft")

    staging = Path(tempfile.mkdtemp(prefix=".pkgs-", dir=str(dest_parent)))
    try:
        payload = staging / "payload"
        payload.mkdir(parents=True, exist_ok=True)
        _populate_payload(repo, payload, resolved_tools)
        verify_python_isolated(payload)
        log("python: isolierte Importpruefung ok")

        rel_tools = {
            "python": "python.exe",
            "node": "runtime/node.exe",
            "ffmpeg": "runtime/ffmpeg.exe",
            "ffprobe": "runtime/ffprobe.exe",
            "electron": "node_modules/electron/dist/electron.exe",
        }
        for key, rel in rel_tools.items():
            if not (payload / rel).is_file():
                raise PackageError("PAYLOAD_TOOL_MISSING", key)
        manifest = build_manifest(payload, rel_tools)
        (staging / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )

        installer = repo / "scripts" / "package-install.ps1"
        if not installer.is_file():
            raise PackageError("INSTALL_SCRIPT_MISSING", "scripts/package-install.ps1")
        copy_file(installer, staging / "Install.ps1")

        # Atomarer Move (Umbenennen) des Staging-Ordners nach Ziel.
        if dest.exists():
            raise PackageError("DEST_EXISTS", dest.name)
        os.replace(str(staging), str(dest))
        staging = None  # ownership vergeben; nichts mehr loeschen
    finally:
        if staging is not None and staging.exists():
            # Nur eigene temporaere Stagingreste entfernen.
            _safe_rmtree(staging)

    log(f"ok: {dest.name}")


def _populate_payload(repo: Path, payload: Path, tools: dict[str, Path]) -> None:
    # 1) gebuendeltes Python (self-contained aus sys.base_prefix)
    base = python_base_prefix()
    copy_python_runtime(base, payload)
    log("python: runtime kopiert")

    # 2) .venv/site-packages
    venv_site = Path(sys.prefix) / "Lib" / "site-packages"
    copy_site_packages(venv_site, payload / "Lib" / "site-packages")
    log("python: site-packages kopiert")

    # 3) node.exe + ffmpeg/ffprobe aus gepinnten Quellen
    runtime = payload / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    copy_file(tools["node"], runtime / "node.exe")
    copy_file(tools["ffmpeg"], runtime / "ffmpeg.exe")
    copy_file(tools["ffprobe"], runtime / "ffprobe.exe")
    log("runtime: node/ffmpeg/ffprobe kopiert")

    # 4) Electron-Dist
    copy_electron_dist(repo, payload / "node_modules" / "electron" / "dist")
    log("node_modules: electron/dist kopiert")

    # 5) minimale Main-Closure
    lock_packages = load_lock_packages(repo / "package-lock.json")
    closure = resolve_module_closure(repo, lock_packages, MAIN_MODULE_ROOTS)
    copy_node_modules_closure(repo, closure, payload / "node_modules")
    log(f"node_modules: {len(closure)} Pakete (Closure) kopiert")

    # 6) Root-Manifestdateien
    for name in ("package.json", "package-lock.json"):
        src = repo / name
        if not src.is_file():
            raise PackageError("ROOT_FILE_MISSING", name)
        copy_file(src, payload / name)
    locks = repo / "locks"
    if not locks.is_dir():
        raise PackageError("LOCKS_DIR_MISSING", "locks")
    copy_tree_filtered(locks, payload / "locks")

    # 7) scripts/local-tools.mjs
    lt = repo / "scripts" / "local-tools.mjs"
    if not lt.is_file():
        raise PackageError("LOCAL_TOOLS_MISSING", "scripts/local-tools.mjs")
    copy_file(lt, payload / "scripts" / "local-tools.mjs")

    # 8) apps/desktop/{dist,main,preload}
    for sub in ("dist", "main", "preload"):
        s = repo / "apps" / "desktop" / sub
        if not s.is_dir():
            raise PackageError("APPS_DIR_MISSING", f"apps/desktop/{sub}")
        copy_tree_filtered(s, payload / "apps" / "desktop" / sub)

    # 9) engine/{contracts,schemas,foley_engine}
    for sub in ("contracts", "schemas", "foley_engine"):
        s = repo / "engine" / sub
        if not s.is_dir():
            raise PackageError("ENGINE_DIR_MISSING", f"engine/{sub}")
        copy_tree_filtered(s, payload / "engine" / sub)

    # 10) third_party (muss inventory.json enthalten; sbom.json separat erzeugt)
    tp = repo / "third_party"
    if not tp.is_dir():
        raise PackageError("THIRD_PARTY_MISSING", "third_party")
    if not (tp / "inventory.json").is_file():
        raise PackageError("INVENTORY_MISSING", "third_party/inventory.json")
    copy_tree_filtered(tp, payload / "third_party")

    # 11) docs/BUILD.md, docs/LICENSES.md
    for name in ("BUILD.md", "LICENSES.md"):
        src = repo / "docs" / name
        if not src.is_file():
            raise PackageError("DOC_MISSING", f"docs/{name}")
        copy_file(src, payload / "docs" / name)


def _safe_rmtree(root: Path) -> None:
    """Entfernt ausschliesslich das uebergebene Stagingverzeichnis (kein rekursives
    Loeschen von Nutzerdaten ausserhalb). Reparse-Points werden nur unlinkt."""
    if not root.exists():
        return
    # Wir loeschen nur Verzeichnisse, die wir selbst erzeugt haben.
    for dirpath, dirnames, filenames in os.walk(root, topdown=False, followlinks=False):
        cur = Path(dirpath)
        for f in filenames:
            try:
                (cur / f).unlink()
            except OSError:
                pass
        for d in dirnames:
            p = cur / d
            try:
                p.rmdir()
            except OSError:
                pass
    try:
        root.rmdir()
    except OSError:
        pass


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="package.py")
    sub = parser.add_subparsers(dest="cmd")
    b = sub.add_parser("build", help="Portables Paket bauen")
    b.add_argument("--output", required=True, help="Zielordner (muss neu sein)")
    args = parser.parse_args(argv)

    if args.cmd != "build":
        parser.print_usage(sys.stderr)
        return 2

    repo = Path(__file__).resolve().parent.parent
    destination = Path(args.output)
    if not destination.is_absolute():
        destination = (Path.cwd() / destination).resolve()

    if sys.platform != "win32":
        sys.stderr.write("PACKAGE_ERROR: PLATFORM_NOT_WINDOWS_X64\n")
        return 2
    if sys.maxsize <= 2**32:
        sys.stderr.write("PACKAGE_ERROR: PYTHON_NOT_64BIT\n")
        return 2

    try:
        build(repo, destination)
    except PackageError as exc:
        sys.stderr.write(f"PACKAGE_ERROR: {exc.message if hasattr(exc,'message') else exc}\n")
        return 1
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"PACKAGE_ERROR: INTERNAL_{type(exc).__name__}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
