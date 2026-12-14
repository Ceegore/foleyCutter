# Architektur (Entwurf, P0a)

Status: P0a-Grundlage. Kein Produktfeature freigegeben; Gates siehe `docs/STATUS.md` (noch nicht angelegt).

## Entscheidung (ADR-001, Kurzform)

Ein Electron-Fenster (Main/Preload/Renderer) und genau ein Python-Controller mit SQLite. Kein HTTP/RPC-Server, keine zweite GUI, keine parallele DB-Verwaltung in Node. Node besitzt nur OS-Dialoge, sichere Medientokens, Controller-Lifecycle, IPC-Validierung und Markdown-AST-Parsing. Python besitzt Projektzustand, Audioverarbeitung, Provenance und Export.

## Repository-Layout (flach, kein Monorepo-Workspace)

```
.gitignore
package.json                     # Root: Electron 43.2.0, ESM-Main (.mjs), Preload (.cjs), Vite/React/TS
apps/desktop/main/               # Electron-Main (ESM)
apps/desktop/preload/            # Preload (CJS, contextBridge)
apps/desktop/renderer/           # React + TypeScript + Vite
engine/                          # Python-Paket; Start: `python -m foley_engine` mit cwd=engine
engine/foley_engine/
scripts/                         # PowerShell-Skripte und Python-Hilfswerkzeuge
scripts/reference/               # unveränderte Referenzwerkzeuge (doctor.py, license_inventory.py) – nicht produktiv
scripts/test_toolchain.py        # pytest-Suite für scripts/toolchain.py
.locks/                          # (geplant) gepinnte Artefakte; P0a erzeugt nur Kandidaten
.local/                          # ignoriert: tools.json, Ausgaben, Logs
contracts/                       # (geplant) JSON-Schema v1 als einzige Vertragsquelle
migrations/                      # (geplant) autoritative SQL-Migrationsfolge
docs/                            # ARCHITECTURE, decisions, STATUS, BUILD, QA, LICENSES, RELEASE (schrittweise)
third_party/                     # (geplant) inventory.json, notices, SBOM
```

## Sicherheitsgrenzen (P0a-relevant)

- Keine Netzwerkzugriffe zur Laufzeit. `scripts/toolchain.py` und `scripts/doctor.ps1` laden nichts herunter und installieren nichts.
- Werkzeugpfade sind ausschließlich absolute Pfade, die vom Menschen explizit eingetragen (`tools.py enroll`) und anschließend mit festen Argumenten beobachtet werden (`tools.py verify`). `shell=False`, feste Argumentlisten, kurze Timeouts, Log-Größenlimit.
- Auf Windows nur echte `.exe` als Werkzeug; npm-Shims (`.cmd`), Store-Aliase und Symlinks werden abgelehnt.
- Die Hashprüfung erkennt Änderungen gegenüber der Enrollment-Datei. Sie ist ein Integritätsanker für lokale Werkzeuge, kein Krypto-Vertrauensbeweis für Dritte.
- SQLite-Gate: P0a blockiert nur, wenn die tatsächlich geladene SQLite-Version nicht mindestens 3.51.3 ist ODER die Library nicht in einem als WAL-reset-fix-korrigiert dokumentierten Zweig (3.44.6+, 3.50.7+) liegt. Versionsnummer allein ist kein Nachweis für Herkunft oder Sicherheit.
- FFmpeg/FFprobe müssen mit `configuration:`-Zeile auswertbar sein. `--enable-nonfree` blockiert, `--enable-gpl` erfordert separate Lizenzentscheidung (wird als Review-Status geführt, nicht automatisch freigegeben).
- Lizenzinventar (Python + npm-Lock) ist ausschließlich Beobachtung; Status bleibt `unreviewed`, Freigabe bleibt menschlich.
- Ausgaben (JSON-Reports, Logs) gehen ausschließlich in neue Zielordner; bereits existierende Ziele werden nicht überschrieben.

## Noch offen (nicht P0a)

- Electron Minimalfenster, RPC-Handshake, Medienhandler mit Range (P0b/P0c).
- Lockfile-/Hash-Pins für Python/Node/FFmpeg/Electron. P0a erzeugt den Kandidaten in `.local/tools.json`; die Übernahme in `.locks/` erfolgt erst nach menschlicher Prüfung.
