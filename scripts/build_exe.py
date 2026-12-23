#!/usr/bin/env python3
"""Build the Windows installer of Foley Sound Studio, offline.

    npm run renderer:build
    .venv/Scripts/python.exe -B scripts/build_exe.py

Stages a self-contained application (Electron, a trimmed Python runtime, the
engine, the built interface, license texts), checks it, and compiles
out/release/Foley-Sound-Studio-Setup-<version>.exe with NSIS. Nothing is
downloaded. FFmpeg is not part of the package; the app uses the copy that is
installed on the user's computer.

Tools: makensis (NSIS 3) and rcedit. Each is looked up as command-line option,
environment variable (MAKENSIS, RCEDIT), on PATH, in the usual NSIS folders and
in the cache of electron-builder.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.metadata
import json
import marshal
import os
import platform
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import package as pk  # noqa: E402  (scripts/package.py)

REPO = Path(__file__).resolve().parent.parent
INSTALLER_DIR = REPO / "scripts" / "installer"

APP_NAME = "Foley Sound Studio"
APP_EXE = APP_NAME + ".exe"
COMPANY = "Ceegor"
COPYRIGHT = "Copyright (c) 2026 Ceegor. MIT License."

PYTHON_ROOTS = ("jsonschema", "numpy", "scipy")
NEVER_SHIP = {"pytest", "pluggy", "iniconfig", "packaging", "pygments", "colorama", "pip"}

STDLIB_SKIP_DIRS = frozenset({
    "test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "venv",
    "site-packages", "__pycache__",
})
STDLIB_SKIP_FILES = frozenset({"turtle.py"})
# Test helpers, and everything that only serves tkinter.
DLLS_SKIP = re.compile(r"^(_test.*|_ctypes_test|_tkinter|tcl\d+t?|tk\d+t?|zlib1)\.(pyd|dll)$", re.I)
# Build logs and installer notes in .dist-info; some contain paths of the
# machine that built or installed the package.
DIST_INFO_SKIP = {"DELVEWHEEL", "direct_url.json", "INSTALLER", "REQUESTED"}

LICENSE_FILE = re.compile(r"^(licen[sc]es?|copying|copyright|notices?|authors|unlicense)([._\-].*)?$", re.I)
PERMISSIVE = {
    "MIT", "BSD", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "ISC", "APACHE-2.0", "PSF-2.0", "0BSD",
    "BLUEOAK-1.0.0", "UNLICENSE", "ZLIB", "PUBLIC DOMAIN",
}
COPYLEFT = re.compile(r"\b(A?GPL|LGPL|MPL|EPL|CDDL|CPL|CC-BY)\b|Lesser General Public|Mozilla Public", re.I)

# Longest path below the install folder. Windows limits a path to 260
# characters; the default install folder takes about 60 of them.
MAX_RELATIVE_PATH = 170


class BuildError(RuntimeError):
    pass


def log(message: str) -> None:
    print(message, flush=True)


@dataclass
class Component:
    name: str
    version: str
    license: str
    where: str
    texts: list[tuple[str, str]] = field(default_factory=list)  # (file name, text)
    remark: str = ""


# ---------------------------------------------------------------- tools


def find_tool(name: str, option: str | None, variable: str, cache_patterns: tuple[str, ...]) -> Path | None:
    for source, value in ((f"--{name}", option), (variable, os.environ.get(variable))):
        if value:
            path = Path(value).expanduser().resolve()
            if not path.is_file():
                raise BuildError(f"{source} does not name an existing file.")
            return path
    candidates = [name + ".exe", name + "-x64.exe"]
    for candidate in candidates:
        found = shutil.which(candidate)
        if found:
            return Path(found)
    if name == "makensis":
        for var in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432"):
            root = os.environ.get(var)
            if root and (Path(root) / "NSIS" / "makensis.exe").is_file():
                return Path(root) / "NSIS" / "makensis.exe"
    local = os.environ.get("LOCALAPPDATA")
    if local:
        cache = Path(local) / "electron-builder" / "Cache"
        for pattern in cache_patterns:
            hits = [p for p in cache.glob(pattern) if p.is_file()]
            if hits:
                return max(hits, key=lambda p: (p.stat().st_mtime, str(p)))
    return None


def run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None,
        timeout: float = 900) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          stdin=subprocess.DEVNULL, check=False)


def git_state() -> tuple[str | None, bool | None]:
    try:
        head = run(["git", "-C", str(REPO), "rev-parse", "HEAD"], timeout=60)
        status = run(["git", "-C", str(REPO), "status", "--porcelain"], timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    if head.returncode or status.returncode:
        return None, None
    return head.stdout.strip(), bool(status.stdout.strip())


# ---------------------------------------------------------------- Python packages


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def marker_applies(marker: str) -> bool:
    """Evaluate the simple environment markers that occur in our dependencies."""
    if re.search(r"\bextra\b", marker):
        return False
    values = {
        "python_version": ".".join(platform.python_version_tuple()[:2]),
        "python_full_version": platform.python_version(),
        "sys_platform": sys.platform,
        "platform_system": platform.system(),
        "platform_machine": platform.machine(),
        "platform_python_implementation": platform.python_implementation(),
        "implementation_name": sys.implementation.name,
        "os_name": os.name,
    }

    def clause(text: str) -> bool:
        match = re.fullmatch(r"\s*(\w+)\s*(==|!=|<=|>=|<|>)\s*['\"]([^'\"]*)['\"]\s*", text)
        if not match or match[1] not in values:
            raise BuildError(f"Cannot evaluate the dependency marker: {marker}")
        left, op, right = values[match[1]], match[2], match[3]
        if match[1].startswith("python_"):
            left, right = ([int(n) for n in re.findall(r"\d+", v)] for v in (left, right))
        return {"==": left == right, "!=": left != right, "<=": left <= right,
                ">=": left >= right, "<": left < right, ">": left > right}[op]

    if "(" in marker:
        raise BuildError(f"Cannot evaluate the dependency marker: {marker}")
    return any(all(clause(c) for c in re.split(r"\band\b", part)) for part in re.split(r"\bor\b", marker))


def python_closure() -> list[importlib.metadata.Distribution]:
    found: dict[str, importlib.metadata.Distribution] = {}
    queue = list(PYTHON_ROOTS)
    while queue:
        name = normalize(queue.pop())
        if name in found:
            continue
        if name in NEVER_SHIP:
            raise BuildError(f"The runtime dependencies lead to {name}, which must not be shipped.")
        try:
            dist = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            raise BuildError(f"Python package {name} is not installed in this environment.") from None
        found[name] = dist
        for requirement in dist.requires or []:
            spec, _, marker = requirement.partition(";")
            if marker and not marker_applies(marker):
                continue
            queue.append(re.match(r"\s*([A-Za-z0-9._-]+)", spec)[1])
    return [found[name] for name in sorted(found)]


def python_license(dist: importlib.metadata.Distribution) -> str:
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"]
    text = (meta.get("License") or "").strip()
    if text and "\n" not in text and len(text) < 60:
        return text
    for classifier in meta.get_all("Classifier") or []:
        if classifier.startswith("License ::"):
            return classifier.rsplit("::", 1)[1].strip().removesuffix(" License")
    return "not declared"


def copy_python_dist(dist: importlib.metadata.Distribution, target: Path) -> Component:
    if not dist.files:
        raise BuildError(f"{dist.metadata['Name']}: no file list (RECORD).")
    component = Component(dist.metadata["Name"], dist.version, python_license(dist), "resources/python")
    for entry in dist.files:
        parts = entry.parts
        if ".." in parts or entry.is_absolute():
            continue  # console scripts outside site-packages
        if "__pycache__" in parts or "tests" in parts[:-1] or entry.suffix in (".pyc", ".pyo", ".whl"):
            continue
        in_info = parts[0].endswith(".dist-info")
        if in_info and entry.name in DIST_INFO_SKIP:
            continue
        source = Path(dist.locate_file(entry))
        if not source.is_file():
            raise BuildError(f"{component.name}: {entry} is listed in RECORD but missing.")
        pk.copy_file(source, target.joinpath(*parts))
        if LICENSE_FILE.match(entry.name) and entry.suffix not in (".py", ".pyi", ".pyd"):
            component.texts.append((str(entry).replace("\\", "/"), read_text(source)))
        elif in_info and entry.name.endswith(".cyclonedx.json"):
            component.remark = sbom_remark(source)
    # The main license first, texts of bundled parts after it.
    component.texts.sort(key=lambda item: (".dist-info/" not in item[0], item[0]))
    if not any(".dist-info/" in name for name, _ in component.texts):
        raise BuildError(f"{component.name} {component.version} has no license text in its .dist-info folder.")
    return component


def sbom_remark(path: Path) -> str:
    items = []
    for part in json.loads(path.read_text(encoding="utf-8")).get("components", []):
        names = [entry.get("expression") or entry.get("license", {}).get("id") or "?"
                 for entry in part.get("licenses", [])]
        items.append(f"  {part['name']} {part.get('version', '')}: {', '.join(names) or 'not declared'}")
    return ("Compiled from these Rust crates, including build-time ones "
            "(from the bill of materials in the package):\n" + "\n".join(sorted(items)))


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return text.replace("\r\n", "\n").rstrip() + "\n"


def stage_python(target: Path) -> list[Component]:
    base = pk.python_base_prefix()
    version = f"{sys.version_info.major}{sys.version_info.minor}"
    for name in ("python.exe", "python3.dll", f"python{version}.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        if not (base / name).is_file():
            raise BuildError(f"The base Python installation has no {name}.")
        pk.copy_file(base / name, target / name)
    for rel, source in pk.iter_files(base / "DLLs"):
        if not DLLS_SKIP.match(rel):
            pk.copy_file(source, target / "DLLs" / rel)
    pk.copy_tree_filtered(base / "Lib", target / "Lib", skip_dir_names=STDLIB_SKIP_DIRS,
                          skip_names=STDLIB_SKIP_FILES, skip_suffixes=(".pyc", ".pyo"))
    site = target / "Lib" / "site-packages"
    return [copy_python_dist(dist, site) for dist in python_closure()]


# ---------------------------------------------------------------- npm packages


def npm_component(lock: dict[str, dict], key: str, where: str) -> Component:
    folder = REPO / key
    manifest = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    declared = manifest.get("license") or lock.get(key, {}).get("license") or "not declared"
    if isinstance(declared, dict):
        declared = declared.get("type", "not declared")
    component = Component(manifest["name"], manifest["version"], str(declared), where)
    for item in sorted(folder.iterdir()):
        if item.is_file() and LICENSE_FILE.match(item.name) and item.suffix not in (".js", ".ts"):
            component.texts.append((item.name, read_text(item)))
    if not component.texts:
        raise BuildError(f"npm package {component.name} {component.version} has no license text.")
    return component


def stage_node_modules(lock: dict[str, dict], target: Path) -> list[Component]:
    components = []
    for key in sorted(pk.resolve_module_closure(REPO, lock, pk.MAIN_MODULE_ROOTS)):
        destination = target / Path(key).relative_to("node_modules")
        for rel, source in pk.iter_files(REPO / key):
            parts = rel.split("/")
            # Nested packages have an entry of their own in the lock file.
            if "node_modules" in parts or "tests" in parts[:-1] or rel.endswith((".map", ".log")):
                continue
            pk.copy_file(source, destination / rel)
        components.append(npm_component(lock, key, "resources/app/node_modules"))
    return components


def renderer_components(lock: dict[str, dict]) -> list[Component]:
    """Packages that are compiled into the bundle of the interface."""
    pattern = re.compile(r"""(?:^\s*import\s*|\bfrom\s*|\bimport\s*\(\s*)['"]([\w@./:-]+)['"]""", re.M)
    roots = set()
    for path in sorted((REPO / "apps" / "desktop" / "renderer").rglob("*")):
        if path.suffix not in (".ts", ".tsx"):
            continue
        for name in pattern.findall(path.read_text(encoding="utf-8")):
            if name.startswith((".", "/", "node:")):
                continue
            parts = name.split("/")
            roots.add("/".join(parts[:2]) if name.startswith("@") else parts[0])
    where = "renderer bundle"
    keys = sorted(pk.resolve_module_closure(REPO, lock, tuple(sorted(roots))))
    components = [npm_component(lock, key, where) for key in keys]
    # Vite adds a small loader of its own to the bundle.
    bundles = (REPO / "apps" / "desktop" / "dist" / "assets").glob("*.js")
    if any("modulepreload" in path.read_text(encoding="utf-8") for path in bundles):
        vite = npm_component(lock, "node_modules/vite", where)
        # The rest of the file covers the tool itself, which is not shipped.
        vite.texts = [(name, text.split("# Licenses of bundled dependencies")[0].rstrip() + "\n")
                      for name, text in vite.texts]
        vite.remark = "Only the module preload helper that Vite writes into the bundle."
        components.append(vite)
    return components


# ---------------------------------------------------------------- staging


def stage_electron(app: Path, version: str, rcedit: Path | None) -> str:
    source = REPO / "node_modules" / "electron" / "dist"
    if not (source / "electron.exe").is_file():
        raise BuildError("node_modules/electron/dist is missing; run npm ci first.")
    for name in ("LICENSE", "LICENSES.chromium.html", "version"):
        if not (source / name).is_file():
            raise BuildError(f"Electron's {name} is missing.")
    for rel, path in pk.iter_files(source):
        if rel == "resources/default_app.asar":
            continue
        pk.copy_file(path, app / (APP_EXE if rel == "electron.exe" else rel))
    if rcedit is None:
        log("WARNING: no rcedit, the program keeps the icon and the version data of Electron")
    else:
        command = [str(rcedit), str(app / APP_EXE),
                   "--set-icon", str(INSTALLER_DIR / "icon.ico"),
                   "--set-file-version", version, "--set-product-version", version]
        for key, value in (("FileDescription", APP_NAME), ("ProductName", APP_NAME),
                           ("CompanyName", COMPANY), ("LegalCopyright", COPYRIGHT),
                           ("OriginalFilename", APP_EXE), ("InternalName", APP_NAME)):
            command += ["--set-version-string", key, value]
        result = run(command)
        if result.returncode:
            raise BuildError(f"rcedit failed: {(result.stderr or result.stdout).strip()}")
    return (source / "version").read_text(encoding="utf-8").strip()


def stage_app(target: Path, manifest: dict) -> None:
    trimmed = {key: manifest[key] for key in ("name", "version", "description", "main", "type", "license")}
    target.mkdir(parents=True, exist_ok=True)
    (target / "package.json").write_text(json.dumps(trimmed, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8", newline="\n")
    pk.copy_file(REPO / "LICENSE", target / "LICENSE")
    pk.copy_file(REPO / "scripts" / "local-tools.mjs", target / "scripts" / "local-tools.mjs")
    skip = frozenset({"__pycache__", "tests", ".pytest_cache", ".ruff_cache"})
    # engine/schemas: read at run time by foley_engine.lib.media and .render_media.
    for folder in ("apps/desktop/main", "apps/desktop/preload", "apps/desktop/dist",
                   "engine/foley_engine", "engine/contracts", "engine/schemas"):
        pk.copy_tree_filtered(REPO / folder, target / folder, skip_dir_names=skip,
                              skip_suffixes=(".pyc", ".pyo", ".log", ".map"))


# ---------------------------------------------------------------- bytecode


def compile_bytecode(app: Path) -> None:
    """Add the bytecode of the standard library, the packages and the engine.

    The app runs Python with -B because it must not write into its own folder.
    Without bytecode in the package every start would compile SciPy again. The
    files carry a hash that is never checked against the source, so they stay
    valid whatever time stamps the installer gives them, and a source path
    relative to the installation folder.
    """
    python = app / "resources" / "python" / "python.exe"
    folders = [app / "resources" / "python" / "Lib", app / "resources" / "app" / "engine" / "foley_engine"]
    jobs = str(max(1, min(8, (os.cpu_count() or 2) // 2)))
    result = run([str(python), "-B", "-s", "-E", "-W", "ignore", "-m", "compileall", "-q", "-f", "-j", jobs,
                  "--invalidation-mode", "unchecked-hash", "-s", str(app), *map(str, folders)],
                 cwd=app, env=clean_environment(), timeout=3600)
    # Exit code 1 means that some files did not compile; they are listed below.
    if result.returncode not in (0, 1):
        raise BuildError(f"compileall failed:\n{result.stderr.strip()}")

    sources, missing, stale = 0, [], []
    for folder in folders:
        for source in sorted(folder.rglob("*.py")):
            sources += 1
            rel = source.relative_to(app)
            cached = source.parent / "__pycache__" / f"{source.stem}.{sys.implementation.cache_tag}.pyc"
            if not cached.is_file():
                missing.append(rel.as_posix())
                continue
            data = cached.read_bytes()
            # Flags 1: hash-based, not checked. The path must be the neutral one.
            if data[4:8] != b"\x01\0\0\0" or Path(marshal.loads(data[16:]).co_filename) != rel:
                stale.append(rel.as_posix())
    if stale:
        raise BuildError(f"{len(stale)} bytecode files have the wrong mode or source path, e.g. {stale[0]}")
    log(f"bytecode: {sources - len(missing)} of {sources} source files compiled, {len(missing)} failed")
    for rel in missing:
        log(f"  not compiled: {rel}")
    if any(rel.startswith("resources/app/") for rel in missing) or len(missing) > sources // 100:
        details = (result.stdout + result.stderr).strip()[-2000:]
        raise BuildError(f"The engine or too many library files do not compile:\n{details}")


def snapshot(app: Path) -> dict[str, tuple[int, int]]:
    listing = {}
    for path in app.rglob("*"):
        state = path.stat()
        listing[path.relative_to(app).as_posix()] = (state.st_size, state.st_mtime_ns)
    return listing


# ---------------------------------------------------------------- checks of the stage


def clean_environment() -> dict[str, str]:
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    env = {"SYSTEMROOT": root, "PATH": str(Path(root) / "System32")}
    for name in ("TEMP", "TMP"):
        if name in os.environ:
            env[name] = os.environ[name]
    return env


PYTHON_CHECK = """
import asyncio, ctypes, hashlib, json, multiprocessing, os, sqlite3, subprocess, sys, unittest, zipfile
import numpy, scipy, scipy.signal, scipy.fft, scipy.ndimage, scipy.stats, scipy.optimize, scipy.io.wavfile, jsonschema
root = os.path.normcase(sys.argv[1])
outside = [p for p in sys.path if p and not os.path.normcase(p).startswith(root)
           and os.path.normcase(p) != os.path.normcase(os.getcwd())]
assert not outside and os.path.normcase(sys.prefix) == root, 'the interpreter looks outside its own folder'
hashlib.sha256(b'').hexdigest()
child = multiprocessing.get_context('spawn').Process(target=os.getpid)
child.start(); child.join(300)
assert child.exitcode == 0, 'multiprocessing'
assert abs(numpy.linalg.det(numpy.eye(3)) - 1) < 1e-9
print(json.dumps({'python': sys.version.split()[0], 'numpy': numpy.__version__, 'scipy': scipy.__version__,
                  'sqlite': sqlite3.sqlite_version}))
"""


def check_python(app: Path) -> dict[str, str]:
    python = app / "resources" / "python" / "python.exe"
    engine = app / "resources" / "app" / "engine"
    flags = [str(python), "-B", "-s", "-E"]
    result = run([*flags, "-c", PYTHON_CHECK, str(python.parent)], cwd=engine, env=clean_environment())
    if result.returncode:
        raise BuildError(f"The staged Python fails its import check:\n{result.stderr.strip()}")
    info = json.loads(result.stdout.strip().splitlines()[-1])
    log(f"check: staged Python {info['python']}, numpy {info['numpy']}, scipy {info['scipy']}, "
        f"SQLite {info['sqlite']}")
    if info["sqlite"] != sqlite3.sqlite_version:
        raise BuildError(f"The staged SQLite is {info['sqlite']}, the development one {sqlite3.sqlite_version}.")
    result = run([*flags, "-m", "foley_engine", "--help"], cwd=engine, env=clean_environment())
    if result.returncode:
        raise BuildError(f"The staged engine does not start:\n{result.stderr.strip()}")
    log("check: staged engine answers --help")
    return info


def check_node(app: Path) -> None:
    """Load the npm packages with the staged program running as plain Node."""
    names = ["ajv/dist/2020.js", *(name for name in pk.MAIN_MODULE_ROOTS if name != "ajv")]
    code = f"for (const name of {json.dumps(names)}) await import(name); console.log('loaded');"
    result = run([str(app / APP_EXE), "--input-type=module", "-e", code], cwd=app / "resources" / "app",
                 env={**clean_environment(), "ELECTRON_RUN_AS_NODE": "1"})
    if result.returncode or "loaded" not in result.stdout:
        raise BuildError(f"The staged npm packages do not load:\n{result.stderr.strip()}")
    log("check: staged npm packages load in the staged Electron")


def scan_for_private_data(app: Path) -> None:
    """Fail if a file names this user, this computer or a private folder of it."""
    def encoded(text: str) -> list[bytes]:
        return [text.lower().encode("utf-8"), text.lower().encode("utf-16-le")]

    generic = {"user", "admin", "administrator", "root", "runneradmin", "localhost", ""}
    needles: dict[bytes, str] = {}
    for label, value in (("user name", os.environ.get("USERNAME", "")), ("home folder", Path.home().name),
                         ("host name", socket.gethostname())):
        if value.lower() not in generic:
            needles.update(dict.fromkeys(encoded(value), label))
    for label, folder in (("project folder", REPO), ("Python folder", pk.python_base_prefix())):
        for text in (str(folder), folder.as_posix(), str(folder).replace("\\", "\\\\")):
            needles.update(dict.fromkeys(encoded(text), label))
    users = re.compile(rb":[\\/]{1,2}users[\\/]{1,2}([^\\/\"'\s]{1,40})")
    # Occurrences in published packages: the build machines of NumPy, SciPy and
    # the standalone Python (names of debug files inside its programs), and
    # examples in comments of the standard library.
    known = {b"runneradmin", b"administrator", b"admini~1", b"barney"}

    problems, accepted = [], {}
    for rel, path in pk.iter_files(app):
        data = path.read_bytes().lower()
        for needle, label in needles.items():
            if needle in data or needle in rel.lower().encode("utf-8"):
                problems.append(f"{rel}: {label}")
        for name in set(users.findall(data)) | set(users.findall(data.replace(b"\0", b""))):
            if name in known or name.startswith(b"<"):
                accepted.setdefault(name.decode("ascii", "replace"), []).append(rel)
            else:
                problems.append(f"{rel}: path below Users ({name.decode('ascii', 'replace')})")
    if problems:
        raise BuildError("Private data in the package:\n  " + "\n  ".join(sorted(set(problems))))
    log("check: no user name, host name or local path of this computer in the package")
    for name, files in sorted(accepted.items()):
        log(f"  accepted: Users\\{name} in {len(files)} published files, e.g. {files[0]}")


# ---------------------------------------------------------------- licenses

README = """Licenses in this package
========================

Foley Sound Studio {version} is a package of several programs and libraries,
each under its own license.

Foley Sound Studio
    The program's own code: resources/app/apps, resources/app/engine and
    resources/app/scripts. MIT License, see Foley-Sound-Studio-LICENSE.txt.
    Source code: https://github.com/Ceegore/foleyCutter

Electron {electron}
    "{exe}" and the libraries next to it. MIT License, see the file LICENSE in
    the installation folder. Electron contains Chromium, Node.js and many
    other components; their licenses are in LICENSES.chromium.html in the
    installation folder. One of them is ffmpeg.dll, Chromium's build of the
    FFmpeg libraries, under the GNU Lesser General Public License 2.1 or
    later. It is a separate file that can be replaced; its source code is part
    of the source code of Electron and Chromium (https://github.com/electron/electron,
    https://chromium.googlesource.com/chromium/third_party/ffmpeg).

Python {python}
    resources/python. Python Software Foundation License, see
    Python-LICENSE.txt. The runtime contains OpenSSL, SQLite, expat, libffi,
    zlib, bzip2, liblzma and libmpdec; their licenses are in
    Python-bundled-LICENSES.txt and Python-LICENSE.txt.

Python packages (NumPy, SciPy, jsonschema and others)
    resources/python/Lib/site-packages. See THIRD-PARTY-NOTICES.txt. The
    libraries that NumPy and SciPy bring along contain parts of the GCC
    runtime (GPL 3 with the GCC Runtime Library Exception) and, in NumPy,
    libquadmath (GNU LGPL 2.1 or later); the notices name the sources. The text
    of the LGPL 2.1 is also part of LICENSES.chromium.html.

JavaScript packages
    resources/app/node_modules, and the ones compiled into the interface in
    resources/app/apps/desktop/dist. See THIRD-PARTY-NOTICES.txt.

NOT included: the FFmpeg programs
    The programs ffmpeg.exe and ffprobe.exe, which Foley Sound Studio needs to
    read and write media files, are not part of this package. The program uses
    the copy that is installed on the computer. That copy has a license of its
    own.
"""

README_ADDITIONAL = """
Further notices
    ADDITIONAL-NOTICES.txt holds license texts of components that are compiled
    into SciPy and rpds-py but not named in the packages themselves.
"""


def runtime_components(electron: str) -> list[Component]:
    base = pk.python_base_prefix()
    return [
        Component("Electron", electron, "MIT", "installation folder", remark="License text: LICENSE"),
        Component("Chromium, Node.js and others", "as in Electron", "various, see LICENSES.chromium.html",
                  "installation folder", remark="License texts: LICENSES.chromium.html"),
        Component("Python", platform.python_version(), "PSF-2.0", "resources/python",
                  [("LICENSE.txt", read_text(base / "LICENSE.txt"))]),
        Component("OpenSSL (in Python)", ssl.OPENSSL_VERSION.split()[1], "Apache-2.0", "resources/python"),
        Component("SQLite (in Python)", sqlite3.sqlite_version, "public domain", "resources/python"),
    ]


def write_licenses(app: Path, version: str, electron: str, packages: list[Component]) -> None:
    folder = app / "licenses"
    folder.mkdir()
    python_license_file = pk.python_base_prefix() / "LICENSE.txt"
    if not python_license_file.is_file():
        raise BuildError("The base Python installation has no LICENSE.txt.")
    pk.copy_file(REPO / "LICENSE", folder / "Foley-Sound-Studio-LICENSE.txt")
    pk.copy_file(python_license_file, folder / "Python-LICENSE.txt")
    pk.copy_file(INSTALLER_DIR / "python-bundled-licenses.txt", folder / "Python-bundled-LICENSES.txt")
    readme = README.format(version=version, electron=electron, python=platform.python_version(), exe=APP_EXE)
    additional = INSTALLER_DIR / "additional-notices.txt"
    if additional.is_file():
        (folder / "ADDITIONAL-NOTICES.txt").write_text(read_text(additional), encoding="utf-8", newline="\r\n")
        readme += README_ADDITIONAL
    log(f"licenses: additional-notices.txt {'included' if additional.is_file() else 'not present, skipped'}")
    (folder / "README.txt").write_text(readme, encoding="utf-8", newline="\r\n")

    line = "=" * 78
    out = [f"Third-party notices for {APP_NAME} {version}", "",
           "Generated from the packages in this installation. Electron, Chromium and",
           "Python have files of their own, see README.txt.", "", "Contents", ""]
    out += [f"  {c.name} {c.version} ({c.license}) - {c.where}" for c in packages]
    for component in packages:
        out += ["", line, f"{component.name} {component.version}", f"License: {component.license}",
                f"Used in: {component.where}", line]
        if component.remark:
            out += ["", component.remark]
        for name, text in component.texts:
            out += ["", f"--- {name} ---", "", text.rstrip()]
    (folder / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\r\n")


def print_licenses(components: list[Component]) -> None:
    log("\nComponents and declared licenses")
    width = max(len(c.name) + len(c.version) for c in components) + 2
    for c in components:
        log(f"  {(c.name + ' ' + c.version).ljust(width)} {c.license}  [{c.where}]")
    log("\nTo review (declared license not on the permissive list, or copyleft named in a notice)")
    for c in components:
        tokens = re.split(r"\s+(?:OR|AND)\s+|[()]", c.license, flags=re.I)
        if any(t.strip() and t.strip().upper() not in PERMISSIVE for t in tokens):
            log(f"  {c.name} {c.version}: declared {c.license}")
        for name, text in c.texts:
            for number, row in enumerate(text.splitlines(), 1):
                if re.match(r"\s*License:", row) and COPYLEFT.search(row):
                    log(f"  {c.name} {c.version}: {name} line {number}: {row.strip()}")


def write_license_page(work: Path) -> tuple[Path, Path]:
    notes = {
        "en": "This package also contains Electron, Chromium, Python, NumPy, SciPy and other components under "
              "their own licenses; the texts are in the folder \"licenses\" of the installation. The FFmpeg "
              "programs (ffmpeg.exe and ffprobe.exe) are not included and must be present on this computer.",
        "de": "Dieses Paket enthält außerdem Electron, Chromium, Python, NumPy, SciPy und weitere Bestandteile "
              "unter ihren eigenen Lizenzen; die Texte liegen im Ordner \"licenses\" der Installation. Die "
              "FFmpeg-Programme (ffmpeg.exe und ffprobe.exe) sind nicht enthalten und müssen auf diesem "
              "Computer vorhanden sein.",
    }
    # The page wraps lines itself, so join the lines of each paragraph.
    paragraphs = [" ".join(p.split()) for p in read_text(REPO / "LICENSE").strip().split("\n\n")]
    paths = []
    for language, note in notes.items():
        path = work / f"license-{language}.txt"
        path.write_text("\n\n".join([*paragraphs, note]) + "\n", encoding="utf-8-sig", newline="\r\n")
        paths.append(path)
    return paths[0], paths[1]


# ---------------------------------------------------------------- installer


def compile_installer(makensis: Path, app: Path, work: Path, version: str, version4: str, size: int) -> Path:
    root_files = work / "root-files.nsh"
    names = sorted(p.name for p in app.iterdir() if p.is_file())
    folders = sorted(p.name for p in app.iterdir() if p.is_dir())
    if folders != ["licenses", "locales", "resources"]:
        raise BuildError(f"Unexpected folders in the package: {folders}; installer.nsi must know all of them.")
    if any("$" in name or '"' in name for name in names):
        raise BuildError("A file name contains a character with a meaning in NSIS.")
    root_files.write_text("!macro DeleteRootFiles\n"
                          + "".join(f'  Delete "$INSTDIR\\{name}"\n' for name in names)
                          + "!macroend\n", encoding="utf-8", newline="\n")
    license_en, license_de = write_license_page(work)
    # Not "setup.exe": Windows loads compatibility shims into programs of that name.
    target = work / "Foley-Sound-Studio-Setup.exe"
    defines = {
        "VERSION": version, "VERSION4": version4, "STAGE": app, "OUTFILE": target,
        "ICON": INSTALLER_DIR / "icon.ico", "LICENSE_EN": license_en, "LICENSE_DE": license_de,
        "ROOT_FILES": root_files, "SIZE_KB": (size + 1023) // 1024,
    }
    env = {key: value for key, value in os.environ.items() if key.upper() not in ("NSISDIR", "NSISCONFDIR")}
    result = run([str(makensis), "/V3", "/INPUTCHARSET", "UTF8",
                  *(f"/D{key}={value}" for key, value in defines.items()),
                  str(INSTALLER_DIR / "installer.nsi")], env=env, timeout=4 * 3600)
    output = result.stdout + result.stderr
    for row in output.splitlines():
        if "warning" in row.lower():
            log("makensis: " + row.strip())
    if result.returncode or not target.is_file():
        raise BuildError("makensis failed:\n" + "\n".join(output.splitlines()[-25:]))
    return target


def build(args: argparse.Namespace) -> None:
    started = time.monotonic()
    if sys.platform != "win32" or sys.maxsize <= 2**32:
        raise BuildError("The installer can only be built with a 64-bit Python on Windows.")
    manifest = json.loads((REPO / "package.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:[-+][0-9A-Za-z.+-]+)?", version)
    if not match:
        raise BuildError(f"Unusable version in package.json: {version}")
    version4 = ".".join(match.groups()) + ".0"
    if not (REPO / "apps" / "desktop" / "dist" / "index.html").is_file():
        raise BuildError("apps/desktop/dist/index.html is missing. Run `npm run renderer:build` first.")
    if not (INSTALLER_DIR / "icon.ico").is_file():
        raise BuildError("scripts/installer/icon.ico is missing. Run scripts/installer/make_icon.py.")

    makensis = find_tool("makensis", args.makensis, "MAKENSIS", ("nsis/nsis-*/Bin/makensis.exe",))
    if makensis is None and not args.stage_only:
        raise BuildError("makensis.exe (NSIS 3) was not found. Install NSIS, or name the file with "
                         "--makensis or the environment variable MAKENSIS.")
    rcedit = find_tool("rcedit", args.rcedit, "RCEDIT",
                       ("winCodeSign/winCodeSign-*/rcedit-x64.exe", "winCodeSign/*/rcedit-x64.exe",
                        "winCodeSign/rcedit-x64.exe"))
    if rcedit is None and not args.allow_default_icon:
        raise BuildError("rcedit was not found. Name the file with --rcedit or the environment variable RCEDIT, "
                         "or accept Electron's icon and version data with --allow-default-icon.")

    if args.stage:
        stage = args.stage.resolve()
        if stage.exists() and (not stage.is_dir() or any(stage.iterdir())):
            raise BuildError("The stage folder exists and is not empty.")
    else:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        stage = REPO / "out" / "exe-stage" / f"{version}-{stamp}"
    created = not stage.exists()
    stage.mkdir(parents=True, exist_ok=True)
    app, work = stage / "app", stage / "work"
    app.mkdir()
    work.mkdir()
    try:
        commit, dirty = git_state()
        log(f"{APP_NAME} {version}, commit {commit or 'unknown'}{' with local changes' if dirty else ''}")
        lock = pk.load_lock_packages(REPO / "package-lock.json")
        electron = stage_electron(app, version, rcedit)
        log(f"staged: Electron {electron}")
        stage_app(app / "resources" / "app", manifest)
        packages = stage_python(app / "resources" / "python")
        log(f"staged: Python {platform.python_version()} with {len(packages)} packages")
        npm = stage_node_modules(lock, app / "resources" / "app" / "node_modules")
        renderer = renderer_components(lock)
        log(f"staged: {len(npm)} npm packages; {len(renderer)} more in the bundle of the interface")
        packages += npm + renderer
        write_licenses(app, version, electron, packages)

        compile_bytecode(app)
        before = snapshot(app)
        info = check_python(app)
        check_node(app)
        after = snapshot(app)
        changed = sorted(rel for rel in before.keys() | after.keys() if before.get(rel) != after.get(rel))
        if changed:
            raise BuildError(f"Running the package changed {len(changed)} entries in it, e.g. {changed[0]}")
        log(f"check: these runs changed none of the {len(before)} files and folders")
        scan_for_private_data(app)
        files = [(rel, path.stat().st_size) for rel, path in pk.iter_files(app)]
        unwanted = [rel for rel, _ in files
                    if re.search(r"(^|/)(ffmpeg|ffprobe)\.exe$", rel, re.I)]
        if unwanted:
            raise BuildError(f"These files must not be in the package: {unwanted[:5]}")
        longest = max((rel for rel, _ in files), key=len)
        if len(longest) > MAX_RELATIVE_PATH:
            raise BuildError(f"Path too long for Windows below a normal install folder: {longest}")
        size = sum(n for _, n in files)
        log(f"staged: {len(files)} files, {size} bytes; longest path {len(longest)} characters")
        if args.stage_only:
            print_licenses(runtime_components(electron) + packages)
            log(f"\nstopped before the installer (--stage-only) after {time.monotonic() - started:.0f} s")
            return

        log("compiling the installer (solid LZMA, this takes several minutes)")
        setup = compile_installer(makensis, app, work, version, version4, size)
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        name = f"Foley-Sound-Studio-Setup-{version}.exe"
        digest = pk.sha256_file_streamed(setup)
        setup_size = setup.stat().st_size
        shutil.copyfile(setup, output / (name + ".part"))
        os.replace(output / (name + ".part"), output / name)
        (output / (name + ".sha256")).write_text(f"{digest}  {name}\n", encoding="ascii", newline="\n")
        components = runtime_components(electron) + packages
        (output / "build-info.json").write_text(json.dumps({
            "version": version, "commit": commit, "local_changes": dirty,
            "built_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "installer": name, "installer_bytes": setup_size, "installer_sha256": digest,
            "staged_files": len(files), "staged_bytes": size,
            "sqlite": info["sqlite"],
            "components": [{"name": c.name, "version": c.version, "license": c.license, "where": c.where}
                           for c in components],
        }, indent=2) + "\n", encoding="utf-8", newline="\n")
        print_licenses(components)
        log(f"\n{name}\n  {setup_size} bytes\n  SHA-256 {digest}\n  built in {time.monotonic() - started:.0f} s")
    finally:
        if args.keep_stage:
            log("stage kept: " + (stage.relative_to(REPO).as_posix() if stage.is_relative_to(REPO) else stage.name))
        else:
            # Only the two folders made above, and the stage folder if it is ours.
            shutil.rmtree(app, ignore_errors=True)
            shutil.rmtree(work, ignore_errors=True)
            if created:
                try:
                    stage.rmdir()
                except OSError:
                    log("WARNING: the stage folder could not be removed completely")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="build_exe.py", description="Build the Windows installer, offline.")
    parser.add_argument("--output", type=Path, default=REPO / "out" / "release", help="default: out/release")
    parser.add_argument("--stage", type=Path, help="empty or new folder; default: a new one in out/exe-stage")
    parser.add_argument("--makensis", help="path of makensis.exe")
    parser.add_argument("--rcedit", help="path of rcedit.exe")
    parser.add_argument("--allow-default-icon", action="store_true", help="build without rcedit")
    parser.add_argument("--stage-only", action="store_true",
                        help="stage and check the application, but do not compile the installer")
    parser.add_argument("--keep-stage", action="store_true", help="do not delete the staged application")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        build(args)
    except (BuildError, pk.PackageError, subprocess.TimeoutExpired, OSError) as error:
        print(f"BUILD FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
