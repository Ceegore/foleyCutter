# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions**.
- Aktuell: **139 Node-Tests, 139 bestanden, Exit 0**; **+46 Node-Tests** gegenüber Baseline.
- Gemessene Produktmodule: **alle 100 % Lines und 100 % Functions**. Branch 100 %: `import_windows`, `keymap`, `media_adapter`, `media_registry`, `player`, `range`, `request_ast`, `rpc_client`, Preload; `bridge` 89,25 %; `main/index` 72,03 %.
- Gesamt inkl. Test-Fixture: 99,22 % Lines, **92,88 % Branches**, **100 % Functions**. **Weiter ungemessen:** Renderer (Baseline 58,62/56,20/32,98; Audio-Umgebungsblocker) und Scripts.
- Offen: Branch-Lücken `bridge`/`main/index`; Renderer-Deckung; E2E-Audio-Umgebung; Scripts; Plan 2.
- Kein Node-Testfehler; **kein neuer Produktdefekt**. Entfernt: tote Main-Dialog-Wrapper `save`/`message`, ungenutzte `date-time`-Formatregistrierung, `dialogs.save`-Pflicht in der Bridge. Neu: Main-Media-IPC bis `createRegistry`, Prozess-Crash-Handler und Media-Registry-Close-Catch.
