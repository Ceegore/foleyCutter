"""Manifest schema, serialization and independent verification for exports.

A manifest is an immutable run proof listing exactly the intended logical
member paths of one delivery, their sizes and audio/sidecar hashes plus the
stable identifiers and actions. It contains no absolute paths, no
self-referential checksum and no timestamps that are needed for integrity.

Public API:
    build(run, entries) -> dict
    dumps(manifest) -> bytes (deterministic UTF-8, sorted keys)
    parse(raw, limit=...) -> dict   (strict JSON, duplicate-key rejection)
    validate(manifest, *, expected_members=None) -> None
    sha256_bytes(raw) -> str

Schema is validated structurally here; no external jsonschema dependency.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata

MANIFEST_SCHEMA = "foley.export-manifest/v1"
MANIFEST_NAME = "manifest.json"
AUDIO_EXT = (".wav", ".flac")
MANIFEST_LIMIT = 32 * 1024 * 1024
# Windows allows 255 per component. The engine creates audio names of up to 105
# characters; with ``.provenance.json`` they must still be valid members. The
# rest is margin for suffixes used while publishing.
COMPONENT_LIMIT = 200

_HEX64 = re.compile(r"^[a-f0-9]{64}$")
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_TIMESTAMP = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$"
)
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)
ACTION = ("new", "changed", "renamed", "unchanged", "withdrawn")


class ManifestError(ValueError):
    """Structural or semantic manifest error."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


# ---------------------------------------------------------------------------
# Path validation
# ---------------------------------------------------------------------------

def member_name(name: str) -> str:
    """Validate a logical relative member path and return its casefold key.

    Rules: forward slashes only, no empty/./.. components, no drive/ADS
    colons, NFC-normalized, per-member <=240 chars, per-component <=100
    chars, no Windows reserved device names, no trailing dot/space.
    """
    if not isinstance(name, str) or not name or len(name) > 240:
        raise ManifestError("BAD_MEMBER")
    if name != unicodedata.normalize("NFC", name):
        raise ManifestError("BAD_MEMBER_NFC")
    if "\\" in name or ":" in name or name.startswith("/") or name.endswith("/"):
        raise ManifestError("BAD_MEMBER_SEPARATOR")
    parts = name.split("/")
    for component in parts:
        if not component or component in (".", "..") or len(component) > COMPONENT_LIMIT:
            raise ManifestError("BAD_MEMBER_COMPONENT")
        if component.endswith(".") or component.endswith(" "):
            raise ManifestError("BAD_MEMBER_DOT")
        if ".." in component:
            raise ManifestError("BAD_MEMBER_DOTDOT")
        if _RESERVED.match(component.split(".")[0]):
            raise ManifestError("BAD_MEMBER_RESERVED")
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\-]*", component):
            raise ManifestError("BAD_MEMBER_CHARSET")
    return name.casefold()


def audio_sidecar_name(audio: str) -> str:
    """The sidecar name is bound to the audio name by a stable rule."""
    return audio + ".provenance.json"


def check_pair_names(audio_name: str) -> None:
    if not isinstance(audio_name, str):
        raise ManifestError("BAD_AUDIO_NAME")
    if not audio_name.endswith(AUDIO_EXT):
        raise ManifestError("BAD_AUDIO_EXT")
    if unicodedata.normalize("NFC", audio_name) != audio_name:
        raise ManifestError("BAD_AUDIO_NFC")
    member_name(audio_name)
    member_name(audio_sidecar_name(audio_name))
    if "/" in audio_name:
        raise ManifestError("FLAT_FILE_NAME")


def check_member_set(names: list[str]) -> None:
    keys: set[str] = set()
    for name in names:
        key = member_name(name)
        if key in keys:
            raise ManifestError("NAME_COLLISION")
        keys.add(key)
    # No member may be the directory prefix of any other member.
    for key in keys:
        parts = key.split("/")
        for i in range(1, len(parts)):
            if "/".join(parts[:i]) in keys:
                raise ManifestError("FILE_DIRECTORY_COLLISION")


# ---------------------------------------------------------------------------
# Strict parsing
# ---------------------------------------------------------------------------

def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ManifestError("DUPLICATE_KEY")
        out[key] = value
    return out


def _reject_constant(_value):
    raise ManifestError("NON_FINITE")


