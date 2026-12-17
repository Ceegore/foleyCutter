# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions**.
- Aktuell: **134 Node-Tests, 134 bestanden, Exit 0**; **+41 Node-Tests** gegenüber Baseline.
- Gemessene Produktmodule: **alle 100 % Lines**. Branch/Funktionen 100 %: `import_windows`, `keymap`, `media_adapter`, `media_registry`, `player`, `range`, `request_ast`, `rpc_client`, Preload; `bridge` 83,01 % Branches; `main/index` 68,61 % Branches / 86,36 % Functions.
- Gesamt inkl. Test-Fixture: 99,23 % Lines, **90,53 % Branches**, 96,63 % Functions. **Weiter ungemessen:** Renderer und Scripts.
- Offen: Branch-/Funktionslücken `bridge`/`main/index` und eine `media_registry`-Funktion; Renderer-Coverage, E2E-/Flow-Matrix.
- Kein Node-Testfehler; **kein neuer Produktdefekt**. Entfernt: unerreichbarer Format-Mismatch-Check in `media_registry.handle` (Token-Format stammt ausschließlich aus dem geprüften Register-Pfad).
