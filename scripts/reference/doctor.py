"""Read-only toolchain diagnosis. Run only explicitly trusted local tools; no installs or approvals."""
import argparse
import importlib
import importlib.metadata as md
import json
import os
import platform
from pathlib import Path
import re
import shutil
import sqlite3
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from helpers.contracts import sha256_file

TOOLS = {'node': ['--version'], 'ffmpeg': ['-version'], 'ffprobe': ['-version'],
         'electron': ['--version']}


def sqlite_fix_candidate(version):
    """Version-only screen, not proof of patch provenance or current support."""
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        return False
    v = tuple(map(int, version.split('.')))
    return v >= (3, 51, 3) or v[:2] == (3, 50) and v[2] >= 7 or v[:2] == (3, 44) and v[2] >= 6


def ffmpeg_flags(text):
    conf = next((line for line in text.splitlines() if line.strip().startswith('configuration:')), None)
    if conf is None:
        return 'unknown'
    flags = set(re.findall(r'(?<!\S)--[\w-]+(?=\s|$)', conf))
    if '--enable-nonfree' in flags:
        return 'nonfree_blocked'
    if '--enable-gpl' in flags:
        return 'gpl_review_required'
    return 'lgpl_candidate_review_required'


def executable(value):
    if not value:
        return None
    p = Path(value)
    if not p.is_absolute():
        raise ValueError('ABSOLUTE_TOOL_PATH_REQUIRED')
    # Preserve the selected launcher path: resolving a venv Python symlink
    # can silently select the base interpreter and lose its package environment.
    p.resolve(strict=True)
    if not p.is_file() or (os.name == 'nt' and p.suffix.lower() != '.exe'):
        raise ValueError('EXECUTABLE_REQUIRED')
    return p


def run_tool(path, args, log):
    # Fixed version/config arguments only. No shell, no user-supplied command string.
    with log.open('xb') as f:
        result = subprocess.run([str(path), *args], cwd=log.parent, stdin=subprocess.DEVNULL,
                                stdout=f, stderr=subprocess.STDOUT, timeout=20, check=False)
    if log.stat().st_size > 2**20:
        raise ValueError('TOOL_LOG_LIMIT')
    return result.returncode, log.read_text(encoding='utf-8', errors='replace')


def probe_tools(paths, out):
    found = {}
    for name, args in TOOLS.items():
        value = paths.get(name)
        if not value:
            found[name] = {'status': 'missing'}
            continue
        try:
            path = executable(value)
            before = sha256_file(path)
            code, text = run_tool(path, args, out / f'{name}.log')
            item = {'path': str(path), 'sha256': before, 'version_line': text.splitlines()[0] if text else '',
                    'exit_code': code, 'status': 'observed' if code == 0 else 'failed'}
            if name in ('ffmpeg', 'ffprobe'):
                item['build_screen'] = ffmpeg_flags(text)
                for flag in ('-buildconf', '-L'):
                    rc, _ = run_tool(path, [flag], out / f'{name}{flag}.log')
                    if rc: item['status'] = 'failed'
            if sha256_file(path) != before:
                item['status'] = 'changed'
            found[name] = item
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            found[name] = {'status': 'failed', 'error': type(exc).__name__ + ': ' + str(exc)}
    return found


def collect(out, paths):
    tools = probe_tools(paths, out)
    dependencies = {}
    for name in ('numpy', 'scipy', 'jsonschema'):
        try:
            module = importlib.import_module(name)
            dependencies[name] = {'version': md.version(name), 'path': str(module.__file__), 'status': 'imported'}
        except Exception as exc:
            dependencies[name] = {'status': 'failed', 'error': type(exc).__name__}
    # Actual library loaded by this interpreter, not a separately installed SQLite CLI.
    with sqlite3.connect(':memory:') as con:
        source_id = con.execute('select sqlite_source_id()').fetchone()[0]
    py = Path(sys.executable)
    windows_x64 = platform.system() == 'Windows' and platform.machine().lower() in ('amd64', 'x86_64') and struct.calcsize('P') == 8
    ref = all(tools[k]['status'] == 'observed' for k in ('node', 'ffmpeg', 'ffprobe')) and all(v['status'] == 'imported' for v in dependencies.values())
    issues = []
    if not windows_x64: issues.append('WINDOWS_X64_NOT_OBSERVED')
    if sys.version_info < (3, 12): issues.append('PYTHON_TOO_OLD')
    if not sqlite_fix_candidate(sqlite3.sqlite_version): issues.append('SQLITE_WAL_FIX_NOT_EVIDENCED')
    if tools['electron']['status'] != 'observed': issues.append('ELECTRON_NOT_OBSERVED')
    for k in ('ffmpeg','ffprobe'):
        if tools[k].get('build_screen') != 'lgpl_candidate_review_required': issues.append(k.upper()+'_BUILD_REVIEW_REQUIRED')
    if not ref: issues.append('REFERENCE_PREREQUISITES_MISSING')
    issues += ['LICENSE_REVIEW_NOT_PERFORMED', 'PACKAGED_RUNTIME_NOT_VERIFIED', 'WINDOWS_GUI_NOT_TESTED']
    return {'scope': 'observations only; no tool, license or release approval', 'platform': platform.platform(),
            'windows_x64': windows_x64, 'python': {'path': str(py), 'sha256': sha256_file(py), 'version': sys.version},
            'sqlite': {'version': sqlite3.sqlite_version, 'source_id': source_id, 'wal_fix_version_candidate': sqlite_fix_candidate(sqlite3.sqlite_version)},
            'disk_free_bytes': shutil.disk_usage(out).free, 'tools': tools, 'dependencies': dependencies,
            'reference_prerequisites_observed': ref, 'production_approved': False, 'production_blockers_or_unverified': issues}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True)
    for key in TOOLS: p.add_argument('--'+key)
    p.add_argument('--execute-approved-tools', action='store_true', required=True)
    a = p.parse_args(); out = a.out.resolve(); out.mkdir(parents=True, exist_ok=False)
    report = collect(out, {k: getattr(a,k) for k in TOOLS})
    (out/'doctor.json').write_text(json.dumps(report,indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'reference_prerequisites_observed': report['reference_prerequisites_observed'], 'production_approved': False, 'report': str(out/'doctor.json')}))
    return 0 if report['reference_prerequisites_observed'] else 2


if __name__ == '__main__': raise SystemExit(main())
