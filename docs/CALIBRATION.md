# Kalibrierung, Benchmark und Abnahme der Automatik (P10)

Dieses Dokument beschreibt den reproduzierbaren **Engineering-Benchmark**, den
Kalibrierungshelfer und die Evidenzstruktur, die für eine spätere G2-Abnahme
(echte Hörqualität) benötigt wird. Es enthält **keine** Freigabe, kein Zertifikat
und keine Aussage über wahrgenommene Hörqualität.

## 1. Grundsätze

- Kein tatsächlicher Foley-Korpus in diesem Repository. Alle mitgelieferten
  Signale sind **synthetische Fixtures**. Sie prüfen Mathematik, Regressionen und
  Performance – nicht die wahrgenommene Qualität.
- `technical_validated` (strukturelle Engine-/DSP-Tests) und `auto_qualified`
  (echte semantische/Hörqualität im definierten Profil-/Quelltyp) sind strikt
  getrennt. Der Benchmark liefert nur technische Evidenz.
- Ein technisch valider Clip ist **kein** garantierter Ziel-Sound.
- Zertifikate werden hier **nicht** ausgestellt (`export_authorized=false`).
  Der Produkt-Export-Guard bleibt zuständig.
- Anforderungsquelle: §13 und §33 des Master-Implementierungskonzepts V2.8.

## 2. Reproduzierbarer Benchmark

### Aufruf

```powershell
# PowerShell (liest repo/.local/tools.json für den Python-Pfad)
powershell -NoProfile -ExecutionPolicy Bypass -File engine/scripts/benchmark.ps1
# optional abweichender Ausgabepfad
powershell -NoProfile -ExecutionPolicy Bypass -File engine/scripts/benchmark.ps1 -Out .local/benchmark.json

# oder direkt
cd engine
python scripts/benchmark.py --out ../.local/benchmark.json
```

### Was gemessen wird

- Tatsächliche Produktbibliothek `foley_engine.lib` (Segmentierung, DSP:
  `segment.analyze`, `dsp.resample`, `dsp.quantize`).
- Fälle (deterministisch aus fester Seed):
  - `transient_bg_general`, `transient_bg_impulse`, `transient_bg_event` –
    musikalische Transienten (harmonische Hüllkurve, mehrere Schläge) über
    weichem Rauschteppich, Stereo;
  - `silhouette_texture` – stationäres, spektral schmales Rauschen (Texturprofil);
  - `dense_repeats` – dicht aufeinanderfolgende Transienten.
- Je Fall: Laufzeit (p50/p95 über wiederholte Aufrufe), Signal-SHA-256 über
  deterministische PCM-Bytes, Eventzahlen, 1:1-Matching-Detail (Zielidentität,
  Frame-Toleranzen), DSP-Prüfungen (`resample_length_ok`, `quantize_ok`),
  gefundene `review_codes`.
- Matcher-Selbstprüfungen (positiv, falsches Ziel, Toleranzüberschreitung,
  Max-Kardinalität 1:1, Wilson-Sanity).

### Inhalt von `.local/benchmark.json`

- `seed`, `repeat_count`, `sample_rate`, `versions` (Python/NumPy/SciPy,
  `segment_version`), `hardware` (System, Release, CPU, CPU-Anzahl), Startzeit,
  Gesamtläufe, maximale p95.
- pro Fall: `case`, `profile`, `signal_sha256`, `events`, `proposals`,
  `matching`, `timing`, `dsp`, `segment_flags`.
- `matcher_checks`.
- Kennzeichnung `kind=engineering_only`, `hearing_claim=false`,
  `auto_release=false`, `export_authorized=false`.

### Grenzen

- Feste Signal-Länge/Wiederholungszahl – kurze Tests, keine Lastkalibrierung.
- Segmentierung ist `segment_v1` (Review-only). Viele Events werden wegen
  `REFERENCE_UNCALIBRATED`/`ATTACK_TAIL_RISK`/`BOUNDARY_UNCERTAIN` markiert.
- Keine Aussage über Abdeckung realer Quellen, Nachhall, Überlappung, Störsounds.

## 3. Kalibrierungshelfer (Matching/Politik)

`foley_engine.lib.benchmark_calibration` stellt deterministische Numerik bereit:

- `match_events(events, candidates, rate, start_tol_ms, end_tol_ms)` –
  Maximum-Cardinality-1:1-Matching, nur gleiche Zielidentität und beide vorab
  definierte Grenztoleranzen; rationale Frame-Toleranzgleichheit (keine
  Float-Rundung); stabile Reihenfolge; bis 128 Events/Kandidaten.
- `evaluate_match(...)` – Rohmetriken (`matched`, `coverage_bp`,
  `meets_min_coverage`, `detected`, `annotated`), `export_authorized=False`.
