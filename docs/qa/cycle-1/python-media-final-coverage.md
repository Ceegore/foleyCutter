# Coverage `lib/media.py` — 100 % (Cycle 1, 17.12.2026)

- Neue Dateien `engine/tests/test_media_edges.py` (**4 Tests**) und `test_media_final.py` (**2 Tests**), zusammen **6 Tests**.
- Stand full-28: `lib/media.py` **301/301 Statements, 128/128 Branches = 100 %**, 0 Exklusionen; Funktionen 100 %.
- Abgedeckt: Tool-/Probe-/Source-/PCM-/Basename-/Version-/Stream-Validatoren, Decode-Frühprüfungen, FFmpeg-Prozessfehler und Decode-Sidecar-/Frame-Prüfungen.
- Entfernt: redundante `stderr is not None`-Bedingung im FFmpeg-Prozessabschluss (durch Assert abgesichert).
- Kein neuer Produktdefekt.