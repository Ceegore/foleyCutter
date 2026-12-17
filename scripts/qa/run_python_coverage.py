#!/usr/bin/env python3
"""Run the full Python suite under branch coverage across all processes.

Why a generated config: the engine's ``lib`` directory is an implicit
namespace package without ``__init__.py``.  ``coverage.py`` therefore does not
scan it recursively when the source is named as a module.  A relative
directory source also resolves differently in child processes whose cwd is
``engine/``.  This runner therefore writes an absolute multi-directory
config, hooks ``sitecustomize`` only for the test processes, combines all
parallel data files, and verifies that every package source file appears in
the report.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "engine"
SOURCES = (ENGINE / "foley_engine", ENGINE / "foley_engine" / "lib")
HOOK = REPO / "scripts" / "qa" / "coverage_site"
# QA tooling must stay outside the product venv: scripts/package.py copies
# .venv/Lib/site-packages into the runtime package. Install coverage here:
#   uv pip install --python .venv/Scripts/python.exe --target .local/qa/coverage-lib \
#       --no-deps coverage==7.18.0
COVERAGE_LIB = REPO / ".local" / "qa" / "coverage-lib"
FUNCTIONS_TOOL = REPO / "scripts" / "qa" / "coverage_functions.py"


def _run(cmd: list[str], *, env: dict[str, str], log: Path) -> int:
    with log.open("w", encoding="utf-8", errors="replace") as out:
        result = subprocess.run(cmd, cwd=REPO, env=env, stdout=out,
                                stderr=subprocess.STDOUT, text=True)
    return result.returncode


def _write_config(path: Path) -> None:
    sources = "\n".join("    " + str(source).replace("\\", "/") for source in SOURCES)
    path.write_text(
        "[run]\n"
        "branch = True\n"
        "parallel = True\n"
        "source =\n"
        f"{sources}\n\n"
        "[report]\n"
        "precision = 2\n"
        "show_missing = True\n"
        "skip_covered = False\n"
        "exclude_lines =\n"
        "    pragma: no cover\n"
        "    if TYPE_CHECKING:\n"
        "    if __name__ == .__main__.:\n",
        encoding="utf-8",
    )


def _source_files() -> set[str]:
    files: set[str] = set()
    for root in SOURCES:
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            files.add(str(path.resolve()).casefold())
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="latest",
                        help="directory name below .local/qa/coverage")
    parser.add_argument("--replace", action="store_true",
                        help="replace an existing cycle directory")
    parser.add_argument("--no-tests", action="store_true",
                        help="only combine/report existing data")
    parser.add_argument("--pytest-target", nargs="+",
                        default=["engine/tests", "scripts/test_toolchain.py",
                                 "scripts/test_win_metrics.py"],
                        help="pytest targets (default: the full Python suite)")
    args = parser.parse_args()

    cycle = REPO / ".local" / "qa" / "coverage" / args.label
    if cycle.exists():
        if not args.replace:
            print(f"Cycle directory already exists: {cycle} (use --replace)",
                  file=sys.stderr)
            return 2
        shutil.rmtree(cycle)
    cycle.mkdir(parents=True, exist_ok=True)

    config = cycle / "coverage.coveragerc"
    _write_config(config)

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ENGINE), str(COVERAGE_LIB), str(HOOK), env.get("PYTHONPATH", "")])
    env["COVERAGE_PROCESS_START"] = str(config)
    env["COVERAGE_FILE"] = str(cycle / ".coverage")

    test_code = 0
    if not args.no_tests:
        test_code = _run(
            [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
             "-o", "addopts=", "-q", "--tb=short", *args.pytest_target],
            env=env, log=cycle / "pytest.txt")
        print(f"pytest exit: {test_code}")

    cli_env = env.copy()
    cli_env.pop("COVERAGE_PROCESS_START", None)
    rc_combine = _run(
        [sys.executable, "-B", "-m", "coverage", "combine",
         f"--rcfile={config}"], env=cli_env, log=cycle / "combine.txt")
    rc_report = _run(
        [sys.executable, "-B", "-m", "coverage", "report",
         "--show-missing", f"--rcfile={config}"],
        env=cli_env, log=cycle / "coverage.txt")
    rc_json = _run(
        [sys.executable, "-B", "-m", "coverage", "json",
         f"--rcfile={config}", "-o", str(cycle / "coverage.json")],
        env=cli_env, log=cycle / "json.txt")
    rc_html = _run(
        [sys.executable, "-B", "-m", "coverage", "html",
         f"--rcfile={config}", "-d", str(cycle / "html")],
        env=cli_env, log=cycle / "html.txt")
    rc_functions = _run(
        [sys.executable, "-B", str(FUNCTIONS_TOOL),
         "--coverage-json", str(cycle / "coverage.json"),
         "--details", "--json-out", str(cycle / "function-coverage.json")],
        env=cli_env, log=cycle / "function-coverage.md")
    print(f"combine={rc_combine} report={rc_report} json={rc_json} "
          f"html={rc_html} functions={rc_functions}")

    json_path = cycle / "coverage.json"
    missing_source: list[str] = []
    totals: dict = {}
    if json_path.exists():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        totals = data.get("totals", {})
        reported = {
            str((REPO / name).resolve()).casefold()
            if not Path(name).is_absolute() else str(Path(name).resolve()).casefold()
            for name in data.get("files", {})
        }
        expected = _source_files()
        missing_source = sorted(expected - reported)
        print("reported files:", len(data.get("files", {})),
              "expected:", len(expected))
        print("totals:", json.dumps(totals, ensure_ascii=False))
        if missing_source:
            print("SOURCE FILES MISSING FROM COVERAGE:", file=sys.stderr)
            for name in missing_source:
                print(" ", name, file=sys.stderr)
    else:
        print("coverage.json was not produced", file=sys.stderr)

    if test_code != 0:
        return test_code
    if any(code != 0 for code in (rc_combine, rc_report, rc_json, rc_html,
                                  rc_functions)) or missing_source:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
