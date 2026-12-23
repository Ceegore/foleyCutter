"""Extras (P5c/P9a/P10a): persistente Settings/Keymap, Separator-Gate, Kalibrierstatus.

Only a thin product adapter over existing tables (``settings``, ``profile``,
``calibration``) plus the kit-derived keymap policy. No network, no downloads,
no certificate issuance: ``calibration.status`` is review-first and always
reports ``auto_export=false`` until a real, trusted certificate is bound.
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping, Optional

from . import loops
from .lib.i18n import Messages
from .review import localized
from .store import CLOCK, Project

METHODS = (
    "settings.get",
    "settings.set",
    "keymap.validate",
    "separator.status",
    "separator.run",
    "separator.cancel",
    "calibration.status",
) + loops.METHODS

# Lesbare Meldungen; der Code bleibt der stabile Schluessel.
MESSAGES = Messages({
    "BAD_BINDING": (
        "Ein Tastenkürzel ist ungültig.",
        "A keyboard shortcut is invalid."),
    "BAD_ENTRIES": (
        "Die Einstellungen sind ungültig aufgebaut.",
        "The settings have an invalid structure."),
    "BAD_KEY": (
        "Der Name einer Einstellung ist ungültig.",
        "The name of a setting is invalid."),
    "BAD_KEYMAP": (
        "Die Tastenbelegung ist ungültig.",
        "The keyboard shortcuts are invalid."),
    "BAD_SCOPE": (
        "Der Bereich der Einstellung ist ungültig.",
        "The scope of the setting is invalid."),
    "DUPLICATE_KEY": (
        "Eine Einstellung ist doppelt angegeben.",
        "A setting is given twice."),
    "RESERVED_SHORTCUT": (
        "Dieses Tastenkürzel ist vom System belegt.",
        "This keyboard shortcut is reserved by the system."),
    "SEPARATOR_JOB_UNKNOWN": (
        "Es läuft keine Quellentrennung.",
        "No source separation is running."),
    "SEPARATOR_MODEL_NOT_AVAILABLE": (
        "Die Quellentrennung ist nicht verfügbar: Es ist kein Modell freigegeben.",
        "Source separation is not available: no model has been approved."),
    "SETTINGS_CORRUPT": (
        "Eine gespeicherte Einstellung ist nicht lesbar.",
        "A saved setting cannot be read."),
    "SHORTCUT_CONFLICT": (
        "Dieses Tastenkürzel ist bereits vergeben.",
        "This keyboard shortcut is already in use."),
    "VALUE_NOT_JSON": (
        "Der Wert einer Einstellung kann nicht gespeichert werden.",
        "The value of a setting cannot be saved."),
    "VALUE_TOO_LARGE": (
        "Der Wert einer Einstellung ist zu groß.",
        "The value of a setting is too large."),
})

_MAX_SCOPE = 64
_MAX_KEY = 128
_MAX_VALUE_BYTES = 64 * 1024
_MAX_KEYMAP = 128

_SCOPE_RE = re.compile(r"^[a-z][a-z0-9_.\-]{0,63}$")
_KEY_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,128}$")

# Kit-Keymap-Policy gespiegelt (helpers/keymap.mjs), ohne JS-Abhaengigkeit.
_KEYMAP_CONTEXTS = frozenset({"global", "review", "editor"})
_KEYMAP_MODS = ("Ctrl", "Alt", "Shift", "Meta")
_CODE_RE = re.compile(
    r"^(Key[A-Z]|Digit[0-9]|F(?:[1-9]|1[0-2])|Arrow(?:Up|Down|Left|Right)|"
    r"Space|Enter|Escape|Home|End|PageUp|PageDown|Backspace|Delete|Tab)$"
)
_RESERVED = frozenset({
    "Alt+F4", "Alt+Tab", "Alt+Shift+Tab", "Alt+Space", "Alt+Escape",
    "Alt+ArrowLeft", "Alt+ArrowRight", "Ctrl+Tab", "Ctrl+Shift+Tab",
    "Ctrl+KeyP", "Ctrl+KeyS", "Ctrl+KeyO", "Ctrl+KeyF", "Ctrl+KeyN",
    "Ctrl+KeyT", "Ctrl+Shift+Escape", "Ctrl+Alt+Delete", "Ctrl+Escape",
    "Meta+KeyL", "Meta+KeyD", "Meta+Tab", "Ctrl+KeyW", "Ctrl+KeyR",
    "Ctrl+Shift+KeyI", "F5", "F11", "F12", "Tab", "Shift+Tab",
})
_KEYMAP_ACTIONS = frozenset({
    "play_pause", "previous_variant", "next_variant", "seek_back", "seek_forward",
    "previous_source", "next_source", "accept", "reject", "defer", "restart",
    "toggle_loop", "toggle_ab", "open_editor", "stop", "close",
})


# ---------------------------------------------------------------------------
# Helfer
# ---------------------------------------------------------------------------

def _scope(value: Any) -> str:
    if not isinstance(value, str) or not _SCOPE_RE.match(value):
        raise ValueError("BAD_SCOPE")
    return value


def _key(value: Any) -> str:
    if not isinstance(value, str) or not _KEY_RE.match(value):
        raise ValueError("BAD_KEY")
    return value


def _json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("VALUE_NOT_JSON") from exc


def _parse(raw: str) -> Any:
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise ValueError("SETTINGS_CORRUPT") from exc


def _chord(code: str, modifiers: list[str]) -> str:
    return "+".join([m for m in _KEYMAP_MODS if m in modifiers] + [code])


def _overlap(a: str, b: str) -> bool:
    return a == "global" or b == "global" or a == b


def validate_keymap(bindings: Any) -> list[dict[str, Any]]:
    """Reine Validierung der Kit-Policy.

    Liefert normalisierte Bindings (Modifier-Reihenfolge + ``key``).
    ``ValueError`` traegt den Code ``BAD_BINDING``/``RESERVED_SHORTCUT``/
    ``SHORTCUT_CONFLICT``/``BAD_KEYMAP``; Konflikte werden item-genau
    zurueckgemeldet (Aufrufer kann sie vor dem Speichern anzeigen).
    """
    if not isinstance(bindings, list) or len(bindings) > _MAX_KEYMAP:
        raise ValueError("BAD_KEYMAP")
    out: list[dict[str, Any]] = []
    for b in bindings:
        if not isinstance(b, Mapping):
            raise ValueError("BAD_BINDING")
        if set(b.keys()) != {"action", "code", "context", "modifiers"}:
            raise ValueError("BAD_BINDING")
        context = b["context"]
        code = b["code"]
        mods = b["modifiers"]
        action = b["action"]
        if not isinstance(context, str) or context not in _KEYMAP_CONTEXTS:
            raise ValueError("BAD_BINDING")
        if not isinstance(code, str) or not _CODE_RE.match(code):
            raise ValueError("BAD_BINDING")
        if not isinstance(mods, list) or any(not isinstance(m, str) for m in mods):
            raise ValueError("BAD_BINDING")
        if len(set(mods)) != len(mods) or any(m not in _KEYMAP_MODS for m in mods):
            raise ValueError("BAD_BINDING")
        if not isinstance(action, str) or action not in _KEYMAP_ACTIONS:
            raise ValueError("BAD_BINDING")
        key = _chord(code, mods)
        if key in _RESERVED or "Meta" in mods:
            raise ValueError("RESERVED_SHORTCUT")
        for prior in out:
            if prior["key"] == key and _overlap(prior["context"], context):
                raise ValueError("SHORTCUT_CONFLICT")
        out.append({
            "context": context,
            "code": code,
            "modifiers": [m for m in _KEYMAP_MODS if m in mods],
            "action": action,
            "key": key,
        })
    return out


# ---------------------------------------------------------------------------
# settings.get / settings.set
# ---------------------------------------------------------------------------

def _settings_get(p: Project, q: Mapping[str, Any]) -> dict[str, Any]:
    scope = _scope(q.get("scope", "app"))
    keys = q.get("keys")
    if keys is not None:
        if not isinstance(keys, list) or len(keys) > 256:
            raise ValueError("BAD_KEYS")
        keys = [_key(k) for k in keys]
    conn = p.db
    if keys is None:
        rows = conn.execute(
            "SELECT key, value_json FROM settings WHERE scope=? ORDER BY key",
            (scope,),
        ).fetchall()
    else:
        if not keys:
            return {"scope": scope, "values": {}}
        placeholders = ",".join("?" for _ in keys)
        rows = conn.execute(
            f"SELECT key, value_json FROM settings WHERE scope=? AND key IN ({placeholders}) "
            "ORDER BY key",
            (scope, *keys),
        ).fetchall()
    values: dict[str, Any] = {}
    for row in rows:
        values[row["key"]] = _parse(row["value_json"])
    return {"scope": scope, "values": values}


def _settings_set(p: Project, q: Mapping[str, Any]) -> dict[str, Any]:
    scope = _scope(q.get("scope", "app"))
    token = q.get("mutation_token")
    if not isinstance(token, str) or not token:
        raise ValueError("BAD_MUTATION_TOKEN")
    entries = q.get("entries")
    if not isinstance(entries, list) or not entries or len(entries) > 256:
        raise ValueError("BAD_ENTRIES")
    normalized: list[tuple[str, str]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, Mapping) or set(entry.keys()) != {"key", "value"}:
            raise ValueError("BAD_ENTRIES")
        k = _key(entry["key"])
        if k in seen:
            raise ValueError("DUPLICATE_KEY")
        seen.add(k)
        raw = _json(entry["value"])
        if len(raw.encode("utf-8")) > _MAX_VALUE_BYTES:
            raise ValueError("VALUE_TOO_LARGE")
        normalized.append((k, raw))
    normalized.sort()

    def _apply() -> Mapping[str, Any]:
        conn = p.db
        now = CLOCK()
        for k, raw in normalized:
            conn.execute(
                "INSERT INTO settings(scope,key,value_json,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(scope,key) DO UPDATE SET value_json=excluded.value_json, "
                "updated_at=excluded.updated_at",
                (scope, k, raw, now),
            )
        return {"scope": scope, "updated": [k for k, _ in normalized]}

    params = {"scope": scope, "entries": [{"key": k, "value": _parse(v)}
                                          for k, v in normalized]}
    return p.mutate("settings.set", token, params, _apply)


# ---------------------------------------------------------------------------
# keymap.validate (schreibfrei; keymap-Speicherung via settings.set)
# ---------------------------------------------------------------------------

def _keymap_validate(p: Project, q: Mapping[str, Any]) -> dict[str, Any]:
    bindings = q.get("bindings")
    try:
        valid = validate_keymap(bindings)
    except ValueError as exc:
        return {"valid": False, "code": str(exc), "bindings": []}
    return {"valid": True, "code": None, "bindings": valid}


# ---------------------------------------------------------------------------
# Separator (P9a): Gate ohne Modell => not_available, kein Download
# ---------------------------------------------------------------------------

def _separator_status(p: Project, q: Mapping[str, Any]) -> dict[str, Any]:
    # Registry ist bewusst leer: ohne geprueften Lizenz-/SHA-Eintrag bleibt
    # P9 deaktiviert. Keine Option schaltet dies still frei.
    conn = p.db
    row = conn.execute(
        "SELECT profile_id, revision, hash, calibration_ref FROM profile "
        "ORDER BY profile_id, revision DESC LIMIT 1",
    ).fetchone()
    return {
        "feature": "source_separation",
        "available": False,
        "state": "not_available",
        "reason": "NO_APPROVED_MODEL_REGISTRY_ENTRY",
        "registry_entries": [],
        "profile": None if row is None else {
            "profile_id": row["profile_id"],
            "revision": int(row["revision"]),
            "hash": row["hash"],
        },
    }


def _separator_run(p: Project, q: Mapping[str, Any]) -> dict[str, Any]:
    # Ein Run-Auftrag wird nur angenommen, wenn ein zugelassenes Modell in der
    # Registry existiert. Da diese Baseline keine Eintraege hat, wird er
    # deterministisch abgelehnt und nichts geschrieben.
    raise ValueError("SEPARATOR_MODEL_NOT_AVAILABLE")


def _separator_cancel(p: Project, q: Mapping[str, Any]) -> dict[str, Any]:
    job_id = q.get("job_id")
    if not isinstance(job_id, str) or not job_id:
        raise ValueError("BAD_JOB_ID")
    # Kein Separator-Job kann existieren, solange das Gate rot ist.
    raise ValueError("SEPARATOR_JOB_UNKNOWN")


# ---------------------------------------------------------------------------
# calibration.status (P10a): review-first, keine Zertifikatsausstellung
# ---------------------------------------------------------------------------

def _calibration_status(p: Project, q: Mapping[str, Any]) -> dict[str, Any]:
    profile_hash = q.get("profile_hash")
    if profile_hash is not None:
        if not isinstance(profile_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", profile_hash):
            raise ValueError("BAD_PROFILE_HASH")
    conn = p.db
    if profile_hash is None:
        row = conn.execute(
            "SELECT id, profile_hash, engine_hash, corpus_hash, valid, created_at "
            "FROM calibration ORDER BY created_at DESC LIMIT 1",
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT id, profile_hash, engine_hash, corpus_hash, valid, created_at "
            "FROM calibration WHERE profile_hash=? ORDER BY created_at DESC LIMIT 1",
            (profile_hash,),
        ).fetchone()
    if row is None:
        return {
            "state": "not_available",
            "review_first": True,
            "auto_export": False,
            "certificate": None,
            "reason": "NO_CALIBRATION_EVIDENCE",
        }
    certificate = {
        "calibration_id": row["id"],
        "profile_hash": row["profile_hash"],
        "engine_hash": row["engine_hash"],
        "corpus_hash": row["corpus_hash"],
        "valid": bool(row["valid"]),
        "created_at": row["created_at"],
    }
    # Ein DB-``valid``-Flag allein ist keine G2-Autorisierung; bis ein
    # vertrauenswuerdig gebundenes Zertifikat (Epoch/Scope/Hash geprueft)
    # vorliegt, bleibt Export review-first.
    return {
        "state": "review_first",
        "review_first": True,
        "auto_export": False,
        "certificate": certificate,
        "reason": "G2_CERTIFICATE_NOT_BOUND",
    }


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------

@localized(MESSAGES)
def handle(p: Project, tools: Mapping[str, str], method: str, q: Mapping[str, Any]) -> dict[str, Any]:
    if method in loops.METHODS:
        return loops.handle(p, tools, method, q)
    if method not in METHODS:
        raise ValueError("UNKNOWN_METHOD")
    if not isinstance(q, Mapping):
        raise ValueError("BAD_PARAMS")
    if method == "settings.get":
        with p.transaction() as conn:
            return _settings_get(_ProjectView(p, conn), q)
    if method == "settings.set":
        return _settings_set(p, q)
    if method == "keymap.validate":
        return _keymap_validate(p, q)
    if method == "separator.status":
        with p.transaction() as conn:
            return _separator_status(_ProjectView(p, conn), q)
    if method == "separator.run":
        return _separator_run(p, q)
    if method == "separator.cancel":
        return _separator_cancel(p, q)
    if method == "calibration.status":
        with p.transaction() as conn:
            return _calibration_status(_ProjectView(p, conn), q)
    raise ValueError("UNKNOWN_METHOD")


class _ProjectView:
    """Nur ``db``/``root`` weitergereicht; Read-Helfer brauchen nichts anderes."""

    def __init__(self, real: Project, conn: Any) -> None:
        self._real = real
        self._conn = conn

    @property
    def db(self) -> Any:
        return self._conn

    @property
    def root(self) -> Any:
        return self._real.root


__all__ = ["METHODS", "handle", "validate_keymap"]
