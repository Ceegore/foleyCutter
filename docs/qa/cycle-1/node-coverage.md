# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions** (gemessene Module).
- Aktuell: **124 Node-Tests, 124 bestanden, Exit 0**; **+31 Node-Tests** gegenüber Baseline. Neu: Bridge-/Library-/Preload-/Main-Index-Tests, Branch-Edge-Tests, Media-Registry-Config/Root/FLAC/Stream-Limit/Abort-Tests.
- Gemessene Produktmodule: **alle 100 % Lines**. Branch 100 %: `import_windows`, `keymap`, `player`, `range`, `request_ast`, Preload; `media_adapter` 98,15 %; `media_registry` 89,29 %; `rpc_client` 88,59 %; `bridge` 83,01 %; `main/index` 68,61 %.
- Gesamt inkl. Test-Fixture: 99,23 % Lines, **88,16 % Branches**, 94,23 % Functions. **Weiter ungemessen:** Renderer und Scripts.
- Offen: Branch-/Funktionslücken `media_adapter`/`media_registry`/`rpc_client`/`bridge`/`main/index`; Renderer-Coverage, E2E-/Flow-Matrix.
- Kein Node-Testfehler; **kein neuer Produktdefekt**.
