"""Language of the texts the engine shows to people: English or German.

Write both texts right where they are used::

    raise StoreError("BAD_NAME", tr("Projektname ungueltig", "Invalid project name"))

``tr`` picks one of them at that moment, so never call it at import time. A
table of texts keyed by a code is a ``Messages`` object, which picks on access.
Codes, field names, log lines and files written for other programs do not
depend on the language.

The desktop app chooses the language: it sets ``FOLEY_LANG`` when it starts the
controller and calls the RPC method ``ui.language`` when the user switches.
"""

from __future__ import annotations

import os
from typing import Iterator, Mapping

ENV_VAR = "FOLEY_LANG"
LANGUAGES = ("en", "de")
DEFAULT_LANGUAGE = "en"


def load_language() -> str:
    """Take the language from ``FOLEY_LANG``; anything unknown means English."""
    global _current
    value = os.environ.get(ENV_VAR, "")
    _current = value if value in LANGUAGES else DEFAULT_LANGUAGE
    return _current


def language() -> str:
    return _current


def set_language(lang: str) -> str:
    """Switch this process and every worker process it starts from now on."""
    global _current
    if lang not in LANGUAGES:
        raise ValueError("BAD_LANGUAGE")
    os.environ[ENV_VAR] = lang
    _current = lang
    return _current


def tr(de: str, en: str) -> str:
    """The German or the English text, whichever language is active now."""
    return de if _current == "de" else en


class Messages(Mapping[str, str]):
    """Read-only table ``code -> (German, English)`` that yields the active text."""

    def __init__(self, texts: Mapping[str, tuple[str, str]]) -> None:
        self._texts = dict(texts)

    def __getitem__(self, code: str) -> str:
        return tr(*self._texts[code])

    def __iter__(self) -> Iterator[str]:
        return iter(self._texts)

    def __len__(self) -> int:
        return len(self._texts)


# Also covers spawned worker processes, which inherit the environment.
_current = DEFAULT_LANGUAGE
load_language()
