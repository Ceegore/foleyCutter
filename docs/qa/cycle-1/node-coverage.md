# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions**.
- Aktuell: **163 Node-Tests, 163 bestanden, Exit 0**; **+70 Node-Tests** gegenüber Baseline.
- **Alle gemessenen Node-Produktmodule: 100 % Lines, 100 % Branches, 100 % Functions** (`bridge`, `main/index`, alle Libs, Preload).
- Gesamt inkl. Test-Fixture (`rpc_fixture.mjs` 80,33 % Lines / 71,43 % Branches): 99,22 % Lines, **99,69 % Branches**, **100 % Functions**; die Fixture ist kein Produktmodul.
- **Weiter ungemessen:** Scripts; Renderer-Baseline 58,62/56,20/32,98 mit Audio-Umgebungsblocker.
- Offen: Renderer-Deckung; E2E-Audio-Umgebung; Scripts; E2E-Flow-Matrix; Plan 2.
- Kein Node-Testfehler; **kein neuer Produktdefekt**. Entfernt: unerreichbare Defensiv-Catches/Fallbacks in `main/index`; neue Startup-Failure-/Alternativ-Shutdown-Tests.
