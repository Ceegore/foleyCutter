"""Shared setup: the suite compares German texts, so it runs in German.

The language is set in the environment as well, so controller and worker
processes started by a test (or by a module-wide fixture) use it too.
``test_i18n.py`` covers English and the switch itself.
"""
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from foley_engine.lib import i18n  # noqa: E402

i18n.set_language("de")


@pytest.fixture(autouse=True)
def german_texts():
    i18n.set_language("de")
    yield
    i18n.set_language("de")


@pytest.fixture(autouse=True)
def no_inherited_tool_cache(monkeypatch):
    """Every test starts without a tool-hash cache file.

    Building a controller names one in the environment (next to the tool
    configuration) and that would otherwise leak into later tests, which hash
    throwaway files and would push the real tools out of the developer's cache.
    """
    monkeypatch.delenv("FOLEY_TOOL_CACHE", raising=False)
    monkeypatch.delenv("FOLEY_TOOLS_CONFIG", raising=False)
