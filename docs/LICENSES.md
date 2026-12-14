# Lizenzen und Artefaktinventar (P0b/P11a – Kandidat, nicht freigegeben)

Diese Datei beschreibt den Umgang mit Lizenzen, Laufzeiten und nativen
Artefakten. Sie enthält **keine Freigabe** und keine rechtliche Bewertung.
Jedes generierte Artefakt trägt `review_status = "unreviewed"` und das
Dokument ist als Kandidat im Sinne von §2 und §34 zu lesen.

## Erzeugung (lokal, offline)

```powershell
.venv/Scripts/python scripts/inventory.py
```

Liest ausschließlich lokale Quellen:

- `package.json`, `package-lock.json` (Lockfile v2/v3) und installierte
  `node_modules`.
- `.venv`-Distributionen über `importlib.metadata` (inkl. `license_files`).
- `.local/tools.json` (absolute Toolpfade, SHA-256).
- Tatsächliche `-version`, `-buildconf`, `-L`-Ausgaben von `ffmpeg.exe`
  und `ffprobe.exe`, `--version`/`-e` von `node.exe` und `electron.exe`.

Kein Netzwerkzugriff, kein Download, kein Install. Speichergrenzen:
Lockfile ≤ 32 MiB, Tool-Log ≤ 1 MiB, Notiz-Snippets ≤ 24 KiB, Binärdatei-Hashes
≤ 512 MiB. Benutzerpfade erscheinen in versionierten Artefakten nur als
`<HOME>` oder `<external>/<dateiname>`.

Erzeugte Dateien (versioniert):

| Datei | Zweck |
|---|---|
| `third_party/inventory.json` | Vollständiger Kandidatenbericht, Plattform, Tools (inkl. Hashes), Python-Pakete, npm-Pakete, FFmpeg-Build-Screen, `approved: false` |
| `third_party/sbom.cdx.json` | CycloneDX 1.5 SBOM, nur tatsächlich beobachtete Komponenten, alle `unreviewed` |
| `third_party/NOTICES.txt` | Lesbare Sammel-Notices inkl. FFmpeg-Buildflags und `-L`-Kopf |
| `third_party/NOTICES_LICENSE_INDEX.json` | Index der gefundenen Lizenz-/Notice-Dateien mit Pfad, SHA-256 und gekapptem Textausschnitt |

Nicht-Befehls-Zusammenfassung (stdout): `--stdout-only` (schreibt keine Dateien).

## Was **nicht** im Inventar vollständig ist

- **Chromium / Node / V8** in Electron: eingebettete Notices sind nicht
  extrahiert; sie müssen vor jeder Distribution aus einem passenden
  Electron-Release zusammengestellt und reviewed werden.
- **Python-Runtime** (`python.exe`), `sqlite3`, `zipfile`, `zlib` und
  Stdlib-Notices sind nur mit PSF-Upstream-Hinweis erfasst, nicht als
  konkrete Binär-Notices.
- **Wheel-eigene native Bibliotheken** (z. B. OpenBLAS / LAPACK aus
  NumPy/SciPy, soxr, SoundFile-Bundles) sind nicht einzeln inventarisiert.
- **Transitive Abhängigkeiten** aus Lockfiles: Struktur wird erfasst, aber
  Lizenzbehauptungen sind Upstream-Angaben, keine geprüften SPDX-Ausdrücke.
- **Modelle / ML-Runtime**: in P0 nicht freigegeben, Registry-Status
  `not_released`.
- **FFmpeg-Lizenz**: Build-Screen (`nonfree_blocked`, `gpl_review_required`,
  `lgpl_candidate_review_required`, `unknown`) ist ein Kandidat.
  `--enable-nonfree` ist strikt blockiert. Codec-Patentfragen (z. B. H.264,
  HEVC) sind **nicht** mit Open-Source-Freiheit identisch und erfordern
  eine separate rechtliche Prüfung.

## Packaging-Intent und Weitergabe

- Aktueller Intent: **private_dev_only**. Das bedeutet: Packaging ist
  ausschließlich für lokale Entwicklung/Prüfung deklariert. Eine
  Weitergabe an Dritte (auch intern in einem Unternehmen) ist **nicht**
  bewertet.
- Interne kommerzielle Nutzung und externe Distribution werden getrennt
  bewertet (§2). Beide sind derzeit offen.
- `approved` bleibt in allen Artefakten `false`. Es gibt keinen Weg,
  diesen Status über `scripts/inventory.py` zu setzen.

## Prüfschritte vor einer Distribution (nicht Teil von P0b)

1. `third_party/NOTICES.txt` gegen die tatsächlich gepackten Artefakte
   abgleichen (Electron, Node, Python, FFmpeg, Wheels).
2. Electron-Chromium/Node-Notices aus dem Release-Bundle übernehmen und
   dem SBOM zuordnen.
3. FFmpeg-Buildflags und `-L` gegen die Distributions-Policy prüfen
   (`--enable-gpl`, `--enable-version3`, `--enable-nonfree`).
4. Wheel-eigene Binaries (OpenBLAS etc.) separat inventarisieren und
   Lizenztexte in `NOTICES.txt` aufnehmen.
5. Juristische Prüfung von Codec-Patenten, Marken und
   Weitergabepflichten; danach `review_status` durch ein
   Freigabedokument ersetzen (nicht durch dieses Skript).

## Bezug

- §2 und §34 (V2.9): Dependency- und Lizenzstrategie, `agent/doctor.py`,
  `agent/license_inventory.py` sowie `second_party/inventory.json`.
- `agent/RELEASE_WALKTHROUGH.md`: kopierfertige Befehle und Paketlayout.
- Vertragsgrenzen: keine Installation, keine automatische Freigabe, keine
  Annahme „fertig“ ohne Review.

Die Datei enthält absichtlich keine konkreten Patch-Versionen als bereits
getestet. Tatsächliche Versionen und Hashes ergeben sich ausschließlich aus
dem erzeugten `third_party/inventory.json` auf der jeweiligen Maschine.
