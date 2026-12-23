"""English and German engine texts: selection, switching and completeness."""
from __future__ import annotations

import ast
import errno
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from foley_engine import FEATURES, controller, delivery, export_managed, extras
from foley_engine import requests, review, store, workers
from foley_engine import __main__ as cli
from foley_engine.lib import i18n, rpc
from foley_engine.lib.i18n import Messages, set_language, tr

ENGINE = Path(__file__).resolve().parents[1]
PACKAGE = ENGINE / "foley_engine"


# --- choosing the language ---------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    (None, "en"), ("en", "en"), ("de", "de"), ("", "en"), ("fr", "en"), ("DE", "en"),
])
def test_language_of_a_fresh_process(value, expected):
    env = {k: v for k, v in os.environ.items() if k != i18n.ENV_VAR}
    env["PYTHONPATH"] = str(ENGINE)
    if value is not None:
        env[i18n.ENV_VAR] = value
    done = subprocess.run(
        [sys.executable, "-B", "-c",
         "from foley_engine.lib.i18n import language, tr; print(language(), tr('ja', 'yes'))"],
        env=env, capture_output=True, text=True, timeout=120, check=True)
    assert done.stdout.split() == [expected, "ja" if expected == "de" else "yes"]


@pytest.mark.parametrize("value, text", [
    (None, "controller requires --stdio"),
    ("de", "controller benoetigt --stdio"),
])
def test_command_line_reads_the_environment_at_start(monkeypatch, capsys, value, text):
    set_language("en" if value == "de" else "de")  # must be replaced by the start
    if value is None:
        monkeypatch.delenv(i18n.ENV_VAR)
    else:
        monkeypatch.setenv(i18n.ENV_VAR, value)
    with pytest.raises(SystemExit):
        cli.main(["controller"])
    assert text in capsys.readouterr().err


def test_setter_updates_the_environment_and_rejects_other_languages():
    assert set_language("en") == "en"
    assert os.environ[i18n.ENV_VAR] == "en"
    with pytest.raises(ValueError, match="BAD_LANGUAGE"):
        set_language("fr")
    assert i18n.language() == "en"


# --- ui.language ---------------------------------------------------------------

@pytest.fixture
def ctl():
    contracts, modules = controller._discover_extra_contracts()
    return controller.Controller(contract=controller._load_contract(), tools={},
                                 extra_contracts=contracts, extra_modules=modules)


def test_ui_language_switches_with_and_without_a_project(ctl, tmp_path):
    assert "ui.language" in FEATURES
    for lang in ("en", "en", "de"):
        assert ctl.dispatch("ui.language", {"lang": lang}) == {"lang": lang}
    ctl.dispatch("project.create", {"root": str(tmp_path / "p"), "name": "x"})
    try:
        texts = {}
        for lang in ("en", "de"):
            assert ctl.dispatch("ui.language", {"lang": lang}) == {"lang": lang}
            with pytest.raises(rpc.ServiceError) as err:
                ctl.dispatch("project.create", {"root": str(tmp_path / "q")})
            assert err.value.code == "PROJECT_ALREADY_OPEN"
            texts[lang] = err.value.message
    finally:
        ctl.dispatch("project.close", {})
    assert texts == {"en": "A project is already open", "de": "Projekt bereits geoeffnet"}


@pytest.mark.parametrize("params", [
    {}, {"lang": "fr"}, {"lang": None}, {"lang": 1}, {"lang": "en", "extra": 1},
])
def test_ui_language_is_validated_by_the_contract(ctl, params):
    with pytest.raises(rpc.ServiceError) as err:
        ctl.dispatch("ui.language", params)
    assert err.value.code == "BAD_PARAMS"
    assert i18n.language() == "de"


