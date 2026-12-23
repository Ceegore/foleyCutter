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
