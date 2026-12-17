# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions** (gemessene Module).
- Aktuell: **121 Node-Tests, 121 bestanden, Exit 0**; **+28 Node-Tests** gegenüber Baseline. Neu: Bridge-/Library-/Preload-/Main-Index-Tests und Branch-Edge-Tests für `range`, `import_windows`, `keymap`, `request_ast`, `player`, `media_adapter`.
- Gemessene Produktmodule: **alle 100 % Lines**. Branch 100 %: `import_windows`, `keymap`, `player`, `range`, `request_ast`, `preload`; `media_adapter` 98,04 %; `bridge` 83,01 %; `rpc_client` 88,59 %; `media_registry` 79,45 %; `main/index` 68,61 %.
- Gesamt inkl. Test-Fixture: 99,23 % Lines, **87,53 % Branches**, 94,23 % Functions. **Weiter ungemessen:** Renderer und Scripts.
- Offen: Branch-Vollständigkeit `main/index`/`bridge`/`media_registry`/`rpc_client`, Funktionslücken `main`/`media_registry`/`rpc_client`, Renderer-Coverage, E2E-/Flow-Matrix.
- Kein Node-Testfehler; **kein neuer Produktdefekt**. Entfernt: redundante Player-Checks und der unerreichbare `put`-Guard in `request_ast`.