def test_controller_process_starts_in_the_given_language_and_switches():
    code = ("from foley_engine import __main__ as cli, controller\n"
            "c = controller.Controller(contract=controller._load_contract(), tools={})\n"
            "cli._run_controller_loop(c, None)\n")
    calls = [("tracks.list", {}), ("ui.language", {"lang": "en"}), ("tracks.list", {}),
             ("shutdown", {})]
    sent = "".join(json.dumps({"v": 1, "type": "request", "id": str(n), "method": method,
                               "params": params}) + "\n"
                   for n, (method, params) in enumerate(calls))
    done = subprocess.run(
        [sys.executable, "-B", "-c", code], input=sent.encode(), capture_output=True,
        env={**os.environ, "PYTHONPATH": str(ENGINE), i18n.ENV_VAR: "de"}, timeout=120)
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert answers[0]["error"]["message"] == "Kein Projekt geoeffnet"
    assert answers[1]["result"] == {"lang": "en"}
    assert answers[2]["error"]["message"] == "No project is open"


def _report_language(conn):
    conn.send((i18n.language(), tr("ja", "yes")))
    conn.close()


@pytest.mark.parametrize("lang, word", [("en", "yes"), ("de", "ja")])
def test_worker_started_after_a_switch_uses_the_new_language(ctl, lang, word):
    ctl.dispatch("ui.language", {"lang": lang})
    ctx = workers.spawn_context()
    receiver, sender = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_report_language, args=(sender,))
    proc.start()
    sender.close()
    try:
        assert receiver.poll(120)
        assert receiver.recv() == (lang, word)
    finally:
        receiver.close()
        proc.join(60)


# --- texts of each module --------------------------------------------------------

def _error_text(call):
    with pytest.raises(Exception) as err:
        call()
    return getattr(err.value, "message", None) or str(err.value)


def _duplicate_stem():
    row = {"base_name": "door", "label": "Door"}
    return requests._duplicate_stems([{**row, "external_key": "A1"}],
                                     [{**row, "external_key": "B2"}])[0]["message"]


def _note():
    return requests._naming_note({"locked": False, "conflict": False,
                                  "exported_as": ["a.wav", "b.wav"]})


def _oversized_response():
    class Stream:
        def write(self, line):
            self.line = line

        def flush(self):
            pass

    stream = Stream()
    cli._StdoutWriter(stream).write({"id": "1", "result": "x" * rpc.MAX_LINE})
    return json.loads(stream.line)["error"]["message"]


