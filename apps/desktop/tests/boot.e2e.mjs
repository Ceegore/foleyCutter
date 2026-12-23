// Boot-/Provider-Fehlerpfade: eigener Lauf, weil ein Seitenreload die
// JSCoverage des vorherigen Laufs ersetzt. Pro Szenario wird eine eigene
// Coverage-Datei geschrieben; die QA-Pipeline merged sie mit dem Hauptlauf.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdirSync, writeFileSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '..', '..', '..');

test('boot: Boot- und Provider-Fehlerpfade mit eigener JSCoverage', {timeout: 600000}, async () => {
  const stamp = new Date().toISOString().replaceAll(':','-').replaceAll('.','-');
  const runRoot = join(REPO, '.local', `boot-${stamp}-${randomUUID().slice(0,8)}`);
  const logs = join(runRoot, 'logs');
  mkdirSync(logs, {recursive: true});
  const electronExe = resolve(REPO, 'node_modules', 'electron', 'dist', 'electron.exe');
  const {_electron: electron} = await import('playwright-core');
  const env = {...process.env, FOLEY_E2E: '1', FOLEY_E2E_NO_TELEMETRY: '1', FOLEY_LANG: 'de'};
  delete env.ELECTRON_RUN_AS_NODE;
  let app;
  const scenarios = [
    {
      name: 'boot-hello-error',
      fault: {method: 'hello', kind: 'error', code: 'E2E_BOOT_HELLO_FAIL', persistent: true},
      expected: 'Der Controller antwortet nicht: E2E_BOOT_HELLO_FAIL',
    },
    {
      name: 'boot-hello-incompatible',
      fault: {method: 'hello', kind: 'response', value: {protocol_version: 2}, persistent: true},
      expected: 'Der Controller meldet ein inkompatibles Protokoll.',
    },
    {
      name: 'provider-hello-error',
      fault: {method: 'hello', kind: 'error', code: 'E2E_PROVIDER_HELLO_FAIL'},
      expected: 'E2E_PROVIDER_HELLO_FAIL',
    },
    {
      name: 'provider-hello-incompatible',
      fault: {method: 'hello', kind: 'response', value: {protocol_version: 2}},
      expected: 'Unbekannte Protokollversion',
    },
  ];
  const results = [];
  try {
    app = await electron.launch({
      executablePath: electronExe,
      cwd: REPO,
      args: ['.', `--user-data-dir=${join(runRoot, 'userdata')}`, '--disable-gpu'],
      env,
      timeout: 60000,
    });
    // Das Fenster erscheint erst nach dem "hello" der Engine (bis zu drei Minuten).
    const page = await app.firstWindow({timeout: 240000});
    const pageErrors = [];
    page.on('pageerror', (e) => pageErrors.push(String(e?.message || e)));

    await app.evaluate(({ipcMain}) => {
      const channel = 'studio:call';
      const handlers = ipcMain._invokeHandlers;
      const original = handlers && typeof handlers.get === 'function' ? handlers.get(channel) : null;
      if (typeof original !== 'function') throw new Error('Originaler IPC-Handler fehlt');
      globalThis.__bootIpcFault = null;
      ipcMain.removeHandler(channel);
      ipcMain.handle(channel, async (event, payload) => {
        const method = payload && typeof payload.method === 'string' ? payload.method : '';
        const fault = globalThis.__bootIpcFault;
        if (fault && fault.method === method) {
          if (!fault.persistent) globalThis.__bootIpcFault = null;
          if (fault.kind === 'error') return {ok: false, code: fault.code || 'E2E_FAULT'};
          if (fault.kind === 'response') return {ok: true, value: fault.value};
        }
        return original(event, payload);
      });
    });
    const setFault = (fault) => app.evaluate((_electron, next) => {
      globalThis.__bootIpcFault = next;
    }, fault);
    const clearFault = () => app.evaluate(() => { globalThis.__bootIpcFault = null; });

    // Warm-up: der erste Reload nach der Wrapper-Installation kann noch
    // In-Flight-Aufrufe der Startseite abbrechen. Erst danach ist der
    // Renderer stabil auf der Splash-Seite.
    await page.locator('.splash').waitFor({state: 'visible', timeout: 15000});
    await page.reload({waitUntil: 'domcontentloaded'});
    await page.locator('.splash').waitFor({state: 'visible', timeout: 15000});
    await page.waitForTimeout(300);

    for (const scenario of scenarios) {
      await setFault(scenario.fault);
      await page.coverage.startJSCoverage({resetOnNavigation: false, reportAnonymousScripts: false});
      await page.reload({waitUntil: 'domcontentloaded'});
      const bootError = page.locator('.boot-error');
      await bootError.waitFor({state: 'visible', timeout: 15000});
      await page.locator('.boot-error').filter({hasText: scenario.expected}).waitFor({
        state: 'visible', timeout: 15000,
      });
      const body = (await page.locator('body').innerText()).replace(/\s+/g, ' ').trim();
      const istanbul = await page.evaluate(() => globalThis.__coverage__ || null).catch(() => null);
      if (istanbul) {
        writeFileSync(join(logs, `boot-${scenario.name}-istanbul.json`), JSON.stringify(istanbul), 'utf8');
      }
      const entries = await page.coverage.stopJSCoverage();
      const rawPath = join(logs, `boot-${scenario.name}.json`);
      writeFileSync(rawPath, JSON.stringify(entries), 'utf8');
      await clearFault();
      results.push({name: scenario.name, rawPath, body: body.slice(0, 300), entries: entries.length});
      await page.waitForTimeout(150);
    }

    const manifestPath = join(logs, 'boot-manifest.json');
    writeFileSync(manifestPath, JSON.stringify({runRoot, pageErrors, results}, null, 2), 'utf8');
    console.log(JSON.stringify({runRoot, pageErrors, results}, null, 2));
    assert.deepEqual(pageErrors, []);
    assert.equal(results.length, scenarios.length);
  } finally {
    if (app) await app.close();
  }
});
