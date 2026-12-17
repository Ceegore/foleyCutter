# Node-Coverage-Zwischenstand (Cycle 1, 17.12.2026)

- Baseline: 93 Node-Tests, **97,32 % Lines / 77,15 % Branches / 93,10 % Functions**.
- Aktuell: **138 Node-Tests, 138 bestanden, Exit 0**; **+45 Node-Tests** gegenüber Baseline. Neu u. a.: Bridge-Params-/Compiled-/Close-Gating, Malformed-HandleMedia, MEDIA-BUSY, Path-/EnsureRegistry-Fehler, Reparse-Dialoge.
- Gemessene Produktmodule: **alle 100 % Lines**. Branch/Funktionen 100 %: `import_windows`, `keymap`, `media_adapter`, `media_registry`, `player`, `range`, `request_ast`, `rpc_client`, Preload; `bridge` 89,02 % Branches (100 % Functions); `main/index` 68,61 % Branches / 86,36 % Functions.
- Gesamt inkl. Test-Fixture: 99,23 % Lines, **92,52 % Branches**, 96,62 % Functions. **Weiter ungemessen:** Renderer und Scripts.
- Offen: Branch-/Funktionslücken `bridge`/`main/index` und eine `media_registry`-Funktion; Renderer-Coverage, E2E-/Flow-Matrix.
- Kein Node-Testfehler; **kein neuer Produktdefekt**. Entfernt: toter Plattform-Separator-Zweig, toter ZIP-`..`-Check, Non-String-Fallback in `isAudioArtifactPath`.