SAMPLES = {
    "controller": (lambda: _error_text(lambda: controller._require_absolute_dir_path("p")),
                   "root muss absolut sein", "The project path must be absolute"),
    "main": (_oversized_response, "Ergebnis zu gross", "The result is too large"),
    "rpc": (lambda: rpc.dispatch_request(
                {"v": 1, "type": "request", "id": "1", "method": "nope", "params": {}},
                {})["error"]["message"],
            "Methode nicht erlaubt", "Method not allowed"),
    "store": (lambda: _error_text(lambda: store._canonical({"a": {1}})),
              "Typ set nicht erlaubt", "Type set not allowed"),
    "review": (lambda: review.MESSAGES["UNKNOWN_CANDIDATE"],
               "Der Clip existiert nicht mehr.", "The clip no longer exists."),
    "extras": (lambda: _error_text(lambda: extras.handle(
                   None, {}, "separator.run", {})),
               "Die Quellentrennung ist nicht verfügbar: Es ist kein Modell freigegeben. "
               "(SEPARATOR_MODEL_NOT_AVAILABLE)",
               "Source separation is not available: no model has been approved. "
               "(SEPARATOR_MODEL_NOT_AVAILABLE)"),
    "delivery": (lambda: str(delivery._io_error(
                     OSError(errno.EACCES, "denied"), name="a.wav")),
                 "\u201ea.wav\u201c ist gesperrt oder schreibgeschuetzt. Programme schliessen, "
                 "die darauf zugreifen, und erneut versuchen.",
                 "\u201ca.wav\u201d is locked or write-protected. Close any programs that are "
                 "using it and try again."),
    "delivery, no name": (lambda: str(delivery._io_error(OSError(errno.EACCES, "denied"))),
                          "Eine Datei oder ein Ordner im Ziel ist gesperrt oder "
                          "schreibgeschuetzt. Programme schliessen, die darauf zugreifen, "
                          "und erneut versuchen.",
                          "A file or folder in the target is locked or write-protected. "
                          "Close any programs that are using it and try again."),
    "export_managed": (lambda: _error_text(lambda: export_managed._real_local_abs("p", "BAD")),
                       "Pfad muss absolut sein", "Path must be absolute"),
    "requests, issue": (lambda: requests._issue("warning", "UNKNOWN_FIELD", line=7,
                                                rid="A1", detail="colour")["message"],
                        "Zeile 7 (A1): Unbekanntes Feld wird ignoriert. [colour]",
                        "Line 7 (A1): Unknown field is ignored. [colour]"),
    "requests, entry": (lambda: requests._issue("warning", "NAME_REQUIRED", row=3)["message"],
                        "Eintrag 3: Dem Eintrag fehlt ein Name (Dateiname oder Bezeichnung).",
                        "Entry 3: The entry has no name (file name or label)."),
    "requests, JSON": (lambda: _error_text(lambda: requests._parse_json('{"requests": [\n x]}')),
                       "Das JSON ist in Zeile 2, Spalte 2 fehlerhaft. (JSON_BLOCK_INVALID)",
                       "The JSON has an error in line 2, column 2. (JSON_BLOCK_INVALID)"),
    "requests, duplicate": (_duplicate_stem,
                            'Die Aufträge B2 ("Door") und A1 ("Door") ergeben denselben '
                            'Dateinamen "door". Ihre Clips teilen sich die Variantennummern '
                            "und sind am Namen nicht zu unterscheiden.",
                            'The requests B2 ("Door") and A1 ("Door") result in the same file '
                            'name "door". Their clips share the clip numbers and cannot be '
                            "told apart by name."),
    "requests, rename": (_note,
                         "Bereits exportiert als a.wav, b.wav. Die ausgelieferte Datei ändert "
                         "sich erst beim nächsten Export.",
                         "Already exported as a.wav, b.wav. The delivered file will not change "
                         "until the next export."),
}


@pytest.mark.parametrize("name", SAMPLES)
def test_message_in_both_languages(name):
    produce, german, english = SAMPLES[name]
    assert produce() == german
    set_language("en")
    assert produce() == english


@pytest.mark.parametrize("lang, text", [("de", "Tür zu, Anzahl: 3"), ("en", "Door close, count: 3")])
def test_example_in_the_no_request_message_can_be_imported(lang, text):
    set_language(lang)
    assert requests.MESSAGES["NO_SUPPORTED_REQUESTS"].endswith(text)
    parsed = requests._parse_text(text)["requests"]
    assert [r["expected_count"] for r in parsed] == [3]


