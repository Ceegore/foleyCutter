"""Controller: Projekt-Lifecycle, Dispatch, Schema-/Auth-Pruefung.

Dieses Modul ist die einzige Schicht, die ``Project`` oeffnet/schliesst und
die fachlichen Module (``ingest``, ``cuts``, ``library``, ``review``,
``delivery``) sowie die optionalen Zusatz-Maps (``batch``, ``requests``,
``extras``) dispatchen darf. Es prueft jedes ``params``-Objekt gegen das
autoritative JSON-Schema der zugehoerigen Map (Ajv-Paritaet via Python
``jsonschema`` 2020-12 mit Formatpruefung) und validiert das Ergebnis gegen
das Result-Schema. Absolute Pfade aus dem Main-Prozess werden nur als
``root`` (projekt.create/open), ``paths`` (import.*) oder ``target``
(export.*) akzeptiert, nie in Antworten reflektiert. Fehlerantworten tragen
nur stabile Codes; ``ServiceError`` bleibt autoritativ.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from . import BUILD, CONTRACT_ID, FEATURES, PROTOCOL_VERSION, SCHEMA_VERSION
from . import cuts, delivery, ingest, library, review
from .lib.i18n import set_language, tr
from .lib.rpc import ServiceError
from .store import CLOCK, DB_NAME, META_NAME, Project, StoreError

try:  # optional dependency, harte Fehler beim Start sind erwuenscht
    import jsonschema  # type: ignore
    from jsonschema import Draft202012Validator  # type: ignore
    from jsonschema.validators import validator_for  # type: ignore
except Exception:  # pragma: no cover - doctor erkennt dies als FATAL
    jsonschema = None  # type: ignore
    Draft202012Validator = None  # type: ignore
    validator_for = None  # type: ignore


# Referenzierter Shared-Schema-Name, der aus der Shared-Datei aufgeloest wird.
_CANDIDATE_REF = "foley.candidate.dto"


# ---------------------------------------------------------------------------
# Konstanten
# ---------------------------------------------------------------------------

_CTR_ROOT = Path(__file__).resolve().parents[1]  # engine (foley_engine/ -> engine/)
_CONTRACT_PATH = _CTR_ROOT / "contracts" / "rpc.json"
_SHARED_DIR = _CTR_ROOT / "contracts" / "_shared"

# Zusatz-Maps in fester Reihenfolge: ``batch`` (Batch/Scheduler), ``requests``
# (Request-Parsing/Zuordnung), ``extras`` (reserviert). Jede Map bringt eine
# gleichnamige Dispatch-Implementierung ``foley_engine.<name>``.
_EXTRA_MAPS: tuple[tuple[str, str], ...] = (
    ("batch", "foley_engine.batch"),
    ("requests", "foley_engine.requests"),
    ("extras", "foley_engine.extras"),
)

_UUID4 = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,400}$")

# Methoden, die keinen Renderer-DTO brauchen und/oder keinen Projekt-Context
# erfordern. Alles andere laeuft ausschliesslich gegen ein geoeffnetes Projekt.
_LIFECYCLE_METHODS = frozenset({
    "hello",
    "ui.language",
    "doctor",
    "get_state",
    "project.create",
    "project.open",
    "project.close",
    "shutdown",
})

# Stabile Map-Kennung -> Callable, das mit (p, tools, method, q) aufgerufen wird.
_DispatchImpl = Callable[[Project, Mapping[str, str], str, Mapping[str, Any]], dict[str, Any]]


# ---------------------------------------------------------------------------
# Vertrags-Loader
# ---------------------------------------------------------------------------

def _load_contract(path: Path = _CONTRACT_PATH) -> dict[str, Any]:
    return _load_contract_map(path, shared_dir=_SHARED_DIR)


def _load_contract_map(path: Path, *, shared_dir: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ServiceError("CONTRACT_MISSING", tr(f"RPC-Vertrag fehlt: {path.name}",
                                                  f"RPC contract missing: {path.name}"))
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ServiceError("CONTRACT_UNREADABLE", tr("RPC-Vertrag unlesbar",
                                                     "RPC contract cannot be read")) from exc
    try:
        doc = json.loads(raw)
    except ValueError as exc:
        raise ServiceError("CONTRACT_INVALID", tr("RPC-Vertrag kein valides JSON",
                                                  "RPC contract is not valid JSON")) from exc
    if not isinstance(doc, dict) or not doc:
        raise ServiceError("CONTRACT_INVALID", tr("RPC-Vertrag leer", "RPC contract is empty"))
    shared = _load_shared_candidate(shared_dir)
    if _CANDIDATE_REF in raw.decode("utf-8", errors="ignore"):
        if shared is None:
            raise ServiceError("CONTRACT_INVALID",
                               tr("Shared-DTO fehlt fuer Referenzaufloesung",
                                  "Shared DTO missing, references cannot be resolved"))
        _resolve_candidate_refs(doc, shared)
    return doc


def _load_shared_candidate(shared_dir: Path = _SHARED_DIR) -> Optional[dict[str, Any]]:
    """Laedt ``contracts/_shared/candidate.dto.json`` (optional, fehlertolerant
    fuer Kontexte ohne Shared-Datei)."""
    path = shared_dir / "candidate.dto.json"
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_bytes())
    except (OSError, ValueError) as exc:
        raise ServiceError("CONTRACT_INVALID", tr("Shared-DTO unlesbar",
                                                  "Shared DTO cannot be read")) from exc
    if not isinstance(doc, dict):
        raise ServiceError("CONTRACT_INVALID", tr("Shared-DTO nicht Objekt",
                                                  "Shared DTO is not an object"))
    return doc


def _resolve_candidate_refs(doc: dict[str, Any], shared: Mapping[str, Any]) -> None:
    """Ersetzt genau die Referenzen auf ``foley.candidate.dto`` rekursiv durch
    das Shared-Schema. Andere ``$ref`` bleiben unangetastet. ``$id``-Werte der
    Shared-Datei werden entfernt, um Doppel-IDs in den Methoden-Schemas zu
    vermeiden; ``$schema`` bleibt erhalten und wird bei fehlendem Dialekt an
    den Ergebnis-Schemas ergaenzt.
    """
    body = {k: v for k, v in shared.items() if k != "$id"}
    body.setdefault("$schema", "https://json-schema.org/draft/2020-12/schema")
    base_refs = {_CANDIDATE_REF, "#/$defs/" + _CANDIDATE_REF}

    def _is_candidate_ref(node: Any) -> bool:
        return isinstance(node, str) and node in base_refs

    def _walk(node: Any) -> Any:
        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for key, val in node.items():
                if key == "$ref" and _is_candidate_ref(val):
                    return _prefixed_copy(body)
                out[key] = _walk(val)
            return out
        if isinstance(node, list):
            return [_walk(v) for v in node]
        return node

    def _prefixed_copy(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: _prefixed_copy(v) for k, v in node.items() if k != "$id"}
        if isinstance(node, list):
            return [_prefixed_copy(v) for v in node]
        return node

    for name, entry in list(doc.items()):
        if not isinstance(entry, dict):
            continue
        for label in ("params", "result"):
            schema = entry.get(label)
            if not isinstance(schema, dict):
                continue
            entry[label] = _walk(_ensure_dialect(schema))


def _ensure_dialect(schema: dict[str, Any]) -> dict[str, Any]:
    schema.setdefault("$schema", "https://json-schema.org/draft/2020-12/schema")
    return schema


# Checking every method schema against the JSON Schema meta-schema takes
# several seconds, and the contract only changes with the program. The digests
# of the schemas that passed are kept in this file (next to the tool
# configuration); a schema is checked again as soon as its text or the
# jsonschema version differs.
SCHEMA_CHECK_NAME = "contract-check.json"
_SCHEMA_CHECK_VERSION = 1


def _schema_digest(schema: Mapping[str, Any]) -> str:
    raw = json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _jsonschema_version() -> str:
    try:
        from importlib import metadata
        return metadata.version("jsonschema")
    except Exception:  # noqa: BLE001 - ohne Version gilt nichts als geprueft
        return ""


def _load_checked_schemas(path: Optional[Path]) -> set[str]:
    version = _jsonschema_version()
    if path is None or not version:
        return set()
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(doc, dict) or doc.get("version") != _SCHEMA_CHECK_VERSION \
            or doc.get("jsonschema") != version or not isinstance(doc.get("schemas"), list):
        return set()
    return {d for d in doc["schemas"] if isinstance(d, str) and _is_sha256(d)}


def _store_checked_schemas(path: Path, digests: set[str]) -> None:
    version = _jsonschema_version()
    if not version:
        return
    doc = {"version": _SCHEMA_CHECK_VERSION, "jsonschema": version,
           "schemas": sorted(digests)}
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()
    except OSError:
        return


def _build_validators(contract: Mapping[str, Any],
                      check_cache: Optional[Path] = None) -> dict[str, dict[str, Any]]:
    if Draft202012Validator is None:
        raise ServiceError("JSONSCHEMA_MISSING", tr("jsonschema nicht installiert",
                                                    "jsonschema is not installed"))
    out: dict[str, dict[str, Any]] = {}
    checked = _load_checked_schemas(check_cache)
    seen: set[str] = set()
    for name, entry in contract.items():
        if not isinstance(entry, dict) or set(entry) != {"params", "result"}:
            raise ServiceError("CONTRACT_INVALID", tr(f"Eintrag {name} ungueltig",
                                                      f"Entry {name} is invalid"))
        p_schema = entry["params"]
        r_schema = entry["result"]
        for label, schema in (("params", p_schema), ("result", r_schema)):
            if not isinstance(schema, dict):
                raise ServiceError("CONTRACT_INVALID", tr(f"{name}.{label} kein Objekt",
                                                          f"{name}.{label} is not an object"))
            _ensure_dialect(schema)
            if schema.get("$schema") != \
                    "https://json-schema.org/draft/2020-12/schema":
                raise ServiceError("CONTRACT_INVALID", tr(f"{name}.{label} nicht 2020-12",
                                                          f"{name}.{label} is not 2020-12"))
            _strip_local_ids(schema)
            cls = validator_for(schema, default=Draft202012Validator)  # type: ignore
            digest = _schema_digest(schema) if check_cache is not None else ""
            if digest not in checked:
                cls.check_schema(schema)
            seen.add(digest)
        fc = jsonschema.FormatChecker() if jsonschema else None
        p_validate = validator_for(p_schema, default=Draft202012Validator)(  # type: ignore
            p_schema, format_checker=fc
        )
        r_validate = validator_for(r_schema, default=Draft202012Validator)(  # type: ignore
            r_schema, format_checker=fc
        )
        out[name] = {"params": p_validate, "result": r_validate}
    if check_cache is not None and seen != checked:
        _store_checked_schemas(check_cache, seen)
    return out


def _strip_local_ids(schema: Any) -> None:
    """Entfernt verschachtelte ``$id`` ausser der Wurzel, damit Doppel-IDs in
    AJV/jsonschema nicht kollidieren (die Methode liefert die Root-``$id``)."""
    def _walk(node: Any, top: bool) -> None:
        if isinstance(node, dict):
            if not top and "$id" in node:
                node.pop("$id", None)
            for v in node.values():
                _walk(v, False)
        elif isinstance(node, list):
            for v in node:
                _walk(v, False)
    _walk(schema, True)


def _first_error(validator: Any, value: Any, label: str) -> None:
    errors = sorted(validator.iter_errors(value), key=lambda e: list(e.absolute_path))
    if not errors:
        return
    err = errors[0]
    pointer = ".".join(str(p) for p in err.absolute_path) or "/"
    raise ServiceError(
        "BAD_PARAMS" if label == "params" else "BAD_RESULT",
        tr(f"{label} ungueltig: {err.validator}@{pointer}",
           f"{label} invalid: {err.validator}@{pointer}"),
    )


# ---------------------------------------------------------------------------
# Tools-Loader
# ---------------------------------------------------------------------------

_REQUIRED_TOOLS = ("ffmpeg", "ffprobe")
_OPTIONAL_TOOLS = ("python", "node", "electron")


def _load_tools(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise ServiceError("TOOLS_CONFIG_MISSING", tr("tools.json fehlt", "tools.json is missing"))
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ServiceError("TOOLS_CONFIG_INVALID", tr("tools.json unlesbar",
                                                      "tools.json cannot be read")) from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("tools"), dict):
        raise ServiceError("TOOLS_CONFIG_INVALID", tr("tools.json Struktur",
                                                      "tools.json has the wrong structure"))
    tools_in = doc["tools"]
    out: dict[str, str] = {}
    for key in _REQUIRED_TOOLS + _OPTIONAL_TOOLS:
        entry = tools_in.get(key)
        if entry is None:
            if key in _REQUIRED_TOOLS:
                raise ServiceError("TOOLS_CONFIG_INVALID", tr(f"Werkzeug {key} fehlt",
                                                              f"Tool {key} is missing"))
            continue
        if not isinstance(entry, dict):
            raise ServiceError("TOOLS_CONFIG_INVALID", tr(f"Werkzeug {key} ungueltig",
                                                          f"Tool {key} is invalid"))
        path_str = entry.get("path")
        expected_sha = entry.get("sha256")
        if not isinstance(path_str, str) or not path_str:
            raise ServiceError("TOOLS_CONFIG_INVALID", tr(f"Werkzeug {key}.path fehlt",
                                                          f"Tool {key}.path is missing"))
        if not isinstance(expected_sha, str) or not _is_sha256(expected_sha.lower()):
            raise ServiceError("TOOLS_CONFIG_INVALID", tr(f"Werkzeug {key}.sha256 fehlt",
                                                          f"Tool {key}.sha256 is missing"))
        resolved = Path(path_str)
        if not resolved.is_absolute():
            raise ServiceError("TOOLS_CONFIG_INVALID", tr(f"Werkzeug {key} nicht absolut",
                                                          f"Tool {key} has no absolute path"))
        if not resolved.is_file():
            raise ServiceError("TOOLS_MISSING", tr(f"Werkzeug {key} nicht vorhanden",
                                                   f"Tool {key} not found"))
        observed = _tool_digest(resolved)
        if observed != expected_sha.lower():
            raise ServiceError("TOOLS_HASH_MISMATCH", tr(f"Werkzeug {key} SHA256",
                                                         f"Tool {key} does not match its SHA256"))
        out[key] = str(resolved)
    return out


def _tool_digest(path: Path) -> str:
    """SHA-256 eines Werkzeugs ueber den gemeinsamen Identitaets-Cache.

    Jeder Import und jeder Render fragt denselben Hash ueber
    ``contracts.tool_sha256`` ab. Bisher rechnete der Start ihn mit einer
    eigenen Funktion und der erste Import rechnete ihn noch einmal: bei den
    "full build"-Binaries (je rund 240 MB) kostete das doppelt.
    """
    from .lib.contracts import tool_sha256
    try:
        return tool_sha256(path)
    except (OSError, ValueError):
        return _sha256_file(path)


def _is_sha256(value: str) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------

_CODE_ONLY = re.compile(r"^[A-Z][A-Z0-9_]*(?::[A-Za-z0-9_.-]+)?$")
_CODE_SUFFIX = re.compile(r"^(?P<message>.*\S)\s*\((?P<code>[A-Z][A-Z0-9_]*)\)\s*$", re.S)


def _code_and_message(exc: BaseException) -> tuple[str, str]:
    """Stabiler Fehlercode und lesbare Meldung aus einer Handler-Ausnahme.

    Die Handler melden Fehler als ``ValueError``. Frueher wurde der ganze
    Ausnahmetext als *Code* gesendet; sobald ein Modul eine lesbare Meldung
    ("... (STALE_STATE_VERSION)") statt des nackten Codes wirft, wuerde der
    Satz zum Code und nichts auf der anderen Seite koennte ihn mehr zuordnen.
    Reihenfolge: Attribut ``code``; reiner Code als Text; Code in Klammern am
    Ende der Meldung; sonst ``INVALID`` mit dem Text als Meldung.
    """
    text = str(exc)
    code = getattr(exc, "code", None)
    if isinstance(code, str) and _CODE_ONLY.match(code):
        return code, text or code
    if _CODE_ONLY.match(text):
        return text, text
    hit = _CODE_SUFFIX.match(text)
    if hit:
        return hit.group("code"), hit.group("message")
    return "INVALID", text or "INVALID"


class Controller:
    """Haelt optional genau ein geoeffnetes Projekt und dispatcht Methoden."""

    def __init__(self, *, contract: Mapping[str, Any], tools: dict[str, str],
                 project: Optional[Project] = None,
                 extra_contracts: Optional[Mapping[str, Mapping[str, Any]]] = None,
                 extra_modules: Optional[
                     Mapping[str, _DispatchImpl]] = None,
                 schema_check_cache: Optional[Path] = None) -> None:
        self._contract: dict[str, Any] = dict(contract)
        # Zusatz-Maps mergen; Duplikate sind ein Startfehler, weil sonst das
        # Ergebnis- und Params-Schema einer Methode mehrdeutig waere.
        self._extra_impls: dict[str, _DispatchImpl] = {}
        if extra_contracts:
            for name, sub in extra_contracts.items():
                impl = (extra_modules or {}).get(name)
                if impl is None:
                    raise ServiceError("CONTRACT_INVALID",
                                       tr(f"Map {name} ohne Dispatch-Modul",
                                          f"Map {name} has no dispatch module"))
                for method in sub.keys():
                    if method in self._contract:
                        raise ServiceError("CONTRACT_INVALID",
                                           tr(f"Methode {method} doppelt definiert",
                                              f"Method {method} is defined twice"))
                    self._contract[method] = sub[method]
                    self._extra_impls[method] = impl
        self._validators = _build_validators(self._contract, schema_check_cache)
        self._tools = dict(tools)
        self._project = project
        self._shutdown = False
        self._epoch = (project.epoch if project else 0)
        self._registry: dict[str, Callable[[str, Mapping[str, Any]], dict[str, Any]]] = {
            "import.preview": self._call_ingest,
            "import.commit": self._call_ingest,
            "tracks.list": self._call_ingest,
            "editor.commit": self._call_cuts,
            "proposal.list": self._call_cuts,
            "proposal.adopt": self._call_cuts,
            "proposal.dismiss": self._call_cuts,
            "candidates.list": self._call_library,
            "candidates.detail": self._call_library,
            "media.info": self._call_library,
            "media.peaks": self._call_library,
            "editor.save_draft": self._call_library,
            "editor.get_draft": self._call_library,
            "editor.reset": self._call_library,
            "review.set": self._call_review,
            "review.bulk": self._call_review,
            "review.undo": self._call_review,
            "review.action": self._call_review,
            "export.preview": self._call_delivery,
            "export.start": self._call_delivery,
            "export.verify": self._call_delivery,
            "export.recover": self._call_delivery,
            "export.status": self._call_delivery,
        }
        # Kontraktmethoden ohne Dispatch-Pfad (auch Zusatz-Maps) sind ein
        # harter Startfehler.
        missing = sorted(
            set(self._contract) - _LIFECYCLE_METHODS - set(self._registry)
            - set(self._extra_impls)
        )
        if missing:
            raise ServiceError("CONTRACT_INVALID", tr(f"Kein Handler fuer: {','.join(missing)}",
                                                      f"No handler for: {','.join(missing)}"))
        # Verweise auf Zusatz-Maps nur wo Schema unterstuetzt. Jede Methode
        # erhaelt einen eigenen Handler, der die Map plus Methodennamen kennt.
        for name, impl in self._extra_impls.items():
            self._registry[name] = self._wrap_extra(name, impl)

    # -- Properties ------------------------------------------------------

    @property
    def project(self) -> Optional[Project]:
        return self._project

    @property
    def shutdown_requested(self) -> bool:
        return self._shutdown

    @property
    def epoch(self) -> str:
        return str(self._epoch)

    @property
    def contract(self) -> Mapping[str, Any]:
        """Read-only-Sicht auf die geladene Methoden-Map (fuer CLI)."""
        return self._contract

    # -- Background tick -------------------------------------------------

    def tick(self) -> None:
        """Owner-Thread-Hook: Batch-Tick, falls ein Projekt offen ist.

        Kein Tick waehrend einer offenen Transaktion (``mutate`` laeuft
        synchron im selben Thread); ``batch.tick`` prueft das selbst und
        gibt bei Bedarf ``None`` zurueck. Fehler werden geloggt, nie
        eskaliert (der Controller bleibt lebendig).
        """
        project = self._project
        if project is None or self._shutdown:
            return
        try:
            from . import batch as _batch  # local import: optional
        except Exception:  # pragma: no cover - fehlendes Modul ist kein Tick-Fehler
            return
        try:
            _batch.tick(project, self._tools)
        except Exception:  # noqa: BLE001 - Tick darf Controller nicht kippen
            import logging
            logging.getLogger(__name__).warning("batch_tick_failed")

    # -- Public dispatch -------------------------------------------------

    def dispatch(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        if method not in self._contract:
            raise ServiceError("UNKNOWN_METHOD", tr("Methode nicht erlaubt", "Method not allowed"))
        if not isinstance(params, Mapping):
            raise ServiceError("BAD_PARAMS", tr("Objekt erwartet", "Expected object"))
        if method == "shutdown" and self._shutdown:
            # idempotent
            return {"ok": True}
        _first_error(self._validators[method]["params"], dict(params), "params")
        if method in _LIFECYCLE_METHODS:
            result = self._handle_lifecycle(method, dict(params))
        else:
            if self._project is None:
                raise ServiceError("NO_PROJECT", tr("Kein Projekt geoeffnet", "No project is open"))
            handler = self._registry.get(method)
            if handler is None:
                raise ServiceError("UNKNOWN_METHOD", tr("Methode nicht erlaubt", "Method not allowed"))
            try:
                result = handler(method, dict(params))
            except StoreError as exc:
                details = {"source": "store"}
                extra = getattr(exc, "details", None)
                if isinstance(extra, Mapping):
                    # z. B. Exportfehler: welche Datei, welcher Vorschlag.
                    details.update({str(k): v for k, v in extra.items()})
                raise ServiceError(exc.code, str(exc) or exc.code,
                                   details=details) from exc
            except ValueError as exc:
                code, message = _code_and_message(exc)
                raise ServiceError(code, message) from exc
            except subprocess.TimeoutExpired as exc:
                # Ein Werkzeug (FFmpeg/FFprobe) hat nicht rechtzeitig
                # geantwortet. Das ist ein benennbarer, wiederholbarer Fehler
                # und kein interner Absturz.
                raise ServiceError("TOOL_TIMEOUT",
                                   tr("Ein Werkzeug hat nicht rechtzeitig geantwortet. "
                                      "Bitte erneut versuchen.",
                                      "A tool did not respond in time. Please try again.")) from exc
        if not isinstance(result, Mapping):
            raise ServiceError("INTERNAL", tr("Handler lieferte kein Objekt",
                                              "Handler did not return an object"))
        _first_error(self._validators[method]["result"], dict(result), "result")
        return dict(result)

    # -- Lifecycle -------------------------------------------------------

    def _handle_lifecycle(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        if method == "hello":
            version = params.get("protocol_version")
            if not isinstance(version, int) or isinstance(version, bool):
                raise ServiceError("BAD_PARAMS", tr("protocol_version muss integer sein",
                                                    "protocol_version must be an integer"))
            if version != PROTOCOL_VERSION:
                raise ServiceError("PROTOCOL_MISMATCH",
                                   tr("Protokollversion nicht unterstuetzt",
                                      "Protocol version not supported"))
            return {
                "protocol_version": PROTOCOL_VERSION,
                "epoch": self.epoch,
                "build": BUILD,
                "features": list(FEATURES),
            }
        if method == "ui.language":
            return {"lang": set_language(params["lang"])}
        if method == "doctor":
            return self._doctor()
        if method == "get_state":
            return self._state()
        if method == "project.create":
            return self._project_create(params)
        if method == "project.open":
            return self._project_open(params)
        if method == "project.close":
            return self._project_close()
        if method == "shutdown":
            self._shutdown = True
            if self._project is not None:
                self._close_project_safely()
                self._project = None
            return {"ok": True}
        raise ServiceError("UNKNOWN_METHOD", tr("Methode nicht erlaubt", "Method not allowed"))

    def _close_project_safely(self) -> None:
        """Schliessen des Projekts mit Shutdown-Hook der Batch-Schicht.

        ``batch.shutdown(p)`` stoppt Worker und loescht Scratch; Fehler
        werden auf stderr geloggt, nie an den Caller eskaliert. Der Store-
        Close passiert danach und gibt das OS-Lock frei.
        """
        project = self._project
        if project is None:
            return
        try:
            from . import batch as _batch
            _batch.shutdown(project)
        except Exception:  # noqa: BLE001 - Close-Pfad
            import logging
            logging.getLogger(__name__).warning("batch_shutdown_failed")
        try:
            project.close()
        except Exception:  # noqa: BLE001 - Store-Close darf nie blockieren
            import logging
            logging.getLogger(__name__).error("project_close_failed")

    def _doctor(self) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        fatal = False

        def _add(code: str, status: str, detail: str = "") -> None:
            nonlocal fatal
            checks.append({"code": code, "status": status, "detail": detail})
            if status == "fail":
                fatal = True

        _add("python", "ok", sys.version.split()[0])

        import sqlite3
        from .store import sqlite_wal_fixed
        sqlite_version = sqlite3.sqlite_version
        sqlite_ok = sqlite_wal_fixed(sqlite_version)
        _add("sqlite", "ok" if sqlite_ok else "fail", sqlite_version)

        _add("jsonschema", "ok" if Draft202012Validator is not None else "fail",
             getattr(jsonschema, "__version__", "unknown"))

        for key in _REQUIRED_TOOLS:
            path = self._tools.get(key)
            if not path:
                _add(f"tool.{key}", "fail", "missing")
                continue
            _add(f"tool.{key}", "ok", key)
            try:
                proc = subprocess.run(
                    [path, "-version"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=5,
                    shell=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                _add(f"tool.{key}.version", "fail", "exec")
                continue
            if proc.returncode != 0:
                _add(f"tool.{key}.version", "fail", f"exit={proc.returncode}")
                continue
            head = proc.stdout.decode("utf-8", errors="replace").splitlines()
            _add(f"tool.{key}.version", "ok", (head[0] if head else "")[:120])

        _add("contract", "ok" if self._contract else "fail",
             tr(f"{len(self._contract)} methoden", f"{len(self._contract)} methods"))
        _add("extra_maps", "ok",
             ",".join(sorted({m.split(".")[0] for m in self._extra_impls})) or tr("keine", "none"))

        return {"ok": not fatal, "checks": checks}

    def _state(self) -> dict[str, Any]:
        if self._project is None:
            return {"epoch": self.epoch, "project": None}
        return {
            "epoch": self.epoch,
            "project": {
                "project_id": self._project.id,
                "root_name": self._project.root.name,
                "schema_version": SCHEMA_VERSION,
            },
        }

    def _project_create(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self._project is not None:
            raise ServiceError("PROJECT_ALREADY_OPEN", tr("Projekt bereits geoeffnet",
                                                          "A project is already open"))
        root = _require_absolute_dir_path(params.get("root"))
        name = params.get("name", tr("Projekt", "Project"))
        if not isinstance(name, str) or not name.strip():
            raise ServiceError("BAD_NAME", tr("Projektname fehlt", "Project name is missing"))
        if root.exists():
            if not root.is_dir():
                raise ServiceError("BAD_ROOT", tr("root ist keine Verzeichnis",
                                                  "The project path is not a folder"))
            if any(root.iterdir()):
                raise ServiceError("ROOT_NOT_EMPTY", tr("Projektordner ist nicht leer",
                                                        "The project folder is not empty"))
        else:
            root.mkdir(parents=True, exist_ok=False)
        try:
            project = Project.create(root, name=name)
        except StoreError as exc:
            raise ServiceError(exc.code, str(exc) or exc.code) from exc
        self._project = project
        self._epoch = project.epoch
        return {
            "project_id": project.id,
            "name": name,
            "epoch": self.epoch,
            "schema_version": SCHEMA_VERSION,
        }

    def _project_open(self, params: Mapping[str, Any]) -> dict[str, Any]:
        if self._project is not None:
            raise ServiceError("PROJECT_ALREADY_OPEN", tr("Projekt bereits geoeffnet",
                                                          "A project is already open"))
        root = _require_absolute_dir_path(params.get("root"))
        if not root.is_dir():
            raise ServiceError("BAD_ROOT", tr("root fehlt", "The project folder is missing"))
        if not (root / DB_NAME).is_file() or not (root / META_NAME).is_file():
            raise ServiceError("PROJECT_MISSING", tr("Kein Projekt im Ordner",
                                                     "There is no project in this folder"))
        try:
            project = Project.open(root)
        except StoreError as exc:
            raise ServiceError(exc.code, str(exc) or exc.code) from exc
        row = project.db.execute("SELECT name FROM project").fetchone()
        name = row["name"] if row else ""
        self._project = project
        self._epoch = project.epoch
        return {
            "project_id": project.id,
            "name": name,
            "epoch": self.epoch,
            "schema_version": SCHEMA_VERSION,
        }

    def _project_close(self) -> dict[str, Any]:
        if self._project is None:
            return {"project_id": None, "closed": True}
        pid = self._project.id
        self._close_project_safely()
        self._project = None
        self._epoch = 0
        return {"project_id": pid, "closed": True}

    # -- Domain dispatcher ----------------------------------------------

    def _call_ingest(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        assert self._project is not None
        return ingest.handle(self._project, self._tools, method, params)

    def _call_cuts(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        assert self._project is not None
        return cuts.handle(self._project, self._tools, method, params)

    def _call_library(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        assert self._project is not None
        return library.handle(self._project, self._tools, method, params)

    def _call_review(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        assert self._project is not None
        return review.handle(self._project, self._tools, method, params)

    def _call_delivery(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        assert self._project is not None
        return delivery.handle(self._project, self._tools, method, params)

    def _wrap_extra(self, method: str, impl: _DispatchImpl) -> Callable[
            [str, Mapping[str, Any]], dict[str, Any]]:
        """Adapter fuer Methoden aus Zusatz-Maps (batch/requests/extras).

        ``method`` ist der gebundene Methodenname (z.B. ``naming.preview``),
        der implizit an die Map weitergereicht wird; der Controller-Dispatch
        ruft den Handler mit demselben Namen auf.
        """
        bound = method
        tools = self._tools

        def _handler(_method: str, params: Mapping[str, Any]) -> dict[str, Any]:
            current = self._project
            if current is None:
                raise ServiceError("NO_PROJECT", tr("Kein Projekt geoeffnet", "No project is open"))
            return impl(current, tools, bound, params)

        return _handler


# ---------------------------------------------------------------------------
# Statische Helfer
# ---------------------------------------------------------------------------

def _require_absolute_dir_path(value: Any) -> Path:
    if not isinstance(value, str) or not value:
        raise ServiceError("BAD_ROOT", tr("root fehlt", "The project folder is missing"))
    if "\x00" in value:
        raise ServiceError("BAD_ROOT", tr("root enthaelt NUL",
                                          "The project path contains a NUL character"))
    if not os.path.isabs(value):
        raise ServiceError("BAD_ROOT", tr("root muss absolut sein",
                                          "The project path must be absolute"))
    return Path(value)


# An installed app has no repository around it: the desktop shell keeps the
# tool configuration with the user's settings and names it here.
TOOLS_CONFIG_ENV = "FOLEY_TOOLS_CONFIG"
TOOL_CACHE_NAME = "tools-cache.json"


def _resolve_tools_config(repo_root: Optional[Path] = None) -> Path:
    if repo_root is None:
        named = os.environ.get(TOOLS_CONFIG_ENV, "").strip()
        if named:
            path = Path(named)
            if not path.is_absolute():
                raise ServiceError("TOOLS_CONFIG_INVALID",
                                   tr(f"{TOOLS_CONFIG_ENV} muss ein absoluter Pfad sein",
                                      f"{TOOLS_CONFIG_ENV} must be an absolute path"))
            return path
        repo_root = _CTR_ROOT.parent
    return repo_root / ".local" / "tools.json"


def _use_tool_cache(tools_config: Path) -> Path:
    """Keep tool hashes next to the configuration that pins them.

    Set in the environment so that worker processes share the file; see
    ``contracts.tool_sha256`` for what a stored hash is trusted for.
    """
    from .lib.contracts import TOOL_CACHE_ENV
    cache = Path(os.path.abspath(tools_config)).with_name(TOOL_CACHE_NAME)
    os.environ[TOOL_CACHE_ENV] = str(cache)
    return cache


def _discover_extra_contracts() -> tuple[
        dict[str, dict[str, Any]], dict[str, _DispatchImpl]]:
    """Laedt ``contracts/{batch,requests,extras}.json`` (nur wenn vorhanden).

    Fuer jede vorhandene Map muss ein passendes Dispatch-Modul importierbar
    sein; ``METHODS`` und ``handle`` sind Pflicht. Kein Platzhalter: fehlt
    einer der beiden, ist der Start unmöglich. Map-Duplikate werden in
    ``Controller.__init__`` erkannt.
    """
    contracts: dict[str, dict[str, Any]] = {}
    modules: dict[str, _DispatchImpl] = {}
    for map_name, module_path in _EXTRA_MAPS:
        path = _CTR_ROOT / "contracts" / f"{map_name}.json"
        if not path.is_file():
            continue
        sub = _load_contract_map(path, shared_dir=_SHARED_DIR)
        try:
            mod = importlib.import_module(module_path)
        except ModuleNotFoundError as exc:
            # Waehrend der Entwicklung kann die Map bereits existieren, das
            # Partner-Modul aber noch nicht. Nur exakt dieses Modul wird
            # uebersprungen; fehlende Abhaengigkeiten im Modul selbst nicht.
            if exc.name == module_path:
                continue
            raise ServiceError("CONTRACT_INVALID",
                               tr(f"Modulabhaengigkeit fuer {map_name} fehlt",
                                  f"A module needed by {map_name} is missing")) from exc
        except ImportError as exc:
            raise ServiceError("CONTRACT_INVALID",
                               tr(f"Module {module_path} fehlt fuer {map_name}",
                                  f"Module {module_path} is missing for {map_name}")) from exc
        handle = getattr(mod, "handle", None)
        methods = getattr(mod, "METHODS", None)
        if not callable(handle) or not isinstance(methods,
                                                  (frozenset, tuple, list, set)):
            raise ServiceError("CONTRACT_INVALID",
                               tr(f"{module_path} ohne handle/METHODS",
                                  f"{module_path} has no handle/METHODS"))
        method_set = set(methods)
        # Jede Methode der Map muss vom Modul implementiert sein.
        missing = [m for m in sub.keys() if m not in method_set]
        if missing:
            raise ServiceError("CONTRACT_INVALID",
                               tr(f"{module_path} fehlt: {','.join(sorted(missing))}",
                                  f"{module_path} lacks: {','.join(sorted(missing))}"))
        contracts[map_name] = sub
        modules[map_name] = handle  # type: ignore[assignment]
    return contracts, modules


def build_controller(*, tools_config: Optional[Path] = None,
                     initial_root: Optional[Path] = None) -> Controller:
    cfg = tools_config or _resolve_tools_config()
    _use_tool_cache(cfg)
    tools = _load_tools(cfg)
    contract = _load_contract()
    extra_contracts, extra_modules = _discover_extra_contracts()
    project: Optional[Project] = None
    if initial_root is not None:
        project = Project.open(initial_root)
    return Controller(contract=contract, tools=tools, project=project,
                      extra_contracts=extra_contracts,
                      extra_modules=extra_modules,
                      schema_check_cache=Path(os.path.abspath(cfg)).with_name(SCHEMA_CHECK_NAME))


def verify_export_dir(path: Path) -> dict[str, Any]:
    """CLI ``verify --export`` -- DB-freie Manifest-Pruefung."""
    return delivery.verify_export(Path(path))


__all__ = [
    "Controller",
    "build_controller",
    "verify_export_dir",
    "CONTRACT_ID",
    "PROTOCOL_VERSION",
]
