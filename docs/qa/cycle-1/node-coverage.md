# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions** (gemessene Module); `main/index.mjs` und `preload/index.cjs` waren nicht importiert.
- Aktuell: **115 Node-Tests, 115 bestanden, Exit 0**; **+22 Node-Tests** gegenüber Baseline. Neu: Bridge-/Library-/Preload-Tests sowie **Main-Index-Start, Protokoll-/IPC-/Fensterhandler und Fehlerimporte** (`mock.module`, Flag `--experimental-test-module-mocks`).
- Gemessene Produktmodule: **alle 100 % Lines**. `main/index.mjs` 100 % Lines, 86,36 % Functions, 68,61 % Branches; `bridge.mjs` 100 % Lines/Functions, 83,01 % Branches; `preload/index.cjs` 100 % Lines/Branches/Functions.
- Gesamt inkl. Test-Fixture: 99,23 % Lines, 84,84 % Branches, 94,23 % Functions. **Weiter ungemessen:** Renderer und Scripts.
- Offen: Branch-Vollständigkeit, Funktionslücken `main`/`media_registry`/`rpc_client`, Renderer-Coverage, E2E-/Flow-Matrix.
- Kein Node-Testfehler; **kein neuer Produktdefekt**.