def _finite_float(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ManifestError("NON_FINITE")
    return value


def parse(raw: bytes, limit: int = MANIFEST_LIMIT) -> dict:
    if not isinstance(raw, bytes):
        raise ManifestError("BAD_RAW")
    if len(raw) > limit:
        raise ManifestError("MANIFEST_LIMIT")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ManifestError("MANIFEST_UTF8") from exc
    try:
        value = json.loads(
            text,
            object_pairs_hook=_pairs,
            parse_constant=_reject_constant,
        )
    except ManifestError:
        raise
    except (ValueError, RecursionError) as exc:
        raise ManifestError("MANIFEST_JSON") from exc
    if not isinstance(value, dict):
        raise ManifestError("MANIFEST_ROOT")
    return value


def dumps(manifest: dict) -> bytes:
    try:
        raw = json.dumps(
            manifest,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ManifestError("MANIFEST_SERIALIZE") from exc
    return raw.encode("utf-8")


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# Structural validation
# ---------------------------------------------------------------------------

def _require(cond: bool, code: str) -> None:
    if not cond:
        raise ManifestError(code)


def _check_hex64(value, code: str) -> None:
    _require(isinstance(value, str) and _HEX64.match(value) is not None, code)


def _check_uuid(value, code: str) -> None:
    _require(isinstance(value, str) and _UUID_RE.match(value) is not None, code)


def validate_entry(entry: dict) -> None:
    _require(isinstance(entry, dict), "ENTRY_TYPE")
    keys = {
        "candidate_id", "revision_id", "artifact_id", "format_hash",
        "sample_rate", "channels", "frames", "name", "path",
        "audio_sha256", "sidecar_sha256", "size_bytes", "sidecar_size_bytes",
        "stable_fingerprint", "action",
    }
    _require(set(entry) == keys, "ENTRY_KEYS")
    _check_uuid(entry["candidate_id"], "ENTRY_CANDIDATE")
    _check_uuid(entry["revision_id"], "ENTRY_REVISION")
    _check_uuid(entry["artifact_id"], "ENTRY_ARTIFACT")
    _check_hex64(entry["format_hash"], "ENTRY_FORMAT_HASH")
    _check_hex64(entry["audio_sha256"], "ENTRY_AUDIO_SHA")
    _check_hex64(entry["sidecar_sha256"], "ENTRY_SIDECAR_SHA")
    _check_hex64(entry["stable_fingerprint"], "ENTRY_FINGERPRINT")
    _require(isinstance(entry["sample_rate"], int) and entry["sample_rate"] > 0, "ENTRY_RATE")
    _require(isinstance(entry["channels"], int) and 1 <= entry["channels"] <= 32, "ENTRY_CHANNELS")
    _require(isinstance(entry["frames"], int) and entry["frames"] >= 0, "ENTRY_FRAMES")
    _require(isinstance(entry["size_bytes"], int) and entry["size_bytes"] >= 0, "ENTRY_SIZE")
    _require(isinstance(entry["sidecar_size_bytes"], int) and entry["sidecar_size_bytes"] >= 0, "ENTRY_SIDECAR_SIZE")
    _require(entry["action"] in ACTION, "ENTRY_ACTION")
    name = entry["name"]
    check_pair_names(name)
    _require(entry["path"] == name, "ENTRY_PATH_NAME")


def validate(manifest: dict, *, expected_members: list[str] | None = None) -> None:
    _require(isinstance(manifest, dict), "ROOT_TYPE")
    keys = {
        "schema", "run_id", "project_id", "target_id", "logical_target_id",
        "delivery_kind", "mode", "created_at", "entries",
    }
    _require(set(manifest) == keys, "ROOT_KEYS")
    _require(manifest["schema"] == MANIFEST_SCHEMA, "SCHEMA")
    _check_uuid(manifest["run_id"], "RUN_ID")
    _check_uuid(manifest["project_id"], "PROJECT_ID")
    _check_uuid(manifest["target_id"], "TARGET_ID")
    _require(isinstance(manifest["logical_target_id"], str) and 1 <= len(manifest["logical_target_id"]) <= 128, "LOGICAL_ID")
    _require(manifest["delivery_kind"] in ("folder", "zip"), "DELIVERY_KIND")
    _require(manifest["mode"] in ("full", "delta"), "MODE")
    _require(isinstance(manifest["created_at"], str) and _TIMESTAMP.match(manifest["created_at"]) is not None,
             "CREATED_AT")
    entries = manifest["entries"]
    _require(isinstance(entries, list) and len(entries) <= 100_000, "ENTRIES")
    seen_candidates: set[str] = set()
    names: list[str] = []
    for entry in entries:
        validate_entry(entry)
        cid = entry["candidate_id"]
        if cid in seen_candidates:
            raise ManifestError("DUPLICATE_CANDIDATE")
        seen_candidates.add(cid)
        names.append(entry["name"])
        names.append(audio_sidecar_name(entry["name"]))
    check_member_set(names)
    if expected_members is not None:
        actual = sorted(n for n in names)
        expected = sorted(expected_members)
        if actual != expected:
            raise ManifestError("MEMBER_SET_MISMATCH")


def build(run: dict, entries: list[dict]) -> dict:
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "run_id": run["run_id"],
        "project_id": run["project_id"],
        "target_id": run["target_id"],
        "logical_target_id": run["logical_target_id"],
        "delivery_kind": run["delivery_kind"],
        "mode": run["mode"],
        "created_at": run["created_at"],
        "entries": [
            {k: e[k] for k in (
                "candidate_id", "revision_id", "artifact_id", "format_hash",
                "sample_rate", "channels", "frames", "name", "path",
                "audio_sha256", "sidecar_sha256", "size_bytes",
                "sidecar_size_bytes", "stable_fingerprint", "action",
            )}
            for e in sorted(entries, key=lambda x: x["name"].casefold())
        ],
    }
    validate(manifest)
    return manifest


def expected_members(manifest: dict) -> dict[str, dict]:
    """Return ``{name: {'size_bytes', 'sha256'}}`` for every logical member.

    The manifest itself is not a member of this mapping; callers add it
    explicitly with its own hash after the manifest is written.
    """
    out: dict[str, dict] = {}
    for entry in manifest["entries"]:
        audio = entry["name"]
        out[audio] = {"size_bytes": entry["size_bytes"], "sha256": entry["audio_sha256"]}
        out[audio_sidecar_name(audio)] = {
            "size_bytes": entry["sidecar_size_bytes"],
            "sha256": entry["sidecar_sha256"],
        }
    return out


__all__ = [
    "MANIFEST_SCHEMA", "MANIFEST_NAME", "ManifestError", "member_name",
    "audio_sidecar_name", "check_pair_names", "check_member_set",
    "parse", "dumps", "sha256_bytes", "build", "validate", "validate_entry",
    "expected_members",
]
