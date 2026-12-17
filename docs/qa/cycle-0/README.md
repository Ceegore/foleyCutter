# QA Cycle 0 — Coverage-Baseline (2026-12-17, korrigiert)

**Produkt-Ausgangsstand:** Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`, Paket `20261216-214157`. **Kein Produktcode geändert, kein neuer Build in Cycle 0.**

## Zweck
Erster Basislauf der QA-Kampagne zu [QA-Testplan 1](../../QA_TEST_PLAN_100.md). Werkzeuge einrichten, bestehende Tests unter Coverage ausführen, blinde Flecken sichtbar machen. **Keine Freigabe, keine Plan-1-Sättigung.** Plan 2 (Black Spots) ist absichtlich noch nicht erstellt.

## Messkorrektur (wichtig)
Die erste Messung erfasste nur **34 von 39** Paketdateien. Ursache: `engine/foley_engine/lib` ist ein Namespace-Verzeichnis ohne `__init__.py`; bei modulbasierter Coverage-Quelle scant coverage.py dort keine nie importierten Dateien. Die fünf fehlenden Dateien sind:

| Datei | Statements | Branches | Funktionen |
|---|---:|---:|---:|
| `lib/benchmark_calibration.py` | 94 | 28 | 11 |
| `lib/calibration.py` | 135 | 28 | 16 |
| `lib/calibration_sampling.py` | 40 | 8 | 2 |
| `lib/policy.py` | 14 | 8 | 2 |
| `lib/source_copy.py` | 57 | 18 | 3 |
| **Summe** | **340** | **90** | **34** |

Kein Test importierte diese Dateien; sie wurden mit 0 % Line/Branch/Funktion in die Baseline aufgenommen. Die ursprünglichen 34-Datei-Berichte sind als `*-incomplete-34-of-39.*` archiviert und nicht die maßgebliche Baseline. Details: [baseline-correction.txt](baseline-correction.txt).

## Korrigierte Python-Werte (39 Dateien)
- Werkzeug: coverage.py 7.18.0, Branch-Modus, Subprozess-Erfassung.
- Ergebnis: 260 bestanden, 4 übersprungen, Exit 0, 1.062,08 s; 19 Prozess-Datendateien kombiniert.
- **10.959 Statements, 7.645 ausgeführt = 69,76 % Line.**
- **2.628 / 4.654 Branches = 56,47 % Branch.**
- **609 / 741 Funktionen = 82,19 % Funktion.**
- Klassen 10/15; kombinierte Coverage 65,80 %; 3.314 fehlende Statements, 2.026 fehlende Branch-Ziele, 132 nicht ausgeführte Funktionen; 54 bestehende `excluded_lines` (Audit offen).
- Die vier Skips sind bekannte POSIX-/Symlink-Portabilitätsfälle.

## Bewusste Grenzen
- Alle fünf vorher fehlenden Dateien sind nicht importierter Kalibrierungs-/Referenzcode (0 %). `policy.py` wird in Cycle 1 bereits getestet.
- Renderer (27 TS/TSX, 9.004 Zeilen), `main/index.mjs`, `preload/index.cjs` und die Skripte sind in dieser Baseline nicht erfasst.
- E2E-/Installationsläufe wurden in Cycle 0 nicht neu erhoben; es gab keine Produktänderung.
- Die temporären QA-Rohdaten unter `.local/qa/coverage/cycle-0/` wurden nach der Auswertung wegen Speicherplatzmangels auf D: entfernt. Die hier versionierten Nachweise und die Angaben zur Korrektur bleiben erhalten; der Lauf ist mit dem inzwischen ergänzten Runner reproduzierbar.

## Artefakte
- [python-coverage-corrected.md](python-coverage-corrected.md) — maßgebliche 39-Datei-Tabelle mit nicht ausgeführten Funktionen
- [baseline-correction.txt](baseline-correction.txt) — Nachweis der Ergänzung der fünf 0-%-Dateien
- [python-coverage-incomplete-34-of-39.txt](python-coverage-incomplete-34-of-39.txt) — ursprünglicher 34-Datei-Rohtext (nicht maßgeblich)
- [python-function-coverage-incomplete-34-of-39.md](python-function-coverage-incomplete-34-of-39.md) — ursprüngliche 34-Datei-Funktionstabelle (nicht maßgeblich)
- [python-pytest.txt](python-pytest.txt) — pytest-Zusammenfassung
- [node-coverage.txt](node-coverage.txt) — Cycle-0-Node-Basis (32 Tests)
- [excluded-lines-audit.txt](excluded-lines-audit.txt) — bestehende `pragma: no cover`-Zeilen
