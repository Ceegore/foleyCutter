# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions** (gemessene Module).
- Aktuell: **129 Node-Tests, 129 bestanden, Exit 0**; **+36 Node-Tests** gegenüber Baseline. Neu: bridge-/library-/preload-/main-index-tests, branch-edge-tests, Media-Registry-Tests und **RPC-Client-Mock-Child-Tests** (Stream-/Envelope-/Timeout-/Reconnect-/Shutdown-Pfade).
- Gemessene Produktmodule: **alle 100 % Lines**. Branch/Funktionen 100 %: `import_windows`, `keymap`, `media_adapter`, `player`, `range`, `request_ast`, `rpc_client`, Preload; `media_registry` 89,29 % Branches; `bridge` 83,01 %; `main/index` 68,61 %.
- Gesamt inkl. Test-Fixture: 99,23 % Lines, **89,80 % Branches**, 96,63 % Functions. **Weiter ungemessen:** Renderer und Scripts.
- Offen: Branch-/Funktionslücken `media_registry`/`bridge`/`main/index`; Renderer-Coverage, E2E-/Flow-Matrix.
- Kein Node-Testfehler; **kein neuer Produktdefekt**.