- `cluster_summary(...)` / `wilson_lower(k, n, z=1.6448536)` – konservative
  Cluster-Zählung (Erfolg nur, wenn alle Auto-Kandidaten eines Clusters
  akzeptabel sind; kein Auto ⇒ kein Erfolg; N=0 ⇒ kein Erfolg) und
  einseitige 95-%-Wilson-Untergrenze (`51/52` dient als Grenztest, `100/100`
  ergibt ca. 0,966–0,974 je nach Rundung).

Dieser Helfer ist **keine** Zertifikatskomponente; er speichert nichts,
signiert nichts und bestätigt keine menschliche Identität.

## 4. Realer Korpus und G2 – erforderliches Layout

Für eine echte Freigabe (`auto_qualified`) wird ein gelabelter, repräsentativer
Korpus mit folgenden Eigenschaften benötigt. Diese Dateien sind **nicht** im
Repository enthalten und müssen vom Nutzer geliefert werden.

### Quellen und Metadaten (`plan`)

- Jede physische Quell-SHA-256 darf nur einmal im Korpus vorkommen.
- Quelle: `id`, `sha256`, `series`, `family`, `cluster`, `split`
  (`tune` oder `holdout`), `rate`, `frames`, `events`.
- Korrelation: gleiche SHA, Serie, Familie oder Cluster bleiben in **einem**
  Cluster und **einem** Split. Unbekannte Korrelation nicht als unabhängig
  erfinden.
- Event-Annotation: `id`, `start`/`end` (native Frames), `target`
  (Zielidentität), `acceptable` (menschlich). Unsicherheiten dokumentieren.
- Einfache, nahe, überlappte Varianten, Nachhall, Störsounds, mehrere Schläge,
  Stereo, Texturen müssen repräsentativ abgedeckt sein.
- Generierungsserien und alle Varianten eines Videos im selben Split.

### Eingefrorene Vorschrift (vor Prediction/Labels)

- `scope`: `profile_hash`, `engine_hash`, `qc_hash`, `format_hash`,
  `policy_hash`, `model_hash`, `source_scope_hash`.
- `min_coverage_bp` (Startziel ≥ 7000 bp = 70 %), `start_tolerance_ms`,
  `end_tolerance_ms` je Profil.
- `corpus_kind`: `real` (nicht `synthetic`).
- `reviewer` (Identität einer echten menschlichen Prüfung).

Korpus, Annotation, Split, Scope, Coverage-Minimum und Toleranzen werden **vor**
Predictions/Labels eingefroren und gehasht. Kein Testen vieler Parameter auf
demselben Holdout mit selektiver Berichterstattung; nach Änderungen ein neuer
unabhängiger Holdout.

### Labels (`prediction_hash`, `reviewer`, `sources`)

- Pro Holdout-Quelle alle Kandidaten; je Kandidat `id`, `revision_id`,
  `artifact_sha`, `verdict` (`acceptable|unacceptable|uncertain`), `reason`.
- Stale Labels (abweichende Revision/Artefakt-SHA) blockieren.
- Fehlende oder inkonsistente Labels blockieren; alle Holdout-Quellen inkl.
  Null-/Fehlerfällen und alle Kandidaten mit echten Hörurteilen müssen erfasst
  sein.

### Betriebsstichprobe

- Stichprobe je Scope/Format/Policy-Epoch: alle Auto-Kandidaten, deterministische
  Quellenauswahl (5 %, mindestens 5 oder alle verfügbaren), alle Varianten der
  gewählten Quellen.
- Keine Neuauslosung nach negativem Urteil. Status atomar speichern.
- `sampling_mode=off|advisory|required`; Default nach G2 `advisory`, davor
  Review-first.

### Gate-Regeln (Referenz)

- Beobachtete Akzeptanz ≥ 98 % der Cluster **und** einseitige 95-%-Wilson-
  Untergrenze ≥ 95 %; `z = 1.6448536`.
- Coverage ≥ vorab deklariertes Minimum; kein Prozent-Runden vor Vergleich.
- Kein Cluster ohne Auto-Kandidat als Erfolg; Coverage 0 für solche Cluster.
- `N=0` ⇒ `fail`/`no evidence`; synthetische Labels zählen nicht.
- Ein Algorithmus, der gar nichts automatisch freigibt, besteht G2 nicht.
- Kritischer Fehlfreigabefund (falscher Sound, abgeschnittener Hauptattack,
  massiver Fremdton) sperrt Zertifikat sofort; weitere Auto-Kandidaten auf
  Review; bereits exportierte Ausgaben zur Prüfung melden, nie löschen.
- Kleinere Fehler ⇒ Review + Driftanalyse; erneute Freigabe nur nach neuem
  unabhängigem Test.

## 5. Status

- Technische Evidenz: über den Benchmark reproduzierbar.
- Semantische/Hörqualität: **offen** (T19/T72/T106). Ohne echte repräsentative
  Medien bleibt P10b blockiert.
- Der manuelle Review-Core bleibt unabhängig von der Kalibrierung nutzbar.