def test_replayed_bulk_review_answers_in_the_current_language(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    project = store.Project.create(root, name="x")
    uid = "00000000-0000-4000-8000-000000000001"
    query = {"kind": "review", "mutation_token": "t1", "scope_snapshot": {},
             "items": [{"candidate_id": uid, "revision_id": uid,
                        "expected_state_version": 0, "decision": "rejected"}]}
    try:
        first = review.handle(project, {}, "review.bulk", query)
        set_language("en")
        again = review.handle(project, {}, "review.bulk", query)
    finally:
        project.close()
    assert first["results"][0]["message"] == "Der Clip existiert nicht mehr."
    assert again["results"][0]["message"] == "The clip no longer exists."
    assert again["results"][0]["code"] == first["results"][0]["code"]


# --- nothing left behind ------------------------------------------------------------

# Not shown to anyone: words the request parser accepts, the stream language
# code "und" (undetermined), umlaut folding, and the signature default of
# Project.create (the controller always passes a name).
ALLOWED = {
    *(("requests.py", word) for word in
      ("auftrag", "datei", "nein", "stück", "stückzahl", "unbekannt")),
    ("ingest.py", "und"),
    ("store.py", "Projekt"), ("lib/contracts.py", "ä"), ("lib/contracts.py", "ö"),
    ("lib/contracts.py", "ü"), ("lib/contracts.py", "ß"),
}
GERMAN = re.compile(
    r"[äöüßÄÖÜ]|\b(?:der|die|das|den|dem|ein|eine|einen|und|oder|ist|sind|im|auf|ohne|fuer|"
    r"bitte|kein|keine|keinen|nicht|nur|bereits|schon|muss|darf|duerfen|wird|werden|wurde|"
    r"fehlt|fehlerhaft|fehlgeschlagen|ungueltig|unlesbar|unbekannt|ausserhalb|erlaubt|"
    r"ergebnis|datei|ordner|verzeichnis|pfad|ziel|zeile|eintrag|werkzeug|projekt\w*|"
    r"methoden?|schluessel|auftrag|nein|lieferung|laufwerk|zu gross|benoetigt)\b", re.I)


def _template(node):
    """Text of a string literal; placeholders as ``{expression}``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant)
                       else "{" + ast.unparse(v.value) + "}" for v in node.values)
    return None


def _docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            yield node.value


def _is_call(node, name):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name


def _german_literals(source, name):
    tree = ast.parse(source)
    skip = set()
    for node in ast.walk(tree):
        if _is_call(node, "tr") or _is_call(node, "Messages"):
            skip.update(id(n) for n in ast.walk(node))
        elif isinstance(node, ast.JoinedStr):
            skip.update(id(v) for v in node.values)
        elif isinstance(node, ast.Call) and ast.unparse(node.func) == "re.compile":
            skip.update(id(n) for n in ast.walk(node))  # patterns, not texts
    skip.update(id(n) for n in _docstrings(tree))
    for node in ast.walk(tree):
        text = None if id(node) in skip else _template(node)
        if text and GERMAN.search(text) and (name, text) not in ALLOWED \
                and not text.startswith("(?:"):  # part of a pattern
            yield f"{name}:{node.lineno}: {text}"


def _sources():
    for path in sorted(PACKAGE.rglob("*.py")):
        yield path.relative_to(PACKAGE).as_posix(), path.read_text(encoding="utf-8")


def test_no_german_text_outside_the_helper():
    found = [hit for name, source in _sources() for hit in _german_literals(source, name)]
    assert found == []


def test_the_scan_notices_german_texts():
    source = ('raise E("X", "Pfad fehlt")\nraise E("X", f"Zeile {n}")\n'
              'raise E("X", "Tür")\nraise E("X", tr("Pfad fehlt", "Path is missing"))\n')
    assert [h.split(":")[1] for h in _german_literals(source, "x.py")] == ["1", "2", "3"]


def _placeholders(node):
    return sorted({ast.unparse(v.value) for n in ast.walk(node) if isinstance(n, ast.JoinedStr)
                   for v in n.values if isinstance(v, ast.FormattedValue)})


def test_both_texts_exist_and_use_the_same_placeholders():
    calls = 0
    for name, source in _sources():
        for node in ast.walk(ast.parse(source)):
            if not _is_call(node, "tr") or name == "lib/i18n.py":
                continue
            calls += 1
            where = f"{name}:{node.lineno}"
            german, english = node.args
            assert _placeholders(german) == _placeholders(english), where
            for part in ast.walk(english):
                text = _template(part)
                assert text is None or not GERMAN.search(text), where
    assert calls > 150


@pytest.mark.parametrize("module", [requests, review, extras, export_managed])
def test_message_tables_are_complete(module):
    table = module.MESSAGES
    assert isinstance(table, Messages) and len(table)
    german = dict(table)
    set_language("en")
    english = dict(table)
    for code in table:
        assert german[code].strip() and english[code].strip(), code
        assert german[code] != english[code], code
        assert not GERMAN.search(english[code]), code
