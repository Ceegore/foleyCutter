# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions**.
- Aktuell: **152 Node-Tests, 152 bestanden, Exit 0**; **+59 Node-Tests** gegenüber Baseline.
- Gemessene Produktmodule: **alle 100 % Lines und 100 % Functions**. Branch 100 % in allen Libs/Preload; `bridge` 94,36 %; `main/index` 90,53 %.
- Gesamt inkl. Test-Fixture: 99,22 % Lines, **96,55 % Branches**, **100 % Functions**. **Weiter ungemessen:** Scripts; Renderer-Baseline 58,62/56,20/32,98 mit Audio-Umgebungsblocker.
- Offen: Branch-Lücken `bridge`/`main/index`; Renderer-Deckung; E2E-Audio-Umgebung; Scripts; Plan 2.
- Kein Node-Testfehler; **kein neuer Produktdefekt**. Entfernt: doppelte Closed-/URL-/Schema-/Token-Checks und `nextRoot`-Fallback in der Bridge.
