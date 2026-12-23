"""Register and check the FFmpeg an installed app works with.

A development checkout pins its tools in ``.local/tools.json`` during setup.
An installed app has no such step: FFmpeg is not part of the package, the
desktop shell finds the user's copy (or asks for its folder) and calls
``register`` here once. That records where the two programs are and what they
are, so that every later start and every clip can tell whether they changed.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from .lib.contracts import tool_sha256
from .lib.i18n import tr
from .lib.rpc import ServiceError

SCHEMA_VERSION = 1
PROBE_TIMEOUT_S = 60
_NAMES = ("ffmpeg", "ffprobe")


def _absolute_file(value: str, name: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ServiceError("TOOLS_CONFIG_INVALID",
                           tr(f"Werkzeug {name} nicht absolut",
                              f"Tool {name} has no absolute path"))
    if not path.is_file():
        raise ServiceError("TOOLS_MISSING",
                           tr(f"Werkzeug {name} nicht vorhanden",
                              f"Tool {name} not found"))
    return path


def probe_version(path: Path, name: str) -> str:
    """First line of ``<tool> -version``; refuses anything that is not that tool."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run(
            [str(path), "-hide_banner", "-version"],
            capture_output=True, timeout=PROBE_TIMEOUT_S, check=False,
            stdin=subprocess.DEVNULL, creationflags=flags,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ServiceError(
            "TOOLS_NOT_FFMPEG",
            tr(f"{path.name} lässt sich nicht starten",
               f"{path.name} cannot be started")) from exc
    text = done.stdout.decode("utf-8", errors="replace")
    first = text.splitlines()[0].strip() if text.strip() else ""
    if done.returncode != 0 or not first.lower().startswith(f"{name} version "):
        raise ServiceError(
            "TOOLS_NOT_FFMPEG",
            tr(f"{path.name} ist kein {name}", f"{path.name} is not {name}"))
    return first[:200]


def register(ffmpeg: str, ffprobe: str, config: str) -> dict[str, Any]:
    """Write ``config`` for the two programs and return what was recorded."""
    from .controller import _use_tool_cache
    target = Path(config)
    if not target.is_absolute():
        raise ServiceError("TOOLS_CONFIG_INVALID",
                           tr("Konfigurationspfad nicht absolut",
                              "The configuration path is not absolute"))
    found = {"ffmpeg": _absolute_file(ffmpeg, "ffmpeg"),
             "ffprobe": _absolute_file(ffprobe, "ffprobe")}
    tools: dict[str, dict[str, str]] = {}
    target.parent.mkdir(parents=True, exist_ok=True)
    _use_tool_cache(target)
    for name in _NAMES:
        path = found[name]
        version = probe_version(path, name)
        try:
            digest = tool_sha256(path)
        except (OSError, ValueError) as exc:
            raise ServiceError(
                "TOOLS_MISSING",
                tr(f"Werkzeug {name} nicht lesbar",
                   f"Tool {name} cannot be read")) from exc
        tools[name] = {"path": str(path), "sha256": digest, "version": version}
    doc = {"schema_version": SCHEMA_VERSION, "registered_by": "app", "tools": tools}
    tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
        os.replace(tmp, target)
    except OSError as exc:
        raise ServiceError(
            "TOOLS_CONFIG_INVALID",
            tr("Konfiguration nicht schreibbar",
               "The configuration cannot be written")) from exc
    finally:
        if tmp.exists():
            tmp.unlink()
    return {"ok": True, "tools": tools}


def check(config: str) -> dict[str, Any]:
    """Whether ``config`` still describes the tools on disk."""
    from .controller import _load_tools, _use_tool_cache
    target = Path(config)
    if not target.is_absolute():
        raise ServiceError("TOOLS_CONFIG_INVALID",
                           tr("Konfigurationspfad nicht absolut",
                              "The configuration path is not absolute"))
    _use_tool_cache(target)
    tools = _load_tools(target)
    return {"ok": True, "tools": {name: {"path": tools[name]} for name in _NAMES}}


__all__ = ["register", "check", "probe_version"]
