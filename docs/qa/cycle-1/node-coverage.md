# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions** (gemessene Module); `main/index.mjs` und `preload/index.cjs` waren nicht importiert und damit ungemessen.
- Aktuell: **111 Node-Tests, 111 bestanden, Exit 0**; **+18 Node-Tests** gegenüber Baseline. Neu: Bridge-Validierung/Fehlerpfade, Player-Yield-/Loop-Stop, RPC-Shutdown-Timeout, Default-Audio-Factory, Media-Abort, **Preload-API-Tests** mit CJS-Loader-Mock.
- Gemessene Produktmodule: **alle 100 % Lines**. `bridge.mjs` 100 % Lines/Functions, 79,31 % Branches; **`preload/index.cjs` 100 % Lines/Branches/Functions**.
- Gesamt inkl. Test-Fixture: 99,03 % Lines, 85,38 % Branches, 96,34 % Functions. **Weiter ungemessen:** `main/index.mjs`, Renderer, Scripts.
- Offen: Branch-Vollständigkeit, Funktionslücken in `media_registry`/`rpc_client`, `main/index.mjs`, Renderer-Coverage, E2E-/Flow-Matrix.
- Kein Node-Testfehler; **kein neuer Produktdefekt**.
