# Gezielte Coverage `render_recipe.py` / `render_media.py` (Cycle 1, 17.12.2026)

- Neue Datei `engine/tests/test_render_lib_edges.py` mit **6 Tests**.
- Abgedeckt: Recipe-Validierung (Keys/Enums/Gain/Loop/Crossover/Nonfinite/Seam), Apply-Fehler (Rate/Track-Limit/Loop-Short/Safe-Region), Quiet-/Channel-Cancel-Review, Parent-/Basename-/Encoded-/Materialize-/Verify-Fehler.
- Ergebnis im Gesamtlauf full-4: `lib/render_recipe.py` **106/106 Statements, 56/56 Branches**, `lib/render_media.py` **100/100 Statements, 36/36 Branches** (jeweils 100 %), 0 Exklusionen.
- Kein neuer Produktdefekt.