// Produkt-E2E: echter Renderer ueber gepinnte Electron-Instanz, echter Controller.
// Isolation: eindeutiges --user-data-dir unter .local/e2e-<unique>. Synthetische
// nicht-musikalische Noise-Foley-MKV via lokales gepinntes ffmpeg. Dialoge werden
// ausschliesslich im Testmain ersetzt; keine Produktmodifikation. Keine stillen Mocks.

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, resolve, dirname, basename} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '..', '..', '..');
// Optionaler Modus: Test gegen eine tatsaechlich installierte App (Payload-Root),
// z.B. FOLEY_E2E_INSTALLED=C:\...\FoleySoundStudio-Dev. Wenn gesetzt, wird die
// installierte Electron-Instanz, das installierte tools.json und der installierte
// Arbeitsordner verwendet; Testartefakte bleiben standardmaessig unter REPO/.local.
// FOLEY_E2E_RUN_BASE kann sie auf ein anderes Volume mit genuegend Platz legen
// (der Batch-Scheduler verlangt auf dem Projektvolume mindestens 2,5 GiB frei).
const INSTALLED_ROOT_ENV = process.env.FOLEY_E2E_INSTALLED;
const INSTALLED_ROOT = INSTALLED_ROOT_ENV ? resolve(INSTALLED_ROOT_ENV) : null;
function installedToolsJson() {
  const cfg = resolve(INSTALLED_ROOT, '.local', 'tools.json');
  return JSON.parse(readFileSync(cfg, 'utf8'));
}
function toolPath(name) {
  const base = INSTALLED_ROOT || REPO;
  const raw = JSON.parse(readFileSync(join(base, '.local', 'tools.json'), 'utf8'));
  const hit = raw[name] || (raw.tools && raw.tools[name]);
  const p = (hit && (hit.path || hit.exe)) || '';
  if (typeof p !== 'string' || !p) throw new Error(`tools.json: ${name}.path fehlt`);
  return INSTALLED_ROOT ? p : resolve(REPO, p);
}
function ffmpegFixture(ffmpeg, target) {
  // Geseedetes rosa Rauschen, transienter Hochpass, kein Musikmuster, kein Ton.
  const graph = '[1:a]highpass=f=250,volume=0.15[out]';
  const res = spawnSync(ffmpeg, ['-hide_banner',
    '-f','lavfi','-i','color=c=black:s=320x240:r=25:d=1',
    '-f','lavfi','-i','anoisesrc=color=pink:duration=1:sample_rate=48000:amplitude=0.15:seed=9',
    '-filter_complex', graph, '-map','0:v','-map','[out]',
    '-c:v','libx264','-preset','ultrafast','-tune','zerolatency','-pix_fmt','yuv420p',
    '-c:a','pcm_s16le','-ar','48000','-ac','2','-shortest', target,
  ], {cwd: REPO, encoding: 'utf8', shell: false, windowsHide: true});
  if (res.error) throw new Error(`ffmpeg spawn: ${res.error.code || res.error.message}`);
  if (res.status !== 0) throw new Error(`ffmpeg exit=${res.status} stderr=${(res.stderr || '').slice(-2000)}`);
  const st = statSync(target);
  if (!st.isFile() || st.size < 1024) throw new Error(`Fixture zu klein: ${st.size}`);
}

function log(step, extra) {
  let tail = '';
  try { tail = extra === undefined ? '' : ' ' + JSON.stringify(extra); } catch { tail = ''; }
  process.stderr.write(`[e2e ${new Date().toISOString()}] ${step}${tail}\n`);
}
function listFiles(dir) {
  const out = [];
  const walk = (d) => {
    for (const e of readdirSync(d, {withFileTypes: true})) {
      const p = join(d, e.name);
      if (e.isDirectory()) walk(p); else if (e.isFile()) out.push(p);
    }
  };
  walk(dir);
  return out;
}
function waitFor(fn, {timeoutMs = 10000, intervalMs = 100, label = 'wait'} = {}) {
  return new Promise((res, rej) => {
    const t0 = Date.now();
    let inFlight = false;
    const tick = () => {
      if (inFlight) {
        setTimeout(tick, intervalMs);
        return;
      }
      inFlight = true;
      Promise.resolve()
        .then(() => fn())
        .then((v) => {
          inFlight = false;
          if (v) { res(v); return; }
          if (Date.now() - t0 > timeoutMs) { rej(new Error(`${label} Zeitueberschreitung (${timeoutMs} ms)`)); return; }
          setTimeout(tick, intervalMs);
        })
        .catch((e) => {
          inFlight = false;
          rej(e);
        });
    };
    tick();
  });
}

const INTERACTION_MS = 15000;
const HEAVY_MS = 35000;
const IMPORT_MS = 60000;
const MULTI_FIXTURE_TOTAL = 17;

async function ipcFault(app, fault) {
  await app.evaluate((_electron, f) => {
    if (!globalThis.__e2eIpc) throw new Error('E2E-IPC-Wrapper fehlt');
    globalThis.__e2eIpc.faults.push(f);
  }, fault);
}

async function clearIpcFaults(app) {
  await app.evaluate(() => {
    if (globalThis.__e2eIpc) globalThis.__e2eIpc.faults = [];
  });
}

// Whitebox-Guard-Pruefung: ruft den React-onClick-Handler direkt auf, auch wenn
// das Control durch UI-Spiegelung disabled ist. Nur fuer die verteidigenden
// Guards, die ueber normale Bedienung nicht ausloesbar sind.
async function invokeReactOnClick(locator, label = 'React-onClick') {
  const handle = await locator.elementHandle();
  if (!handle) throw new Error(`Kein Element fuer ${label}`);
  try {
    await handle.evaluate((el) => {
      const key = Object.keys(el).find((k) => k.startsWith('__reactProps$'));
      const props = key ? el[key] : null;
      if (!props || typeof props.onClick !== 'function') {
        throw new Error(`Kein React-onClick an ${el.tagName}`);
      }
      props.onClick({
        stopPropagation() {},
        preventDefault() {},
        target: el,
        currentTarget: el,
        nativeEvent: {},
        type: 'click',
        button: 0,
        isTrusted: false,
      });
    });
  } finally {
    await handle.dispose();
  }
}

// Testharness: gezielte Nicht-Error-Plattformfehler (z. B. crypto/Date/AbortController)
// zur Pruefung der defensiven Fehler-Mapping-Zweige. Wird immer sofort restauriert.
async function patchPlatformThrow(page, target, mode) {
  await page.evaluate(({target, mode}) => {
    const orig = window.__e2ePlatformOrig = window.__e2ePlatformOrig || {};
    const makeThrow = () => {
      if (mode === 'string') return 'E2E_NON_ERROR_STRING';
      if (mode === 'code') return {code: 'E2E_NON_ERROR_CODE', message: 'E2E_NON_ERROR_CODE_MSG'};
      return {unexpected: true};
    };
    const patch = (obj, name) => {
      const key = `${target}:${name}`;
      if (!orig[key]) orig[key] = Object.getOwnPropertyDescriptor(obj, name);
      Object.defineProperty(obj, name, {
        configurable: true, writable: true,
        value: function e2ePlatformThrow() { throw makeThrow(); },
      });
    };
    if (target === 'crypto') patch(Crypto.prototype, 'getRandomValues');
    else if (target === 'date-now') patch(Date, 'now');
    else if (target === 'abort-controller') patch(window, 'AbortController');
  }, {target, mode});
}
async function restorePlatform(page, target) {
  await page.evaluate((target) => {
    const orig = window.__e2ePlatformOrig || {};
    const restore = (obj, name) => {
      const key = `${target}:${name}`;
      if (orig[key]) {
        Object.defineProperty(obj, name, orig[key]);
        delete orig[key];
      }
    };
    if (target === 'crypto') restore(Crypto.prototype, 'getRandomValues');
    else if (target === 'date-now') restore(Date, 'now');
    else if (target === 'abort-controller') restore(window, 'AbortController');
  }, target);
}

// Whitebox fuer onChange-Handler (z. B. Checkboxen), die ueber die UI wegen
// disabled nicht ausloesbar sind.
async function invokeReactOnChange(locator, checked, label = 'React-onChange') {
  const handle = await locator.elementHandle();
  if (!handle) throw new Error(`Kein Element fuer ${label}`);
  try {
    await handle.evaluate((el, nextChecked) => {
      const key = Object.keys(el).find((k) => k.startsWith('__reactProps$'));
      const props = key ? el[key] : null;
      if (!props || typeof props.onChange !== 'function') {
        throw new Error(`Kein React-onChange an ${el.tagName}`);
      }
      props.onChange({
        target: {checked: nextChecked},
        currentTarget: el,
        preventDefault() {},
        stopPropagation() {},
        nativeEvent: {},
        type: 'change',
      });
    }, checked);
  } finally {
    await handle.dispose();
  }
}

async function setNativeInputValue(locator, value) {
  await locator.evaluate((el, next) => {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(el, next);
    el.dispatchEvent(new Event('input', {bubbles: true}));
  }, value);
}

async function waitOrError(page, locator, {timeoutMs = INTERACTION_MS, label = 'Selektor'} = {}) {
  const errorLoc = page.locator('.inline-error[role="alert"]');
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  let settle = () => {};
  const outcome = new Promise((resolveOutcome) => {
    settle = resolveOutcome;
  });
  let done = false;
  const finish = (v) => {
    if (done) return;
    done = true;
    settle(v);
  };
  const timer = setTimeout(() => finish({kind: 'timeout'}), timeoutMs);
  const pollInterval = setInterval(async () => {
    if (done) return;
    try {
      const n = await errorLoc.count();
      if (n === 0) return;
      const txt = await errorLoc.first().innerText();
      if (txt) finish({kind: 'error', txt});
    } catch {
      /* keep polling until timeout */
    }
  }, 150);
  locator.waitFor({state: 'visible', timeout: timeoutMs}).then(() => finish({kind: 'ok'})).catch((e) => {
    lastError = e;
    finish({kind: 'timeout'});
  });
  const result = await outcome;
  clearTimeout(timer);
  clearInterval(pollInterval);
  if (result.kind === 'error') {
    throw new Error(`${label}: Renderer meldet Inline-Fehler: ${result.txt.trim().slice(0, 300)}`);
  }
  if (result.kind === 'timeout') {
    throw new Error(`${label}: Selektor nicht sichtbar innerhalb ${timeoutMs} ms${lastError ? ` (${String(lastError.message || lastError).slice(0, 200)})` : ''} (nach ${Math.max(0, deadline - Date.now())} ms Restzeit)`);
  }
}

test('produkt: UI-Kernpfad mit echter Wiedergabe und Export', {timeout: 900000}, async (t) => {
  const ffmpeg = toolPath('ffmpeg');
  const electronExe = INSTALLED_ROOT
    ? resolve(INSTALLED_ROOT, 'node_modules', 'electron', 'dist', 'electron.exe')
    : resolve(REPO, 'node_modules', 'electron', 'dist', 'electron.exe');
  const appCwd = INSTALLED_ROOT ? INSTALLED_ROOT : REPO;
  assert.equal(existsSync(electronExe), true, `Electron fehlt: ${electronExe}`);
  assert.equal(
    existsSync(INSTALLED_ROOT
      ? resolve(INSTALLED_ROOT, 'apps', 'desktop', 'main', 'index.mjs')
      : join(REPO, 'apps', 'desktop', 'main', 'index.mjs')),
    true,
    'Main fehlt',
  );

  const stamp = new Date().toISOString().replace(/[:.]/g, '-') + '-' + randomUUID().slice(0, 8);
  const RUN_BASE = process.env.FOLEY_E2E_RUN_BASE
  ? resolve(process.env.FOLEY_E2E_RUN_BASE)
  : join(REPO, '.local');
const runRoot = join(RUN_BASE, `e2e-${stamp}`);
  const dirs = {
    run: runRoot,
    userData: join(runRoot, 'userdata'),
    project: join(runRoot, 'project'),
    input: join(runRoot, 'input'),
    export: join(runRoot, 'export'),
    shots: join(runRoot, 'shots'),
    logs: join(runRoot, 'logs'),
  };
  // Start-Foley.cmd startet in beiden Faellen electron.exe . aus dem App-Root (cwd).
  const launchArgs = ['.', `--user-data-dir=${dirs.userData}`, '--disable-gpu'];
  for (const p of Object.values(dirs)) mkdirSync(p, {recursive: true});
  const multiMode = process.env.FOLEY_E2E_MULTI === '1';
  const folderMode = multiMode || process.env.FOLEY_E2E_FOLDER === '1';
  const fixtureDir = folderMode ? join(dirs.input, 'Geräusche', 'Unterordner') : dirs.input;
  mkdirSync(fixtureDir, {recursive: true});
  const fixture = join(fixtureDir, 'foley-noise.mkv');
  ffmpegFixture(ffmpeg, fixture);
  if (multiMode) {
    const bytes = readFileSync(fixture);
    for (let i = 1; i < MULTI_FIXTURE_TOTAL; i += 1) {
      const target = join(fixtureDir, `foley-noise-${String(i).padStart(2, '0')}.mkv`);
      writeFileSync(target, bytes);
    }
  }
  log('run', {root: runRoot, fixture, folderMode, multiMode});

  const pageErrors = [];
  const collectCoverage = process.env.FOLEY_E2E_COVERAGE === '1';
  const skipPlayback = process.env.FOLEY_E2E_SKIP_AUDIO === '1'
    || process.env.FOLEY_E2E_SKIP_INITIAL_PLAYBACK === '1';
  let coverageStarted = false;
  let app;
  let page;
  let failure = null;
  let failureShot = null;
  const stepOutcomes = [];
  const recordStep = (name, outcome) => {
    stepOutcomes.push({name, outcome, at: new Date().toISOString()});
  };
  const acceptActiveCandidate = async (label) => {
    const accept = page.getByTestId('accept');
    await accept.waitFor({state: 'visible', timeout: INTERACTION_MS});
    for (let attempt = 0; attempt < 8; attempt += 1) {
      const boxes = await page.locator('input[data-testid^="ack-"]').all();
      for (const box of boxes) if (!(await box.isChecked())) await box.check();
      if (await accept.isEnabled()) break;
      await page.waitForTimeout(200);
    }
    await waitFor(async () => await accept.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: label || 'Aktive Variante akzeptierbar',
    });
    await accept.click();
  };
  try {
    const {_electron: electron} = await import('playwright-core');
    const launchEnv = {...process.env, FOLEY_E2E: '1', FOLEY_E2E_RUN_DIR: runRoot, FOLEY_E2E_NO_TELEMETRY: '1'};
    delete launchEnv.ELECTRON_RUN_AS_NODE;
    app = await electron.launch({
      executablePath: electronExe,
      cwd: appCwd,
      args: launchArgs,
      env: launchEnv,
      timeout: 60000,
    });
    await app.evaluate(({dialog}, payload) => {
      const queue = payload.queue;
      const original = dialog.showOpenDialog.bind(dialog);
      dialog.showOpenDialog = async (...args) => {
        const next = queue.shift();
        if (!next) return original(...args);
        if (next.throw) throw new Error(String(next.throw));
        return {canceled: !!next.canceled, filePaths: Array.isArray(next.paths) ? next.paths : []};
      };
      globalThis.__e2eQueue = queue;
    }, {queue: [{paths: [dirs.project]}, {paths: [folderMode ? dirs.input : fixture]}, {paths: [dirs.export]}]});

    page = await app.firstWindow({timeout: 60000});
    // Kontrollierte Fehler-/Dateninjektion am IPC-Rand (nur Testharness).
    await app.evaluate(({ipcMain}) => {
      const channel = 'studio:call';
      const handlers = ipcMain._invokeHandlers;
      const original = handlers && typeof handlers.get === 'function' ? handlers.get(channel) : null;
      if (typeof original !== 'function') throw new Error('Originaler IPC-Handler fehlt');
      globalThis.__e2eIpc = {original, faults: []};
      ipcMain.removeHandler(channel);
      ipcMain.handle(channel, async (event, payload) => {
        const holder = globalThis.__e2eIpc;
        const method = payload && typeof payload.method === 'string' ? payload.method : '';
        const index = holder.faults.findIndex((f) => f && f.method === method);
        if (index < 0) return holder.original(event, payload);
        const fault = holder.faults[index];
        if (!fault.persistent) holder.faults.splice(index, 1);
        if (Number(fault.delayMs) > 0) {
          await new Promise((resolve) => setTimeout(resolve, Number(fault.delayMs)));
        }
        if (fault.kind === 'error') return {ok: false, code: fault.code || 'E2E_FAULT'};
        if (fault.kind === 'response') return {ok: true, value: fault.value};
        if (fault.kind === 'transform') {
          const res = await holder.original(event, payload);
          if (!res || res.ok !== true || !res.value || typeof res.value !== 'object') return res;
          const value = structuredClone(res.value);
          if (typeof fault.total === 'number') value.total = fault.total;
          if (fault.patch && typeof fault.patch === 'object') Object.assign(value, fault.patch);
          if (fault.unlock && Array.isArray(value.items)) {
            value.items = value.items.map((item) => ({...item, locked: false}));
          }
          return {ok: true, value};
        }
        return holder.original(event, payload);
      });
    });
    page.on('pageerror', (e) => {
      pageErrors.push({kind: 'pageerror', message: String(e?.message || e)});
      log('pageerror', {message: String(e?.message || e)});
    });
    page.on('console', (m) => {
      if (m.type() === 'error') {
        pageErrors.push({kind: 'console', message: m.text()});
        log('console-error', {message: m.text()});
      }
    });

    if (collectCoverage) {
      await page.coverage.startJSCoverage({resetOnNavigation: false, reportAnonymousScripts: false});
      coverageStarted = true;
      log('coverage-started');
    }

    // Diagnose-Screenshots sind best-effort: Ein Playwright-Screenshot-Haenger
    // (z. B. Font-Wait unter Last) darf den Produkttest nicht fehlschlagen lassen.
    const shot = async (name) => {
      try {
        await page.screenshot({
          path: join(dirs.shots, name), fullPage: true, timeout: 8000, animations: 'disabled',
        });
      } catch (err) {
        log('screenshot-fehler', {name, message: String(err?.message || err)});
      }
    };

    // Beobachte HTMLMediaElement.play ohne Wiedergabe zu verfaelschen oder stummzuschalten.
    // new Audio() erzeugt ein nicht angehaengtes Element; daher Referenz merken.
    await page.evaluate(() => {
      const proto = HTMLMediaElement.prototype;
      const orig = proto.play;
      globalThis.__e2ePlayCalls = 0;
      globalThis.__e2eAudio = null;
      proto.play = function patched(...a) {
        globalThis.__e2ePlayCalls += 1;
        if (!globalThis.__e2eAudio) globalThis.__e2eAudio = this;
        return orig.apply(this, a);
      };
    });

    await shot('00-splash.png');
    recordStep('splash', 'ok');

    await waitOrError(page, page.getByTestId('project-create'), {timeoutMs: INTERACTION_MS, label: 'project-create'});
    await page.getByTestId('project-create').click();
    recordStep('project-create', 'ok');
    const importTrigger = folderMode ? page.getByTestId('import-folder') : page.getByTestId('import-files');
    await waitOrError(page, importTrigger, {timeoutMs: INTERACTION_MS, label: folderMode ? 'import-folder' : 'import-files'});
    await shot('01-start.png');
    recordStep('01-start', 'ok');
    await page.keyboard.press('x');
    recordStep('center-no-active-item-guard', 'ok');
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.keyboard.press(' ');
    recordStep('center-space-no-active-source', 'ok');
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Loop', exact: true,
    }), 'Loop ohne aktive Quelle');
    assert.equal(await page.locator('.lp-dialog').count(), 0, 'Loop-Dialog öffnete ohne aktive Quelle');
    recordStep('loop-open-no-active-item', 'ok');

    await importTrigger.click();
    // Vorschau ist Standard: entweder import-confirm erscheint oder (Preflight aus) .source-row.
    await waitOrError(page, page.getByTestId('import-confirm').or(page.locator('.source-row').first()), {timeoutMs: IMPORT_MS, label: 'import-confirm oder source-row nach Import'});
    if (await page.getByTestId('import-confirm').count()) {
      await waitFor(async () => await page.getByTestId('import-confirm').isEnabled(), {timeoutMs: IMPORT_MS, label: 'import-confirm auswaehlbar'});
      await page.getByTestId('import-confirm').click();
    }
    await waitOrError(page, page.locator('.source-row').first(), {timeoutMs: IMPORT_MS, label: 'source-row nach Import'});
    if (multiMode) {
      const expectedNames = [];
      expectedNames.push('foley-noise.mkv');
      for (let i = 1; i < MULTI_FIXTURE_TOTAL; i += 1) {
        expectedNames.push(`foley-noise-${String(i).padStart(2, '0')}.mkv`);
      }
      const visibleNames = await waitFor(async () => {
        const names = await page.evaluate(() => {
          const seen = [];
          for (const row of document.querySelectorAll('.source-row')) {
            const nameEl = row.querySelector('.source-row__name');
            if (nameEl && nameEl.textContent) seen.push(nameEl.textContent.trim());
          }
          return seen;
        });
        const unique = new Set(names);
        return unique.size >= MULTI_FIXTURE_TOTAL
          && expectedNames.every((n) => unique.has(n))
          ? unique
          : false;
      }, {timeoutMs: IMPORT_MS, intervalMs: 150, label: `${MULTI_FIXTURE_TOTAL} Quellen in der Quelle-Liste nach Import`});
      assert.equal(visibleNames.size >= MULTI_FIXTURE_TOTAL, true, `Quellen nicht vollständig sichtbar: ${visibleNames.size}`);
      const missing = expectedNames.filter((n) => !visibleNames.has(n));
      assert.deepEqual(missing, [], 'Fehlende Quellen in der UI: ' + JSON.stringify(missing));
      recordStep('multi-sources', String(visibleNames.size));
    }
    recordStep('import-files', 'ok');
    // Erst nachdem die Wellenform-Peaks geladen sind, ist der Editor wirklich bereit.
    await waitFor(async () => {
      const busy = await page.locator('.wavehost .busybar, .wavehost [role="progressbar"], .wavehost .busy').count().catch(() => 0);
      const errs = await page.locator('.wavehost .inline-error').count().catch(() => 0);
      if (errs > 0) {
        const t = await page.locator('.wavehost .inline-error').first().innerText().catch(() => '');
        throw new Error(`Wellenform-Fehler: ${t.trim().slice(0, 300)}`);
      }
      const probe = await page.evaluate(() => {
        const el = document.querySelector('.wavehost');
        if (!el) return {missing: 'kein wavehost'};
        const deepQuery = (root, selector) => {
          if (!root) return null;
          const direct = root.querySelector ? root.querySelector(selector) : null;
          if (direct) return direct;
          const nodes = root.querySelectorAll ? root.querySelectorAll('*') : [];
          for (const node of nodes) {
            if (node.shadowRoot) {
              const hit = deepQuery(node.shadowRoot, selector);
              if (hit) return hit;
            }
          }
          return null;
        };
        const surface = deepQuery(el, 'svg path, svg polyline, canvas');
        const text = (el.innerText || el.textContent || '') + ' ' + (deepQuery(el, ':scope')?.textContent || '');
        const loading = /Wellenform wird geladen/i.test(text);
        return {hasSurface: !!surface, loading};
      });
      if (probe.missing) throw new Error(probe.missing);
      if (busy > 0 || probe.loading) return false;
      return probe.hasSurface;
    }, {timeoutMs: HEAVY_MS, intervalMs: 150, label: 'Wellenform-Peaks geladen'});
    recordStep('peaks', 'ok');
    await page.evaluate(() => {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('tabindex', '0');
      svg.id = 'e2e-focus-svg';
      document.body.appendChild(svg);
      svg.focus();
    });
    await page.keyboard.press('x');
    await page.evaluate(() => document.getElementById('e2e-focus-svg')?.remove());
    recordStep('center-keyboard-svg-focus', 'ok');
    await page.evaluate(() => {
      const editable = document.createElement('div');
      editable.id = 'e2e-focus-editable';
      editable.setAttribute('contenteditable', 'true');
      editable.textContent = 'e2e';
      document.body.appendChild(editable);
      editable.focus();
    });
    await page.keyboard.press('x');
    await page.evaluate(() => document.getElementById('e2e-focus-editable')?.remove());
    recordStep('center-keyboard-contenteditable-focus', 'ok');
    const resetLastRenderEarly = page.getByRole('button', {name: 'Auf letzte Variante', exact: true});
    await waitFor(async () => await resetLastRenderEarly.count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'Auf-letzte-Variante-Schaltfläche vorhanden',
    });
    await invokeReactOnClick(resetLastRenderEarly, 'Auf letzte Variante ohne Render');
    await invokeReactOnClick(
      page.getByRole('button', {name: 'Variante hören', exact: true}),
      'Variante hören ohne Kandidat',
    );
    await invokeReactOnClick(
      page.getByRole('button', {name: 'Variante in Schleife hören', exact: true}),
      'Variante in Schleife hören ohne Kandidat',
    );
    recordStep('whitebox-center-disabled-guards', 'ok');
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowUp');
    await page.waitForTimeout(100);
    recordStep('center-arrow-empty-candidates', 'ok');
    await shot('02-editor.png');

    // Render: Der Editor uebernimmt ohne Auswahl den Track als Vollauswahl; sonst meldet
    // die Render-Schaltflaeche einen echten Controller-Fehler.
    await waitOrError(page, page.getByTestId('render'), {timeoutMs: INTERACTION_MS, label: 'render'});
    // Ohne vorherige Wahl setzt der Editor eine Vollauswahl ueber den ganzen Track.
    await waitFor(async () => {
      const enabled = await page.getByTestId('render').isEnabled();
      return enabled ? true : false;
    }, {timeoutMs: INTERACTION_MS, intervalMs: 150, label: 'Render auswaehlbar (Vollauswahl)'});
    await page.getByTestId('render').click();
    recordStep('render-click', 'ok');
    await waitOrError(page, page.locator('.candidate-row').first(), {timeoutMs: HEAVY_MS, label: 'candidate-row nach Render'});
    await page.locator('.candidate-row').first().click();
    recordStep('render', 'ok');
    await shot('03-render.png');

    // Echte Wiedergabe: Quelle hoeren, aktuellen Zeitfortschritt am Audio-Element lesen.
    // Das Element stammt aus new Audio() und ist nicht am DOM angehaengt.
    if (skipPlayback) {
      const playCallsBefore = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
      await page.evaluate(() => {
        const desc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'duration');
        window.__e2eDurationDesc = desc;
        Object.defineProperty(HTMLMediaElement.prototype, 'duration', {
          configurable: true, get() { return NaN; },
        });
      });
      await page.getByTestId('play').click();
      await waitFor(async () => await page.evaluate(
        (before) => (globalThis.__e2ePlayCalls || 0) > before, playCallsBefore,
      ), {timeoutMs: INTERACTION_MS, label: 'Audio-Play für Duration-Guard'});
      await page.evaluate(() => {
        const el = globalThis.__e2eAudio;
        if (!el) throw new Error('Audio-Element für Duration-Guard fehlt');
        el.dispatchEvent(new Event('loadedmetadata'));
        el.dispatchEvent(new Event('timeupdate'));
        el.dispatchEvent(new Event('ended'));
      });
      await page.waitForTimeout(150);
      await page.evaluate(() => {
        if (window.__e2eDurationDesc) {
          Object.defineProperty(HTMLMediaElement.prototype, 'duration', window.__e2eDurationDesc);
          delete window.__e2eDurationDesc;
        }
      });
      recordStep('media-player-invalid-duration-guards', 'ok');
      recordStep('playback', 'skipped-no-audio-device');
    } else {
      await page.getByTestId('play').click();
      await waitFor(() => page.evaluate(() => !!globalThis.__e2eAudio), {timeoutMs: INTERACTION_MS, label: 'Audio-Element erfasst'});
      const t0 = await waitFor(() => page.evaluate(() => {
        const el = globalThis.__e2eAudio;
        if (!el) return false;
        const dur = Number(el.duration);
        const ready = Number(el.readyState) >= 1;
        if (!ready || !Number.isFinite(dur) || dur <= 0) return false;
        return {t: Number(el.currentTime) || 0, dur, paused: !!el.paused};
      }), {timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Audio-Metadaten (HAVE_METADATA)'});
      assert.ok(t0 && t0.dur > 0, 'Audio-Dauer unbekannt');
      log('audio-metadata', t0);
      await waitFor(async () => {
        const m = await page.evaluate(() => {
          const el = globalThis.__e2eAudio;
          return {t: Number(el.currentTime) || 0, ended: !!el.ended};
        });
        return m && (m.t > t0.t + 0.05 || m.ended) ? m : false;
      }, {timeoutMs: INTERACTION_MS, intervalMs: 80, label: 'Wiedergabefortschritt'});
      const playCalls = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
      assert.ok(playCalls >= 1, 'HTMLMediaElement.play wurde nicht aufgerufen');
      const timeline = await page.evaluate(() => {
        const el = globalThis.__e2eAudio;
        return {t: Number(el.currentTime) || 0, dur: Number(el.duration) || 0, src: el.currentSrc || el.src};
      });
      assert.ok(timeline.dur > 0 && timeline.t > t0.t, 'Echte Medienspur ohne Fortschritt');
      log('audio', {before: t0.t, after: timeline.t, duration: timeline.dur, playCalls});
    }

    // Warnungen (falls vorhanden) ehrlich bestaetigen; Accept nur ohne Blockade.
    // Die Checkboxen sind die einzige Bestaetigung — es wird genau der aktuelle UI-Zustand geprueft.
    const ackBoxes = await page.locator('input[data-testid^="ack-"]').all();
    recordStep('ack-count', String(ackBoxes.length));
    if (ackBoxes.length > 0) {
      for (const cb of ackBoxes) {
        if (await cb.isChecked()) await cb.uncheck();
      }
      await invokeReactOnClick(page.getByTestId('accept'), 'Accept-Guard ohne Warnungsbestätigung');
      await page.waitForTimeout(200);
      assert.equal(await page.getByTestId('export').isDisabled(), true,
        'Accept ohne Warnungsbestätigung akzeptierte dennoch');
      recordStep('accept-guard-unacked', 'ok');
    }
    for (const cb of ackBoxes) {
      if (!(await cb.isChecked())) await cb.check();
    }
    for (const cb of ackBoxes) {
      assert.equal(await cb.isChecked(), true, 'Warnung nicht bestaetigt: ' + (await cb.getAttribute('data-testid')));
    }
    await waitOrError(page, page.getByTestId('accept'), {timeoutMs: INTERACTION_MS, label: 'accept'});
    assert.equal(await page.getByTestId('accept').isEnabled(), true, 'Accept blockiert: Warnungen fehlen?');
    await page.getByTestId('accept').click();
    // accept ist asynchron (review.set + Store-Update); nicht sofort den
    // Export-Button pruefen, sonst ist der Test timingabhaengig.
    await waitFor(async () => await page.getByTestId('export').isEnabled(), {
      timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Export nach Annahme aktiv',
    });
    recordStep('accept', 'ok');

    // Export: Dialog liefert Zielordner, Vorschau, dann Bestaetigung.
    await waitOrError(page, page.getByTestId('export'), {timeoutMs: INTERACTION_MS, label: 'export'});
    assert.equal(await page.getByTestId('export').isEnabled(), true, 'Export blockiert: keine akzeptierte Variante?');
    await page.getByTestId('export').click();
    await waitOrError(page, page.locator('.modal'), {timeoutMs: INTERACTION_MS, label: 'Export-Dialog'});
    await app.evaluate(() => globalThis.__e2eQueue.unshift({canceled: true}));
    await page.getByRole('button', {name: 'Ziel wählen', exact: true}).click();
    await page.waitForTimeout(300);
    recordStep('export-target-dialog-cancel', 'ok');
    await page.getByRole('button', {name: 'Ziel wählen', exact: true}).click();
    await waitFor(async () => {
      const txt = await page.locator('.modal .field__path').first().innerText();
      return txt && !/Noch nicht gewählt/i.test(txt) ? txt : false;
    }, {timeoutMs: INTERACTION_MS, label: 'Ziel gewaehlt'});
    await page.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitOrError(page, page.locator('.preview-list'), {timeoutMs: HEAVY_MS, label: 'Export-Vorschau'});
    const previewHash = await page.locator('.preview-list__hash').innerText();
    assert.ok(/Hash [0-9a-f]{12}/.test(previewHash), `Vorschau-Hash fehlt: ${previewHash}`);
    await waitOrError(page, page.getByTestId('confirm-export'), {timeoutMs: INTERACTION_MS, label: 'confirm-export'});
    assert.equal(await page.getByTestId('confirm-export').isEnabled(), true, 'Export-Bestaetigung blockiert');
    await page.getByTestId('confirm-export').click();
    await waitOrError(page, page.locator('.inline-success').first(), {timeoutMs: HEAVY_MS, label: 'Export-Erfolg'});
    const successText = await page.locator('.inline-success').first().innerText();
    assert.ok(/Export/.test(successText), `Export-Erfolgstext unerwartet: ${successText}`);
    recordStep('export-success', successText.trim().slice(0, 200));
    await shot('04-export.png');

    const wavs = await waitFor(() => {
      const list = listFiles(dirs.export).filter((p) => p.toLowerCase().endsWith('.wav'));
      return list.length >= 1 ? list : false;
    }, {timeoutMs: HEAVY_MS, intervalMs: 200, label: 'Export-WAV'});
    for (const wav of wavs) {
      const buf = readFileSync(wav);
      assert.ok(buf.length >= 44, `WAV zu klein: ${wav}`);
      assert.equal(buf.subarray(0, 4).toString('ascii'), 'RIFF', `RIFF fehlt: ${wav}`);
      assert.equal(buf.subarray(8, 12).toString('ascii'), 'WAVE', `WAVE fehlt: ${wav}`);
    }
    log('export', {count: wavs.length, base: wavs.map((p) => basename(p))});

    if (multiMode) {
      // Exportdialog schliessen und danach den projektweiten Review-Bestand beim
      // Quellenwechsel sowie die Quellenkopplung der Variantenauswahl pruefen.
      await page.getByRole('button', {name: 'Export schließen', exact: true}).click();
      await waitFor(async () => await page.locator('.modal').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Exportdialog geschlossen',
      });
      const activeSourceLabel = async () => {
        const activeRow = page.locator('.source-row.is-active');
        if (await activeRow.count() !== 1) return '';
        return (await activeRow.getAttribute('aria-label')) || (await activeRow.innerText()).trim();
      };
      const variantCount = async () => {
        const text = await page.locator('.action-rail').innerText();
        const m = /VARIANTEN\s+(\d+)/i.exec(text);
        return m ? Number(m[1]) : null;
      };
      const sourceBefore = await activeSourceLabel();
      const candidatesBefore = await variantCount();
      assert.ok(sourceBefore, 'Keine aktive Quelle vor dem Quellenwechsel');
      assert.ok(candidatesBefore >= 1, 'Kein Kandidat vor dem Quellenwechsel');
      await page.locator('.source-row:not(.is-active)').first().click();
      await waitFor(async () => {
        const label = await activeSourceLabel();
        return label && label !== sourceBefore;
      }, {timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'andere Quelle aktiv'});
      await waitFor(async () => await variantCount() === candidatesBefore, {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Review-Bestand nach Quellenwechsel',
      });
      await waitFor(async () => await page.locator('.candidate-row').count() >= 1, {
        timeoutMs: INTERACTION_MS, label: 'Varianten nach Quellenwechsel sichtbar',
      });
      await page.locator('.candidate-row').first().click();
      await waitFor(async () => {
        const label = await activeSourceLabel();
        return label === sourceBefore;
      }, {timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Quelle der Variante aktiv'});
      await waitFor(async () => await page.locator('.candidate-detail:not(.candidate-detail--empty)').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'Kandidatendetail nach Quellenwechsel',
      });
      recordStep('review-cross-source', 'ok');

      // Vorschlag anlegen, Warnung bestaetigen und mit Entscheidung uebernehmen.
      const startField = page.getByLabel('Start (Frame)');
      const endField = page.getByLabel('Ende (exklusiv)');
      await startField.fill('1000');
      await endField.fill('5000');
      await waitFor(async () => (await startField.inputValue()) === '1000' && (await endField.inputValue()) === '5000', {
        timeoutMs: INTERACTION_MS, label: 'Editorbereich für Vorschlag',
      });
      const nameBefore = (await page.locator('.candidate-detail__name strong').innerText()).trim();
      // T21: Laufende Loop-Wiedergabe muss beim Aktivieren einer neuen Revision enden.
      await page.getByRole('button', {name: 'Variante in Schleife hören', exact: true}).click();
      if (!skipPlayback) {
        await waitFor(async () => page.evaluate(() => {
          const el = globalThis.__e2eAudio;
          return !!el && !el.paused && (Number(el.currentTime) || 0) > 0;
        }), {timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'Loop-Wiedergabe vor Vorschlag'});
      }
      const revisionLoopStart = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
      await page.getByTestId('revision-tools-trigger').click();
      const rv = page.locator('.rv-dialog');
      await rv.waitFor({state: 'visible', timeout: INTERACTION_MS});
      // B44: Globale Review-Tasten duerfen bei offenem Modal nicht durchgreifen,
      // auch wenn der Fokus noch auf dem Ausloeser ausserhalb des Dialogs liegt.
      const modalTrigger = page.getByTestId('revision-tools-trigger');
      await modalTrigger.focus();
      assert.equal(await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]')), false,
        'Fokus liegt unerwartet im geoeffneten Dialog');
      const modalCandidateBefore = await page.locator('.candidate-detail:not(.candidate-detail--empty)').innerText();
      await page.keyboard.press('d');
      await page.waitForTimeout(300);
      const modalCandidateAfter = await page.locator('.candidate-detail:not(.candidate-detail--empty)').innerText();
      assert.equal(modalCandidateAfter, modalCandidateBefore,
        'Tastaturkuerzel aenderte Bewertung bei geoeffnetem Dialog');
      recordStep('modal-shortcut-guard', 'ok');
      await waitFor(async () => await rv.getByRole('button', {name: 'Aktualisieren', exact: true}).isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsliste geladen',
      });
      const initialProposals = await rv.locator('.rv-item').count();
      const createProposal = rv.getByTestId('proposal-create');
      await waitFor(async () => await createProposal.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Vorschlag rendern aktiv',
      });
      await createProposal.click();
      await waitFor(async () => await rv.locator('.rv-item').count() > initialProposals, {
        timeoutMs: HEAVY_MS, intervalMs: 150, label: 'neuer Vorschlag in der Liste',
      });
      const newProposal = rv.locator('.rv-item')
        .filter({has: page.getByRole('button', {name: 'Übernehmen & akzeptieren', exact: true})})
        .filter({hasNotText: 'aktiv'});
      await waitFor(async () => await newProposal.count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'nicht aktiver übernehmbarer Vorschlag',
      });
      const proposalText = await newProposal.innerText();
      const revMatch = /Rev\.\s*(\d+)/.exec(proposalText);
      assert.ok(revMatch, 'Vorschlag ohne Revisionsnummer');
      const revNo = revMatch[1];
      const warningBoxes = newProposal.locator('.rv-warn input[type="checkbox"]');
      for (let i = 0; i < await warningBoxes.count(); i += 1) {
        await warningBoxes.nth(i).check();
      }
      const adoptProposal = newProposal.getByRole('button', {name: 'Übernehmen & akzeptieren', exact: true});
      await waitFor(async () => await adoptProposal.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Vorschlag adoptierbar',
      });
      if (!skipPlayback) {
        const callsBeforeAdopt = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        assert.ok(callsBeforeAdopt > revisionLoopStart, 'Loop-Wiedergabe war vor der Uebernahme nicht aktiv');
      }
      await adoptProposal.click();
      const adoptOutcome = await waitFor(async () => {
        const err = (await page.locator('.rv-dialog .inline-error').first().innerText().catch(() => '')).trim();
        if (err) return {kind: 'error', text: err};
        const dialogText = await rv.innerText();
        if (/Keine Variante ausgewählt/.test(dialogText)) return {kind: 'selection-lost'};
        const adopted = rv.locator('.rv-item').filter({hasText: `Rev. ${revNo}`}).filter({hasText: 'aktiv'});
        if (await adopted.count() === 1) return {kind: 'adopted', text: await adopted.innerText()};
        return null;
      }, {timeoutMs: HEAVY_MS, intervalMs: 150, label: 'Vorschlag adoptiert'});
      assert.equal(adoptOutcome.kind, 'adopted', 'Vorschlag-Adoption: ' + JSON.stringify(adoptOutcome).slice(0, 300));
      assert.ok(adoptOutcome.text.includes('accepted'), 'Neue aktive Revision nicht akzeptiert');
      const detailAfter = await page.locator('.candidate-detail:not(.candidate-detail--empty)').innerText();
      assert.ok(/akzeptiert/i.test(detailAfter), 'Kandidatendetail nach Adoption nicht akzeptiert');
      const nameAfter = (await page.locator('.candidate-detail__name strong').innerText()).trim();
      assert.equal(nameAfter, nameBefore, 'Kandidatenname nach Vorschlagsübernahme geändert');
      await page.waitForTimeout(300);
      if (!skipPlayback) {
        const revisionCallsSettled = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        await page.waitForTimeout(400);
        const revisionCallsAfter = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        assert.equal(revisionCallsAfter, revisionCallsSettled, 'Wiedergabe lief nach Revisionswechsel weiter');
        assert.equal(await page.evaluate(() => !!globalThis.__e2eAudio?.paused), true, 'Audio nach Revisionswechsel nicht pausiert');
        recordStep('playback-revision-stop', 'ok');
      } else {
        recordStep('playback-revision-stop', 'skipped-no-audio');
      }
      await shot('05-proposal-adopted.png');
      recordStep('proposal-adopt-ui', 'ok');

      // Entwurf speichern, Auswahl aendern und über "Laden" wiederherstellen.
      const draftSave = rv.getByTestId('draft-save');
      await waitFor(async () => await draftSave.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Entwurf speichern aktiv',
      });
      await draftSave.click();
      await waitFor(async () => /Entwurf:\s/.test(await rv.innerText()), {
        timeoutMs: INTERACTION_MS, label: 'Entwurf gespeichert',
      });
      const closeRv = rv.getByRole('button', {name: 'Vorschlagsdialog schließen', exact: true});
      await waitFor(async () => await closeRv.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog schließbar',
      });
      await closeRv.click();
      await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog geschlossen',
      });
      await startField.fill('12000');
      await endField.fill('24000');
      await waitFor(async () => (await startField.inputValue()) === '12000' && (await endField.inputValue()) === '24000', {
        timeoutMs: INTERACTION_MS, label: 'Editorbereich nach Entwurf geändert',
      });
      await page.getByTestId('revision-tools-trigger').click();
      await rv.waitFor({state: 'visible', timeout: INTERACTION_MS});
      await waitFor(async () => /Entwurf:\s/.test(await rv.innerText()), {
        timeoutMs: INTERACTION_MS, label: 'Entwurf nach Wiederöffnen',
      });
      await rv.getByTestId('draft-load').click();
      await waitFor(async () => (await startField.inputValue()) === '1000' && (await endField.inputValue()) === '5000', {
        timeoutMs: INTERACTION_MS, label: 'Entwurf in Editor geladen',
      });
      await shot('06-draft-restored.png');
      const closeRv2 = rv.getByRole('button', {name: 'Vorschlagsdialog schließen', exact: true});
      await waitFor(async () => await closeRv2.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog nach Entwurf schließbar',
      });
      await closeRv2.click();
      await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog nach Entwurf geschlossen',
      });
      await page.getByTestId('revision-tools-trigger').click();
      await rv.waitFor({state: 'visible', timeout: INTERACTION_MS});
      await rv.locator('.rv-meta').waitFor({state: 'visible', timeout: INTERACTION_MS});
      const closeRv3 = rv.getByRole('button', {name: 'Vorschlagsdialog schließen', exact: true});
      await waitFor(async () => await closeRv3.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog nach erneutem Öffnen schließbar',
      });
      await page.locator('.rv-backdrop').click({position: {x: 5, y: 5}});
      await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog per Backdrop geschlossen',
      });
      recordStep('draft-reopen-effect-guard', 'ok');
      recordStep('draft-restore-ui', 'ok');

      // Loop-Render: neue Variante, erhaltene Quelle und erhaltener Editorbereich.
      const candidatesBeforeLoop = await variantCount();
      const loopDialog = page.locator('.lp-dialog');
      await page.locator('.app-header').getByRole('button', {name: 'Loop', exact: true}).click();
      await loopDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
      // B62: Der Vorschlag muss mit dem UI-Default-Crossfade (25 ms, bei
      // 48 kHz 1200 Frames) ein gueltiges Fenster N > 2*L liefern.
      await page.evaluate(() => {
        window.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Escape', ctrlKey: true, bubbles: true, cancelable: true,
        }));
      });
      await page.waitForTimeout(50);
      assert.equal(await loopDialog.count(), 1, 'Loop-Dialog schloss bei Modifier-Escape');
      recordStep('escape-modifier-guard', 'ok');
      await ipcFault(app, {method: 'loop.propose', kind: 'transform', delayMs: 800});
      await loopDialog.getByTestId('loop-propose').click();
      await page.waitForTimeout(150);
      await page.evaluate(() => {
        window.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Escape', bubbles: true, cancelable: true,
        }));
      });
      await page.waitForTimeout(100);
      assert.equal(await loopDialog.count(), 1, 'Loop-Dialog schloss bei Escape während busy');
      recordStep('escape-disabled-guard', 'ok');
      await invokeReactOnClick(loopDialog.getByRole('button', {
        name: 'Loop-Dialog schließen', exact: true,
      }), 'Loop-Schließen während busy');
      assert.equal(await loopDialog.count(), 1, 'Loop-Dialog schloss trotz busy');
      recordStep('loop-close-busy-guard', 'ok');
      await waitOrError(page, loopDialog.locator('.lp-result'), {
        timeoutMs: HEAVY_MS, label: 'Loop-Vorschlag mit Default-Crossfade',
      });
      assert.equal(await loopDialog.getByLabel('Crossfade-Frames für Vorschlag', {exact: true}).inputValue(), '1200',
        'UI-Default-Crossfade bei 48 kHz nicht 1200');
      recordStep('loop-propose-default-crossfade', 'ok');
      await loopDialog.getByLabel('Basisname', {exact: true}).fill('loop-e2e');
      await loopDialog.getByLabel('Start-Frame', {exact: true}).fill('1000');
      await loopDialog.getByLabel('End-Frame (exklusiv)', {exact: true}).fill('5000');
      await loopDialog.getByLabel('Crossfade-Frames für Render', {exact: true}).fill('0');
      // B63: Manuelle Aenderungen an Start/Ende/Crossfade invalidieren den
      // zuletzt berechneten Vorschlag samt seiner Kennwerte.
      assert.equal(await loopDialog.locator('.lp-result').count(), 0,
        'Loop-Vorschlag blieb nach manuellen Aenderungen sichtbar');
      recordStep('loop-proposal-invalidated-on-edit', 'ok');
      const loopRender = loopDialog.getByTestId('loop-render');
      await waitFor(async () => await loopRender.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Loop-Render aktiv',
      });
      await patchPlatformThrow(page, 'crypto', 'string');
      await loopRender.click();
      await loopDialog.locator('.inline-error').filter({
        hasText: 'Unbekannter Fehler',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      await restorePlatform(page, 'crypto');
      recordStep('looppanel-errtext-fallback', 'ok');
      await loopRender.click();
      await waitOrError(page, loopDialog.locator('.lp-success'), {
        timeoutMs: HEAVY_MS, label: 'Loop-Erfolg',
      });
      await waitFor(async () => await variantCount() === candidatesBeforeLoop + 1, {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Loop-Variante in der Aktionsleiste',
      });
      await waitFor(async () => (await startField.inputValue()) === '1000' && (await endField.inputValue()) === '5000', {
        timeoutMs: INTERACTION_MS, label: 'Editorbereich nach Loop-Render',
      });
      await shot('07-loop-rendered.png');
      await loopDialog.getByRole('button', {name: 'Loop-Dialog schließen', exact: true}).click();
      await waitFor(async () => await page.locator('.lp-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Loop-Dialog geschlossen',
      });
      recordStep('loop-render-ui', 'ok');

      // Batch-Start: Auswahl einer Nicht-Erstquelle bleibt erhalten.
      const lastSource = page.locator('.source-row').last();
      const lastSourceLabel = ((await lastSource.getAttribute('aria-label')) || (await lastSource.innerText())).trim();
      await lastSource.click();
      await waitFor(async () => (await activeSourceLabel()) === lastSourceLabel, {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'letzte Quelle aktiv',
      });
      await page.getByTestId('batch-trigger').click();
      const bt = page.locator('.bt-dialog');
      await bt.waitFor({state: 'visible', timeout: INTERACTION_MS});
      const btRows = bt.locator('.bt-tracks .bt-row:not(.bt-row--head) input[type="checkbox"]');
      await waitFor(async () => await btRows.count() >= 2, {
        timeoutMs: INTERACTION_MS, label: 'Batch-Quellen sichtbar',
      });
      await btRows.nth(0).check();
      await btRows.nth(1).check();
      await btRows.nth(1).uncheck();
      await btRows.nth(1).check();
      recordStep('batch-uncheck-selection', 'ok');
      await waitFor(async () => await bt.getByTestId('batch-start').isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Batch-Start aktiv',
      });
      await patchPlatformThrow(page, 'crypto', 'string');
      await bt.getByTestId('batch-start').click();
      await bt.locator('.inline-error').filter({hasText: 'E2E_NON_ERROR_STRING'}).waitFor({
        state: 'visible', timeout: INTERACTION_MS,
      });
      await restorePlatform(page, 'crypto');
      await patchPlatformThrow(page, 'crypto', 'object');
      await bt.getByTestId('batch-start').click();
      await bt.locator('.inline-error').filter({hasText: 'Unbekannter Fehler'}).waitFor({
        state: 'visible', timeout: INTERACTION_MS,
      });
      await restorePlatform(page, 'crypto');
      recordStep('batch-create-nonerror-fallback', 'ok');
      const sourceBeforeBatch = await activeSourceLabel();
      await bt.getByTestId('batch-start').click();
      await bt.locator('.bt-status').waitFor({state: 'visible', timeout: IMPORT_MS});
      await waitFor(async () => (await activeSourceLabel()) === sourceBeforeBatch, {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Quelle nach Batch-Start erhalten',
      });
      // B53: Schliessen und Wiederoeffnen muss den laufenden Stapel wieder
      // mit dem Polling verbinden; sonst bleibt die Anzeige auf "Laeuft".
      await page.keyboard.press('Escape');
      await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Batch-Dialog vor Wiederoeffnen geschlossen',
      });
      await page.getByTestId('batch-trigger').click();
      await bt.waitFor({state: 'visible', timeout: INTERACTION_MS});
      await bt.locator('.bt-status').waitFor({state: 'visible', timeout: INTERACTION_MS});
      const batchOutcome = await waitFor(async () => {
        const state = (await bt.locator('.bt-status .bt-state').innerText().catch(() => '')).trim();
        const lower = state.toLowerCase();
        return lower.includes('abgeschlossen') || lower.includes('abgebrochen') || lower.includes('unterbrochen')
          ? state
          : null;
      }, {timeoutMs: 300000, intervalMs: 300, label: 'Batch-Endzustand'});
      assert.ok(batchOutcome.toLowerCase().includes('abgeschlossen'), 'Batch nicht erfolgreich beendet: ' + batchOutcome);
      await waitFor(async () => (await activeSourceLabel()) === sourceBeforeBatch, {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Quelle nach Batch-Ende erhalten',
      });
      await shot('08-batch-completed.png');
      await page.keyboard.press('Escape');
      await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Batch-Dialog per Escape geschlossen',
      });
      recordStep('batch-start-ui', 'ok');
      // B43: Pfeiltasten sind projektweit; beim Wechsel auf eine Variante aus
      // einer anderen Quelle muss die Quelle mitgezogen werden.
      const bridgeRoute = await page.evaluate(async () => {
        const s = window.studio;
        if (!s) return null;
        const cl = await s.call('candidates.list', {limit: 200, offset: 0});
        const tl = await s.call('tracks.list', {limit: 200, offset: 0});
        return {
          candidates: cl.items.map((c) => ({
            candidate_id: c.candidate_id, assignment_id: c.assignment_id, name: c.name, decision: c.decision,
          })),
          tracks: tl.items.map((t) => ({assignment_id: t.assignment_id, basename: t.basename})),
        };
      });
      assert.ok(bridgeRoute && bridgeRoute.candidates, 'Bridge-Abfrage für Pfeiltasten fehlgeschlagen');
      let pairIndex = -1;
      for (let i = 0; i < bridgeRoute.candidates.length - 1; i += 1) {
        if (bridgeRoute.candidates[i].assignment_id !== bridgeRoute.candidates[i + 1].assignment_id) {
          pairIndex = i;
          break;
        }
      }
      assert.ok(pairIndex >= 0, 'Keine zwei benachbarten Varianten aus verschiedenen Quellen');
      const arrowStart = bridgeRoute.candidates[pairIndex];
      const arrowNext = bridgeRoute.candidates[pairIndex + 1];
      const basenameOf = (assignmentId) =>
        (bridgeRoute.tracks.find((t) => t.assignment_id === assignmentId) || {}).basename || '';
      await waitFor(async () => await page.locator('.candidate-row')
        .filter({hasText: arrowNext.name}).count() > 0, {
        timeoutMs: INTERACTION_MS, label: 'Kandidatenliste nach Batch aktualisiert',
      });
      await page.locator('.candidate-row').filter({hasText: arrowStart.name}).first().click();
      await waitFor(async () => (await activeSourceLabel()).includes(basenameOf(arrowStart.assignment_id)), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Quelle der Ausgangsvariante aktiv',
      });
      await waitFor(async () => await page.locator('.candidate-detail:not(.candidate-detail--empty)').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'Ausgangsvariante aktiv',
      });
      await page.keyboard.press('ArrowDown');
      await waitFor(async () => (await page.locator('.candidate-detail__name').innerText()).includes(arrowNext.name), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'nächste Variante per Pfeiltaste',
      });
      await waitFor(async () => (await activeSourceLabel()).includes(basenameOf(arrowNext.assignment_id)), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Quelle nach Pfeiltastenwechsel',
      });
      await page.keyboard.press('ArrowUp');
      await waitFor(async () => (await page.locator('.candidate-detail__name').innerText()).includes(arrowStart.name), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'vorherige Variante per Pfeiltaste',
      });
      await waitFor(async () => (await activeSourceLabel()).includes(basenameOf(arrowStart.assignment_id)), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Quelle nach Aufwärtspfeil',
      });
      recordStep('arrow-cross-source-up', 'ok');
      recordStep('arrow-cross-source', 'ok');
      const playbackCandidate = bridgeRoute.candidates.find((c) => c.decision !== 'rejected');
      assert.ok(playbackCandidate, 'Keine nicht abgelehnte Variante fuer die Wiedergabepruefung');
      await page.locator('.candidate-row').filter({hasText: playbackCandidate.name}).first().click();
      await waitFor(async () => await page.locator('.candidate-detail:not(.candidate-detail--empty)').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'Kandidat nach Batch wählbar',
      });
      // T21: Ablehnen waehrend laufender Loop-Wiedergabe muss diese beenden.
      await page.getByRole('button', {name: 'Variante in Schleife hören', exact: true}).click();
      if (!skipPlayback) {
        await waitFor(async () => page.evaluate(() => {
          const el = globalThis.__e2eAudio;
          return !!el && !el.paused && (Number(el.currentTime) || 0) > 0;
        }), {timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'Loop-Wiedergabe vor Ablehnen'});
        const rejectLoopStart = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        await page.waitForTimeout(250);
        const rejectCallsBefore = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        assert.ok(rejectCallsBefore > rejectLoopStart, 'Loop-Wiedergabe vor Ablehnen nicht aktiv');
      }
      await page.keyboard.press('d');
      await waitFor(async () => /abgelehnt/i.test(await page.locator('.candidate-detail').innerText()), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Ablehnen während Wiedergabe',
      });
      await page.waitForTimeout(300);
      if (!skipPlayback) {
        const rejectCallsSettled = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        await page.waitForTimeout(400);
        const rejectCallsAfter = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        assert.equal(rejectCallsAfter, rejectCallsSettled, 'Wiedergabe lief nach Ablehnen weiter');
        assert.equal(await page.evaluate(() => !!globalThis.__e2eAudio?.paused), true, 'Audio nach Ablehnen nicht pausiert');
        recordStep('playback-reject-stop', 'ok');
      } else {
        recordStep('playback-reject-stop', 'skipped-no-audio');
      }

      // B46: Sequenz startet bei der ausgewaehlten Variante, sonst bei der ersten.
      const seqCandidates = await page.evaluate(async () => {
        const s = window.studio;
        const cl = await s.call('candidates.list', {limit: 200, offset: 0});
        return cl.items.map((c) => ({
          candidate_id: c.candidate_id, name: c.name, decision: c.decision,
          clipDur: (c.end_frame_exclusive - c.start_frame) / c.rate,
        }));
      });
      const seqPlayable = seqCandidates.filter((c) => c.decision !== 'rejected');
      assert.ok(seqPlayable.length >= 2, 'Zu wenige abspielbare Varianten fuer Sequenzstart');
      const seqFirst = seqPlayable[0];
      const seqActive = seqPlayable.find((c) => Math.abs(c.clipDur - seqFirst.clipDur) > 0.005);
      assert.ok(seqActive, 'Keine Variante mit unterscheidbarer Dauer fuer Sequenzstart');
      await page.locator('.candidate-row').filter({hasText: seqActive.name}).first().click();
      await waitFor(async () => (await page.locator('.candidate-detail__name strong').innerText()).includes(seqActive.name), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Sequenz-Startkandidat aktiv',
      });
      await page.evaluate(() => {
        const proto = HTMLMediaElement.prototype;
        const existing = proto.play;
        globalThis.__e2eSeqPlays = [];
        proto.play = function patchedSeqStart(...args) {
          const entry = {duration: null};
          globalThis.__e2eSeqPlays.push(entry);
          const el = this;
          if (Number.isFinite(el.duration) && el.duration > 0) entry.duration = el.duration;
          else el.addEventListener('loadedmetadata', () => { entry.duration = Number(el.duration) || 0; }, {once: true});
          return existing.apply(this, args);
        };
      });
      await page.getByRole('button', {name: 'Sequenz', exact: true}).click();
      const seqFirstDuration = await waitFor(async () => page.evaluate(() => {
        const first = globalThis.__e2eSeqPlays?.[0];
        return first && Number(first.duration) > 0 ? first.duration : null;
      }), {timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'erste Sequenzdauer'});
      assert.ok(Math.abs(seqFirstDuration - seqActive.clipDur) < 0.01,
        `Sequenz startete nicht bei aktiver Variante: ${seqFirstDuration}s statt ${seqActive.clipDur}s (erste spielbare ${seqFirst.clipDur}s)`);
      await page.getByRole('button', {name: 'Stopp', exact: true}).click();
      recordStep('sequence-start-active', 'ok');

      // B47: Auch eine nicht-modale Bestaetigung sperrt globale Review-Tasten.
      const bulkDetailBefore = await page.locator('.candidate-detail').innerText();
      await page.getByRole('checkbox', {name: `Variante ${seqActive.name} markieren`, exact: true}).check();
      const bulkButtons = page.locator('.rr-bulk__buttons');
      const bulkReject = bulkButtons.getByRole('button', {name: /Ablehnen \(\d+\)/});
      await waitFor(async () => await bulkReject.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Sammelablehnung aktiv',
      });
      await bulkReject.click();
      await page.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
      assert.equal(await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]')), false,
        'Fokus liegt unerwartet im Bulk-Bestaetigungsdialog');
      await page.keyboard.press('d');
      await page.waitForTimeout(300);
      assert.equal(await page.locator('.candidate-detail').innerText(), bulkDetailBefore,
        'Tastaturkuerzel aenderte Bewertung bei offener Bulk-Bestaetigung');
      assert.equal(await page.locator('.rr-confirm').count(), 1,
        'Bulk-Bestaetigung wurde durch Tastendruck veraendert');
      await page.keyboard.press('Escape');
      await waitFor(async () => await page.locator('.rr-confirm').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Bulk-Bestaetigung per Escape abgebrochen',
      });
      recordStep('bulk-confirm-shortcut-guard', 'ok');

      // B48: Endlos berechnet die naechste Runde neu und stoppt, wenn die
      // markierte, nicht aktive Variante abgelehnt wird.
      const endlessOther = seqCandidates.find(
        (c) => c.candidate_id !== seqActive.candidate_id && c.decision !== 'rejected',
      );
      assert.ok(endlessOther, 'Keine weitere abspielbare Variante fuer Endlos');
      const seqActiveMark = page.getByRole('checkbox', {
        name: `Variante ${seqActive.name} markieren`, exact: true,
      });
      if (await seqActiveMark.isChecked()) await seqActiveMark.uncheck();
      await page.getByRole('checkbox', {
        name: `Variante ${endlessOther.name} markieren`, exact: true,
      }).check();
      const endlessCallsBefore = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
      await page.getByRole('button', {name: 'Endlos', exact: true}).click();
      if (!skipPlayback) {
        await waitFor(async () => page.evaluate(
          (n) => (globalThis.__e2ePlayCalls || 0) >= n + 1, endlessCallsBefore,
        ), {timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'Endlos spielt'});
      }
      const endlessRow = page.locator('.rr-row').filter({hasText: endlessOther.name}).first();
      await endlessRow.locator('.rr-row__actions .rr-action--bad').click();
      await waitFor(async () => await endlessRow.locator('.candidate-row.is-rejected').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'Endlos-Kandidat abgelehnt',
      });
      if (!skipPlayback) {
        await page.waitForTimeout(1500);
        const endlessCallsSettled = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        await page.waitForTimeout(800);
        const endlessFinal = await page.evaluate(() => ({
          calls: globalThis.__e2ePlayCalls || 0,
          paused: !!globalThis.__e2eAudio?.paused,
        }));
        assert.equal(endlessFinal.calls, endlessCallsSettled,
          'Endlos spielte nach Wegfall der markierten Variante weiter');
        assert.equal(endlessFinal.paused, true, 'Audio nach Ende von Endlos nicht pausiert');
        recordStep('endless-round-recompute', 'ok');
      } else {
        recordStep('endless-round-recompute', 'skipped-no-audio');
      }

      // B49: Suche muss Unterstriche literal behandeln und Quellenangaben
      // (Originalname und Alias) finden.
      const searchBox = page.getByLabel('Varianten durchsuchen');
      const batchNames = seqCandidates
        .filter((c) => c.name.startsWith('general_batch_'))
        .map((c) => c.name)
        .sort();
      assert.ok(batchNames.length >= 2, 'Batch-Kandidaten fuer Suchtest fehlen');
      const rowNames = async () => (await page.locator('.rr-list .candidate-row .candidate-row__name').allInnerTexts())
        .map((s) => s.trim()).sort();
      await searchBox.fill('general_batch_');
      await waitFor(async () => {
        const names = await rowNames();
        return names.length === batchNames.length && batchNames.every((n) => names.includes(n));
      }, {timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Suche mit Unterstrich'});
      await searchBox.fill('foley-noise-01.mkv');
      await waitFor(async () => await page.locator('.rr-list .candidate-row').count() === seqCandidates.length,
        {timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Suche nach Quellenangabe'});
      await searchBox.fill('foley-noise-02.mkv');
      await waitFor(async () => await page.locator('.rr-list .candidate-row').count() === 1,
        {timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Suche nach Quellen-Alias'});
      await searchBox.fill('');
      await waitFor(async () => await page.locator('.rr-list .candidate-row').count() === seqCandidates.length,
        {timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Suche geleert'});
      recordStep('search-name-and-source', 'ok');

      // B52: Escape schliesst einen geoeffneten Dialog.
      await page.getByTestId('revision-tools-trigger').click();
      await page.locator('.rv-dialog').waitFor({state: 'visible', timeout: INTERACTION_MS});
      await page.keyboard.press('Escape');
      await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog per Escape geschlossen',
      });
      recordStep('escape-closes-dialog', 'ok');

      // B54: Ein abgebrochener Stapel darf nicht ueber "Wiederholen" neu
      // gestartet werden; die Engine verweigert batch.retry mit BATCH_STATE.
      await page.getByTestId('batch-trigger').click();
      await bt.waitFor({state: 'visible', timeout: INTERACTION_MS});
      const cancelRows = bt.locator('.bt-tracks .bt-row:not(.bt-row--head) input[type="checkbox"]');
      await waitFor(async () => await cancelRows.count() >= 6, {
        timeoutMs: INTERACTION_MS, label: 'Quellen fuer Abbruchtest sichtbar',
      });
      for (let i = 0; i < 6; i += 1) await cancelRows.nth(i).check();
      await waitFor(async () => await bt.getByTestId('batch-start').isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Abbruchtest startbar',
      });
      await bt.getByTestId('batch-start').click();
      await bt.locator('.bt-status').waitFor({state: 'visible', timeout: IMPORT_MS});
      const cancelButton = bt.locator('.bt-controls').getByRole('button', {name: 'Abbrechen', exact: true});
      await waitFor(async () => await cancelButton.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Abbrechen aktiv',
      });
      await cancelButton.click();
      await waitFor(async () => {
        const t = (await bt.locator('.bt-status .bt-state').innerText().catch(() => '')).trim().toLowerCase();
        return t === 'abgebrochen';
      }, {timeoutMs: 120000, intervalMs: 300, label: 'Batch-Endzustand abgebrochen'});
      const retryButton = bt.locator('.bt-controls').getByRole('button', {name: 'Wiederholen', exact: true});
      assert.equal(await retryButton.isEnabled(), false,
        'Wiederholen bei abgebrochenem Stapel aktiv');
      await page.keyboard.press('Escape');
      await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Abbruchtest-Dialog geschlossen',
      });
      recordStep('batch-cancel-no-retry', 'ok');

      // B55: Nach dem natuerlichen Ende darf Leertaste den letzten Clip nicht
      // erneut starten; Resume gilt nur fuer eine pausierte Wiedergabe.
      if (!skipPlayback) {
        const spaceCallsBefore = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        await page.locator('.rr-list .rr-play').first().click();
        await waitFor(async () => page.evaluate(
          (n) => (globalThis.__e2ePlayCalls || 0) >= n + 1, spaceCallsBefore,
        ), {timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'Clip fuer Endetest gestartet'});
        await waitFor(async () => page.evaluate(() => !!globalThis.__e2eAudio?.ended), {
          timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'Clip beendet',
        });
        await page.evaluate(() => {
          if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
        });
        const spaceCallsAfterEnd = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        await page.keyboard.press('Space');
        await page.waitForTimeout(500);
        const spaceCallsAfterKey = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
        assert.equal(spaceCallsAfterKey, spaceCallsAfterEnd,
          'Leertaste startete nach dem Ende die Wiedergabe erneut');
        recordStep('space-after-ended-no-restart', 'ok');
      } else {
        await page.locator('.rr-list .rr-play').first().click();
        recordStep('space-after-ended-no-restart', 'skipped-no-audio');
      }

      // B56: Textaenderung invalidiert die Request-Vorschau.
      await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
      const rq = page.locator('.rq-modal');
      await rq.waitFor({state: 'visible', timeout: INTERACTION_MS});
      const importSec = rq.locator('.rq-section').first();
      await importSec.getByRole('tab', {name: 'Markdown', exact: true}).click();
      const rqText = importSec.locator('.rq-text');
      await rqText.fill('| id | filename |\n| --- | --- |\n| EDIT-PROBE | edit_probe.wav |');
      await importSec.getByRole('button', {name: 'Vorschau', exact: true}).click();
      await waitFor(async () => (await importSec.locator('tbody').innerText().catch(() => '')).includes('EDIT-PROBE'), {
        timeoutMs: INTERACTION_MS, label: 'Request-Vorschau',
      });
      const rqApply = importSec.getByRole('button', {name: 'Übernehmen', exact: true});
      assert.equal(await rqApply.isEnabled(), true, 'Übernehmen nach Vorschau nicht aktiv');
      await rqText.fill('| id | filename |\n| --- | --- |\n| EDIT-PROBE | edit_probe.wav |\n| EDIT-PROBE-2 | edit_probe2.wav |');
      await waitFor(async () => await rqApply.isDisabled(), {
        timeoutMs: INTERACTION_MS, label: 'Übernehmen nach Textänderung deaktiviert',
      });
      assert.equal(await importSec.locator('tbody').count(), 0, 'Alte Vorschau nach Textänderung sichtbar');
      await page.keyboard.press('Escape');
      await waitFor(async () => await rq.count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Auftrags-Dialog geschlossen',
      });
      recordStep('request-preview-invalidated-on-edit', 'ok');

      // B58: Eine mehrdeutige automatische Zuordnung muss sich manuell
      // aufloesen lassen (Engine-Test test_manual_assign_resolves_ambiguous).
      await page.evaluate(async () => {
        const s = window.studio;
        const doc = {
          schema_version: 1,
          requests: [
            {id: 'AMB-A', filename: 'amb_a.wav', expected_count: 2, source_names: ['foley-noise-01.mkv']},
            {id: 'AMB-B', filename: 'amb_b.wav', expected_count: 2, source_names: ['foley-noise-01.mkv']},
          ],
        };
        const body = JSON.stringify(doc);
        const parsed = await s.call('request.parse', {json: body});
        await s.call('request.commit', {
          json: body, expected_catalog_hash: parsed.catalog_hash,
          mutation_token: 'e2e-amb-' + crypto.randomUUID(),
        });
      });
      await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
      await rq.waitFor({state: 'visible', timeout: INTERACTION_MS});
      const ambMapping = rq.locator('.rq-section').filter({hasText: 'Zuordnung'}).first();
      await waitFor(async () => await ambMapping.locator('tbody tr').count() >= 1, {
        timeoutMs: INTERACTION_MS, label: 'Mapping fuer Ambiguitaetstest',
      });
      const ambRow = ambMapping.locator('tbody tr').filter({hasText: 'foley-noise-01.mkv'}).first();
      // Der Dialog behaelt beim Wiedereroeffnen kurz die alte Listing-Anzeige,
      // bis request.list neu geladen ist; auf den neuen Status warten.
      await waitFor(async () => (await ambRow.innerText()).includes('ambiguous'), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'mehrdeutige Zuordnung sichtbar',
      });
      const ambRowText = await ambRow.innerText();
      assert.ok(ambRowText.includes('ambiguous'), 'Quelle nicht mehrdeutig: ' + ambRowText);
      await ambRow.click();
      const ambInput = ambMapping.locator('input.rq-input');
      const ambAssign = ambMapping.getByRole('button', {name: 'Zuordnen', exact: true});
      await waitFor(async () => await ambInput.count() === 1, {timeoutMs: INTERACTION_MS, label: 'Zuordnungsfeld sichtbar'});
      assert.equal(await ambInput.isEnabled(), true, 'Ambigues Zuordnungsfeld gesperrt');
      assert.equal(await ambAssign.isEnabled(), true, 'Zuordnen bei ambiguer Quelle gesperrt');
      await ambInput.fill('AMB-A');
      await ipcFault(app, {method: 'request.assign', kind: 'error', code: 'E2E_REQUEST_ASSIGN_FAIL'});
      await ambAssign.click();
      await rq.locator('.inline-error').filter({
        hasText: 'E2E_REQUEST_ASSIGN_FAIL',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      await clearIpcFaults(app);
      await ambAssign.click();
      await waitFor(async () => {
        const t = await ambRow.innerText();
        return t.includes('AMB-A') && t.includes('matched') && t.includes('manual');
      }, {timeoutMs: INTERACTION_MS, label: 'Ambiguitaet manuell aufgeloest'});
      assert.equal(await rq.locator('.inline-error').count(), 0, 'Fehler bei manueller Zuordnung');
      await page.keyboard.press('Escape');
      await waitFor(async () => await rq.count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Auftrags-Dialog nach Zuordnung geschlossen',
      });
      recordStep('ambiguous-mapping-manual-assign', 'ok');

      // B59: Zoom-Schaltflaechen in der Wellenform duerfen keinen Auswahl-Drag
      // starten; Zoom muss wirken und Start/Ende unveraendert lassen.
      await page.locator('.wave').waitFor({state: 'visible', timeout: INTERACTION_MS});
      const zoomWave = page.locator('.wave');
      const zoomStart = await page.getByLabel('Start (Frame)').inputValue();
      const zoomEnd = await page.getByLabel('Ende (exklusiv)').inputValue();
      assert.ok((await zoomWave.getAttribute('aria-label') || '').includes('Gesamtansicht'),
        'Wellenform vor Zoom nicht in Gesamtansicht');
      await zoomWave.getByRole('button', {name: 'Vergrößern'}).click();
      await waitFor(async () => (await zoomWave.getAttribute('aria-label') || '').includes('gezoomt'), {
        timeoutMs: INTERACTION_MS, label: 'Wellenform gezoomt',
      });
      assert.equal(await page.getByLabel('Start (Frame)').inputValue(), zoomStart, 'Zoom aenderte Start');
      assert.equal(await page.getByLabel('Ende (exklusiv)').inputValue(), zoomEnd, 'Zoom aenderte Ende');
      const waveAudioExists = await page.evaluate(() => !!globalThis.__e2eAudio);
      if (!waveAudioExists) {
        await page.locator('.transport button').filter({hasText: 'Variante hören'}).click();
        await page.waitForTimeout(200);
      }
      await page.evaluate(() => {
        const el = globalThis.__e2eAudio;
        if (!el) throw new Error('Audio-Element für Follow-Playhead fehlt');
        el.currentTime = 0;
        el.dispatchEvent(new Event('timeupdate'));
      });
      await page.waitForTimeout(250);
      await page.evaluate(() => {
        const el = globalThis.__e2eAudio;
        if (!el) throw new Error('Audio-Element für Follow-Playhead fehlt');
        el.currentTime = Number(el.duration) || 1;
        el.dispatchEvent(new Event('timeupdate'));
      });
      await page.waitForTimeout(250);
      await page.getByLabel('Stopp').click();
      recordStep('wave-follow-playhead-outside-zoom', 'ok');
      const fullViewButton = zoomWave.getByRole('button', {name: 'Gesamtansicht anzeigen'});
      await fullViewButton.focus();
      await page.keyboard.press('Enter');
      await waitFor(async () => (await zoomWave.getAttribute('aria-label') || '').includes('Gesamtansicht'), {
        timeoutMs: INTERACTION_MS, label: 'Wellenform Gesamtansicht per Tastatur',
      });
      recordStep('center-button-enter-guard', 'ok');
      assert.equal(await page.getByLabel('Start (Frame)').inputValue(), zoomStart, 'Gesamtansicht aenderte Start');
      assert.equal(await page.getByLabel('Ende (exklusiv)').inputValue(), zoomEnd, 'Gesamtansicht aenderte Ende');
      recordStep('wave-zoom-preserves-selection', 'ok');

      const wavePointerBox = await zoomWave.boundingBox();
      assert.ok(wavePointerBox, 'Wellenform-Bounding-Box fehlt');
      const wavePointerY = wavePointerBox.y + wavePointerBox.height * 0.65;
      await page.keyboard.down('Shift');
      await page.mouse.move(wavePointerBox.x + wavePointerBox.width * 0.3, wavePointerY);
      await page.mouse.down();
      await page.mouse.move(wavePointerBox.x + wavePointerBox.width * 0.6, wavePointerY, {steps: 5});
      await page.mouse.up();
      await page.keyboard.up('Shift');
      await page.getByLabel('Start (Frame)').fill(zoomStart);
      await page.getByLabel('Ende (exklusiv)').fill(zoomEnd);
      await zoomWave.dispatchEvent('pointerup', {
        pointerId: 987654,
        clientX: wavePointerBox.x + 10,
        clientY: wavePointerY,
        button: 0,
      });
      await page.waitForTimeout(100);
      recordStep('wave-pointer-create-and-release-guard', 'ok');

      // B60: Markierte Varianten haben Vorrang; Sequenz/Endlos muessen auch
      // bei leerer aktueller Filteransicht verfuegbar sein und diese spielen.
      await page.locator('.rr-tabs').getByRole('tab', {name: 'Alle', exact: true}).click();
      await waitOrError(page, page.locator('.rr-list .candidate-row').first(), {
        timeoutMs: INTERACTION_MS, label: 'Variantenliste fuer Markierung',
      });
      const markRow = page.locator('.rr-row').filter({
        has: page.locator('.candidate-row:not(.is-rejected)'),
      }).first();
      await markRow.locator('.rr-row__mark input[type=checkbox]').check();
      await waitFor(async () => await page.locator('.rr-row__mark input:checked').count() >= 1, {
        timeoutMs: INTERACTION_MS, label: 'markierte Variante',
      });
      const rrSearch = page.getByLabel('Varianten durchsuchen');
      await rrSearch.fill('__kein_treffer_b60__');
      await waitFor(async () => await page.locator('.rr-row').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'leere Filteransicht mit Markierung',
      });
      const seqMarks = page.getByRole('button', {name: 'Sequenz', exact: true});
      const loopMarks = page.getByRole('button', {name: 'Endlos', exact: true});
      assert.equal(await seqMarks.isEnabled(), true, 'Sequenz trotz markierter Variante gesperrt');
      assert.equal(await loopMarks.isEnabled(), true, 'Endlos trotz markierter Variante gesperrt');
      const seqMarksBefore = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
      await seqMarks.click();
      if (!skipPlayback) {
        await waitFor(async () => (await page.evaluate(() => globalThis.__e2ePlayCalls || 0)) > seqMarksBefore, {
          timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'Sequenz spielt markierte Variante bei leerem Filter',
        });
      }
      await page.getByRole('button', {name: 'Stopp', exact: true}).click();
      await rrSearch.fill('');
      await waitFor(async () => await page.locator('.rr-list .candidate-row').count() >= 1, {
        timeoutMs: INTERACTION_MS, label: 'Filteransicht nach B60 wieder sichtbar',
      });
      recordStep('sequence-uses-marks-with-empty-filter', 'ok');

      // B61: Tastenwiederholung ist nur fuer Navigation/Seek erlaubt. Eine
      // gehaltene Leertaste darf Play/Pause nicht mehrfach umschalten.
      const repeatRow = page.locator('.rr-row').filter({
        has: page.locator('.candidate-row:not(.is-rejected)'),
      }).first();
      await repeatRow.locator('.candidate-row__name').click();
      await waitFor(async () => await page.locator('.candidate-row.is-active').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'aktive Variante fuer Wiederholungstest',
      });
      const repeatCallsBefore = await page.evaluate(() => globalThis.__e2ePlayCalls || 0);
      await page.getByRole('button', {name: 'Variante in Schleife hören', exact: true}).click();
      if (!skipPlayback) {
        await waitFor(async () => page.evaluate((n) => {
          const el = globalThis.__e2eAudio;
          return (globalThis.__e2ePlayCalls || 0) > n && !!el && !el.paused;
        }, repeatCallsBefore), {timeoutMs: INTERACTION_MS, intervalMs: 50, label: 'Schleifenwiedergabe gestartet'});
        await page.evaluate(() => {
          if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
        });
        const repeatResult = await page.evaluate(() => {
          const before = globalThis.__e2ePlayCalls || 0;
          const pausedBefore = !!globalThis.__e2eAudio?.paused;
          for (let i = 0; i < 2; i += 1) {
            window.dispatchEvent(new KeyboardEvent('keydown', {
              key: ' ', code: 'Space', bubbles: true, cancelable: true, repeat: true,
            }));
          }
          return {
            before, after: globalThis.__e2ePlayCalls || 0,
            pausedBefore, pausedAfter: !!globalThis.__e2eAudio?.paused,
          };
        });
        assert.equal(repeatResult.after, repeatResult.before,
          'Wiederholende Leertaste schaltete die Wiedergabe um');
        assert.equal(repeatResult.pausedBefore, false, 'Schleifenwiedergabe vor Wiederholung pausiert');
        assert.equal(repeatResult.pausedAfter, false, 'Wiederholende Leertaste pausierte die Wiedergabe');
        recordStep('space-repeat-does-not-toggle-playback', 'ok');
      } else {
        recordStep('space-repeat-does-not-toggle-playback', 'skipped-no-audio');
      }
      await page.evaluate(() => {
        if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
        window.dispatchEvent(new KeyboardEvent('keydown', {
          key: ' ', code: 'Space', bubbles: true, cancelable: true, repeat: true,
        }));
        window.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'a', code: 'KeyA', bubbles: true, cancelable: true, repeat: true,
        }));
      });
      recordStep('center-repeat-guards-synthetic', 'ok');
      await page.getByRole('button', {name: 'Stopp', exact: true}).click();

      // B64: Nach erfolgreichem Uebernehmen im Auftragsdialog darf die alte
      // Vorschau mit ihrem Kataloghash nicht aktiv bleiben.
      await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
      await rq.waitFor({state: 'visible', timeout: INTERACTION_MS});
      const b64Import = rq.locator('.rq-section').nth(0);
      await b64Import.getByRole('tab', {name: 'Markdown', exact: true}).click();
      await b64Import.locator('.rq-text').fill('| id | filename |\n| --- | --- |\n| E2E-B64 | e2e_b64.wav |');
      await b64Import.getByRole('button', {name: 'Vorschau', exact: true}).click();
      await waitFor(async () => (await b64Import.locator('tbody tr').innerText().catch(() => '')).includes('E2E-B64'), {
        timeoutMs: INTERACTION_MS, label: 'Request-Vorschau E2E-B64',
      });
      const b64Apply = b64Import.getByRole('button', {name: 'Übernehmen', exact: true});
      assert.equal(await b64Apply.isEnabled(), true, 'Übernehmen nach Vorschau nicht aktiv');
      await b64Apply.click();
      await waitFor(async () => (await rq.locator('.inline-success').innerText().catch(() => '')).includes('Katalog übernommen'), {
        timeoutMs: INTERACTION_MS, label: 'Request-Commit E2E-B64',
      });
      await waitFor(async () => await b64Import.locator('tbody tr').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Request-Vorschau nach Commit entfernt',
      });
      assert.equal(await b64Apply.isDisabled(), true, 'Übernehmen nach Commit weiter aktiv');
      await page.keyboard.press('Escape');
      await waitFor(async () => await rq.count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Auftrags-Dialog nach Commit geschlossen',
      });
      recordStep('request-commit-invalidates-preview', 'ok');
    }

    // Format-&-Render-Panel vollständig durchschalten; reine UI-Coverage, kein Export.
    const formatPanel = page.locator('.format-controls');
    const formatHeader = formatPanel.locator('.format-controls__header');
    await formatHeader.click();
    await formatPanel.locator('.format-controls__panel').waitFor({state: 'visible', timeout: INTERACTION_MS});
    const segs = formatPanel.locator('.format-controls__seg');
    await segs.nth(0).locator('button', {hasText: 'FLAC'}).click();
    await segs.nth(0).locator('button', {hasText: 'WAV'}).click();
    await segs.nth(1).locator('button', {hasText: 'PCM16'}).click();
    await segs.nth(1).locator('button', {hasText: 'PCM24'}).click();
    await segs.nth(2).locator('button', {hasText: 'Native'}).click();
    await segs.nth(2).locator('button', {hasText: '48 kHz'}).click();
    await segs.nth(3).locator('button', {hasText: 'Mono'}).click();
    await segs.nth(3).locator('button', {hasText: 'Native'}).click();
    const dcCheck = formatPanel.getByLabel('DC-Offset entfernen (Mittelwert je Kanal)');
    await dcCheck.check();
    await dcCheck.uncheck();
    const fadeIn = formatPanel.getByLabel('Fade-In in Frames');
    const fadeOut = formatPanel.getByLabel('Fade-Out in Frames');
    const safePre = formatPanel.getByLabel('Verifizierter Vorlauf in Frames');
    const safeTail = formatPanel.getByLabel('Verifizierter Tail in Frames');
    await safePre.fill('200');
    await safeTail.fill('200');
    await fadeOut.fill('100');
    await fadeIn.fill('50');
    await fadeIn.fill('60');
    await fadeIn.fill('abc');
    await waitFor(async () => (await formatPanel.locator('.format-controls__notices li').count()) >= 1, {
      timeoutMs: INTERACTION_MS, label: 'Format-Hinweis bei ungültiger Framezahl',
    });
    await fadeIn.fill('9999999');
    await formatPanel.locator('.format-controls__notices').filter({
      hasText: 'ganze Framezahl',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await safePre.fill('0');
    await fadeIn.fill('10');
    await formatPanel.locator('.format-controls__notices').filter({
      hasText: 'Fade-In überschreitet',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await safeTail.fill('0');
    await fadeOut.fill('10');
    await formatPanel.locator('.format-controls__notices').filter({
      hasText: 'Fade-Out überschreitet',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await safePre.fill('200');
    await safeTail.fill('200');
    await fadeIn.fill('0');
    await fadeOut.fill('0');
    const peakTarget = formatPanel.getByLabel('Peak-Ziel in dBFS (leer = Gain aus)');
    await peakTarget.fill('-6,5');
    await peakTarget.fill('-70');
    await peakTarget.fill('x');
    await formatPanel.locator('.format-controls__notices').filter({
      hasText: 'Peak-Ziel zwischen -60 und -3 dBFS',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await peakTarget.fill('');
    await formatHeader.click();
    await formatPanel.locator('.format-controls__panel').waitFor({state: 'hidden', timeout: INTERACTION_MS});
    await shot('06-format-controls.png');
    recordStep('format-controls-cover', 'ok');

    // Exportdialog: alle Zieltypen/Modi, Namensvalidierung, Vorschau, Status und Start.
    if (!(await page.getByTestId('export').isEnabled())) {
      const openRow = page.locator('.rr-row')
        .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
      await openRow.locator('.candidate-row__name').click();
      await waitFor(async () => await page.locator('.candidate-row.is-active').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'aktive Variante für Exportdialog',
      });
      await acceptActiveCandidate('Aktive Variante für Exportdialog akzeptierbar');
      await waitFor(async () => await page.getByTestId('export').isEnabled(), {
        timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Export nach letzter Annahme aktiv',
      });
    }
    const zipTarget = join(runRoot, 'export-zip');
    const managedTarget = join(runRoot, 'export-managed');
    const workTarget = join(runRoot, 'work-managed');
    mkdirSync(zipTarget, {recursive: true});
    mkdirSync(managedTarget, {recursive: true});
    mkdirSync(workTarget, {recursive: true});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push(
        {paths: [payload.zip]},
        {paths: [payload.managed]},
        {paths: [payload.work]},
      );
    }, {zip: zipTarget, managed: managedTarget, work: workTarget});
    await page.getByTestId('export').click();
    const exportDialog = page.locator('.modal');
    await exportDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportDialog.locator('.seg__btn').filter({hasText: /^ZIP$/}).click();
    const zipInput = exportDialog.locator('input[aria-label="ZIP-Dateiname"]');
    for (const raw of ['', 'export.txt', '.hidden.zip', '.zip',
      'x'.repeat(252) + '.zip', 'a/b.zip']) {
      await zipInput.fill(raw);
      if (raw) {
        await waitFor(async () => await exportDialog.locator('.inline-warn').count() >= 1, {
          timeoutMs: INTERACTION_MS, label: 'ZIP-Namenshinweis',
        });
      }
    }
    await zipInput.fill('extra.zip');
    await waitFor(async () => await exportDialog.locator('.inline-warn').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'gültiger ZIP-Name',
    });
    await exportDialog.locator('.seg__btn').filter({hasText: /^Delta$/}).click();
    await exportDialog.locator('.seg__btn').filter({hasText: /^Voll$/}).click();
    await exportDialog.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportDialog.locator('.field__path').first().innerText())
      .includes(basename(zipTarget)), {timeoutMs: INTERACTION_MS, label: 'ZIP-Ziel gewählt'});
    await exportDialog.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportDialog.locator('.preview-list').waitFor({state: 'visible', timeout: HEAVY_MS});
    await exportDialog.getByTestId('inspect-recovery').click();
    await page.waitForTimeout(500);
    await patchPlatformThrow(page, 'crypto', 'code');
    await exportDialog.getByTestId('confirm-export').click();
    await exportDialog.locator('.inline-error').filter({
      hasText: 'Export fehlgeschlagen',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await restorePlatform(page, 'crypto');
    await waitFor(async () => await exportDialog.getByTestId('confirm-export').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Export nach Nicht-Error-Fehler bereit',
    });
    recordStep('export-dialog-nonerror-code', 'ok');
    await exportDialog.getByTestId('confirm-export').click();
    await waitFor(async () => await exportDialog.locator('.inline-success').count() >= 1, {
      timeoutMs: HEAVY_MS, intervalMs: 150, label: 'ZIP-Export im Exportdialog',
    });
    recordStep('export-dialog-zip', 'ok');

    await exportDialog.locator('.seg__btn').filter({hasText: /^Verwaltet$/}).click();
    await exportDialog.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportDialog.locator('.field__path').first().innerText())
      .includes(basename(managedTarget)), {timeoutMs: INTERACTION_MS, label: 'verwaltetes Ziel gewählt'});
    await exportDialog.locator('button', {hasText: 'Arbeitsverzeichnis wählen'}).click();
    await waitFor(async () => (await exportDialog.locator('.field__path').nth(1).innerText())
      .includes(basename(workTarget)), {timeoutMs: INTERACTION_MS, label: 'Arbeitsverzeichnis gewählt'});
    await ipcFault(app, {method: 'export.status', kind: 'response', value: {pending: false}});
    await invokeReactOnClick(exportDialog.getByTestId('inspect-recovery'),
      'Recovery-Status für verwaltetes Ziel');
    await page.locator('.toast').filter({
      hasText: 'Kein unterbrochener Export für dieses Ziel gefunden.',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('export-inspect-managed-work-token', 'ok');
    await exportDialog.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportDialog.locator('.preview-list').waitFor({state: 'visible', timeout: HEAVY_MS});
    await exportDialog.locator('label.check input').check();
    await exportDialog.getByTestId('confirm-export').click();
    await waitFor(async () => await exportDialog.locator('.inline-success').count() >= 1, {
      timeoutMs: HEAVY_MS, intervalMs: 150, label: 'Managed-Export im Exportdialog',
    });
    recordStep('export-dialog-managed', 'ok');
    await exportDialog.locator('.seg__btn').filter({hasText: /^Ordner$/}).click();
    await page.locator('.modal-backdrop').click({position: {x: 5, y: 5}});
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Exportdialog nach Zusatzexport per Backdrop geschlossen',
    });
    recordStep('export-backdrop-close', 'ok');
    await shot('08-export-dialog-extra.png');

    // Transport, Review-Aktionen, Auswahl-Reset und Wellenform-Gesten.
    const transport = page.locator('.transport');
    await page.getByTestId('play').click();
    await transport.locator('button').filter({hasText: 'Variante hören'}).click();
    await transport.locator('button[aria-label="Pause"]').click();
    await transport.locator('button[aria-label="Stopp"]').click();
    await page.locator('.candidate-detail__actions')
      .getByRole('button', {name: 'Zurückstellen', exact: true}).click();
    await page.waitForTimeout(500);

    const wave = page.locator('.wave');
    await wave.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const box = await wave.boundingBox();
    assert.ok(box, 'Wellenform nicht messbar');
    const startInput = page.getByLabel('Start (Frame)');
    const endInput = page.getByLabel('Ende (exklusiv)');
    const totalFrames = Number(await startInput.getAttribute('max')) + 1;
    const bandStart = box.x + box.width * (1000 / totalFrames);
    const bandEnd = box.x + box.width * (5000 / totalFrames);
    const setRange = async () => {
      await startInput.fill('1000');
      await endInput.fill('5000');
    };
    const drag = async (x1, x2) => {
      await page.mouse.move(x1, box.y + box.height / 2);
      await page.mouse.down();
      await page.mouse.move(x2, box.y + box.height / 2, {steps: 5});
      await page.mouse.up();
    };
    await startInput.fill('');
    await page.waitForTimeout(100);
    recordStep('field-number-empty-input-guard', 'ok');
    await setRange();
    await drag((bandStart + bandEnd) / 2, (bandStart + bandEnd) / 2 + 30);
    await setRange();
    await drag((bandStart + bandEnd) / 2, box.x - 100);
    await setRange();
    await drag((bandStart + bandEnd) / 2, box.x + box.width + 100);
    recordStep('wave-pointer-move-clamps', 'ok');
    await setRange();
    await drag(bandStart + 2, bandStart + 40);
    await setRange();
    await drag(bandEnd - 2, bandEnd + 40);
    await setRange();
    await drag(box.x + box.width * 0.6, box.x + box.width * 0.7);
    await page.mouse.dblclick(box.x + box.width * 0.5, box.y + box.height / 2);
    await page.mouse.move(box.x + box.width * 0.5, box.y + box.height / 2);
    await page.keyboard.down('Control');
    await page.mouse.wheel(0, -200);
    await page.keyboard.up('Control');
    await page.mouse.wheel(0, 200);
    await wave.focus();
    for (const key of ['+', '-', '0', 'ArrowLeft', 'ArrowRight',
      'PageUp', 'PageDown', 'Home', 'End']) {
      await page.keyboard.press(key);
    }
    await wave.focus();
    await page.keyboard.press('+');
    await wave.evaluate((el) => {
      const rect = el.getBoundingClientRect();
      el.dispatchEvent(new MouseEvent('dblclick', {
        bubbles: true, clientX: rect.left + rect.width * 0.5,
        clientY: rect.top + rect.height * 0.5,
      }));
    });
    await page.keyboard.down('Alt');
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowRight');
    await page.keyboard.up('Alt');
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowRight');
    recordStep('wave-keyboard-zoomed-arrows', 'ok');
    await page.evaluate(() => {
      const proto = HTMLCanvasElement.prototype;
      window.__e2eOriginalGetContext = proto.getContext;
      proto.getContext = function () { return null; };
    });
    await wave.focus();
    await page.keyboard.press('+');
    await page.waitForTimeout(150);
    recordStep('wave-canvas-context-null', 'ok');
    await page.evaluate(() => {
      const proto = HTMLCanvasElement.prototype;
      if (window.__e2eOriginalGetContext) proto.getContext = window.__e2eOriginalGetContext;
      delete window.__e2eOriginalGetContext;
    });
    await wave.focus();
    await page.keyboard.press('0');
    await page.keyboard.press('0');
    await page.locator('.wave__zoom button[aria-label="Verkleinern"]').click();
    await page.locator('.wave__zoom').dispatchEvent('dblclick');
    await page.mouse.move(box.x + box.width + 20, box.y + box.height + 20);
    await page.locator('.wave-actions')
      .getByRole('button', {name: 'Auswahl aufheben', exact: true}).click();
    await invokeReactOnClick(page.getByTestId('render'), 'Render ohne Auswahl');
    await page.waitForTimeout(100);
    recordStep('render-no-selection-guard', 'ok');
    await page.locator('.candidate-detail__actions')
      .getByRole('button', {name: 'Auswahl aufheben', exact: true}).click();
    await page.locator('.candidate-detail--empty').waitFor({state: 'visible', timeout: INTERACTION_MS});
    const reselectRow = page.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    await reselectRow.locator('.candidate-row__name').click();
    await waitFor(async () => await page.locator('.candidate-row.is-active').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'aktive Variante nach Wellenformblock',
    });
    recordStep('transport-wave-selection', 'ok');

    // RightRail: Filter, Suche, Markieren, Warnungsbestätigung, Bulk und Undo.
    const rail = page.locator('.rr-panel');
    for (const label of ['Alle', 'Offen', 'Akzeptiert', 'Abgelehnt', 'Zurückgestellt', 'Mit Warnung']) {
      const tab = rail.getByRole('tab', {name: label, exact: true});
      if (await tab.count()) {
        await tab.click();
        await page.waitForTimeout(150);
      }
    }
    await rail.getByRole('tab', {name: 'Alle', exact: true}).click();
    await rail.getByLabel('Varianten durchsuchen').fill('foley');
    await rail.getByLabel('Varianten durchsuchen').fill('');
    await rail.locator('button[aria-label="Varianten aktualisieren"]').click();
    await waitFor(async () => await rail.locator('.rr-row').count() > 0, {
      timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Varianten nach Aktualisierung geladen',
    });
    await rail.getByRole('button', {name: 'Alle gefilterten', exact: true}).click();
    await waitFor(async () => Number((await rail.locator('.rr-bulk__head strong').innerText()).trim()) > 0, {
      timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'alle gefilterten markiert',
    });
    const clearMarks = rail.getByRole('button', {name: 'Leeren', exact: true});
    if (await clearMarks.isEnabled()) await clearMarks.click();
    await waitFor(async () => (await rail.locator('.rr-bulk__head strong').innerText()).trim() === '0', {
      timeoutMs: INTERACTION_MS, label: 'Markierungen geleert',
    });
    await waitFor(async () => await rail.locator('.rr-row').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail-Zeilen nach Markierung geladen',
    });
    const mockWarningPage = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      const items = Array.isArray(res?.items) ? res.items.map((c) => ({...c})) : [];
      const warned = items.filter((c) => Array.isArray(c.warnings) && c.warnings.length > 0);
      if (!warned.length) return null;
      for (const c of items) {
        c.rate = 0;
      }
      for (const c of warned) {
        c.warnings = ['E2E_ACK_WARN_1', 'E2E_ACK_WARN_2', 'E2E_ACK_WARN_3', 'E2E_ACK_WARN_4'];
      }
      return {...res, items};
    });
    assert.ok(mockWarningPage, 'Kein Warnkandidat für >3-Ack-Summary');
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', value: mockWarningPage, persistent: true,
    });
    await rail.locator('button[aria-label="Varianten aktualisieren"]').click();
    await waitFor(async () => {
      const firstWarn = rail.locator('.rr-row:has(.rr-warn-panel)').first();
      return await firstWarn.locator('.rr-warn-list input').count() > 3;
    }, {
      timeoutMs: INTERACTION_MS, label: 'Warnkandidat mit vier Warnungen geladen',
    });
    const mockFrameText = (await rail.locator('.candidate-row__frames').first().innerText()).trim();
    assert.equal(mockFrameText, '—', 'formatFrameCompact mit Rate 0 muss — liefern');
    recordStep('format-frame-compact-zero-rate', 'ok');
    const warnRow = rail.locator('.rr-row:has(.rr-warn-panel)').first();
    if (await warnRow.count()) {
      await warnRow.locator('.rr-row__mark input').check();
      await rail.getByRole('button', {name: /^Annehmen \(\d+\)$/}).click();
      await rail.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
      await rail.locator('.rr-confirm').getByRole('button', {name: 'Abbrechen', exact: true}).click();
      await waitFor(async () => await rail.locator('.rr-confirm').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Sammelannahme abgebrochen',
      });
      await warnRow.locator('.rr-warn-list input').first().check();
      await warnRow.locator('.rr-warn-list input').first().uncheck();
      await warnRow.locator('.rr-warn-list input').first().check();
      recordStep('rightrail-warning-uncheck', 'ok');
      const ackAll = warnRow.locator('.rr-ack-all input');
      if (await ackAll.isChecked()) await ackAll.uncheck();
      await ackAll.check();
      await ackAll.uncheck();
      await ackAll.check();
      await clearMarks.click();
    }
    await clearIpcFaults(app);
    await rail.locator('button[aria-label="Varianten aktualisieren"]').click();
    await waitFor(async () => await rail.locator('.rr-row').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail nach Warnungs-Mock aktualisiert',
    });
    recordStep('rightrail-warning-ack-overflow', 'ok');
    const realWarnRowAfterMock = rail.locator('.rr-row:has(.rr-warn-panel)').first();
    if (await realWarnRowAfterMock.count()) {
      const realWarnAck = realWarnRowAfterMock.locator('.rr-ack-all input');
      if (!(await realWarnAck.isChecked())) await realWarnAck.check();
      recordStep('rightrail-real-warning-ack-after-mock', 'ok');
    }
    const openRow = rail.locator('.rr-row:has(.dot--unreviewed)').first();
    if (await openRow.count()) {
      await openRow.locator('.rr-row__mark input').check();
      await rail.getByRole('button', {name: /^Zurückstellen \(\d+\)$/}).click();
      await rail.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
      await rail.getByTestId('rr-bulk-confirm').click();
      await rail.getByTestId('rr-undo').waitFor({state: 'visible', timeout: HEAVY_MS});
      await rail.getByTestId('rr-undo').click();
      await rail.locator('.rr-undo-list').waitFor({state: 'visible', timeout: HEAVY_MS});
    }
    await rail.locator('.rr-play').first().click();
    const rowAccept = rail.locator('.rr-row:has(.rr-action--ok:not([disabled]))').first();
    if (await rowAccept.count()) await rowAccept.locator('.rr-action--ok').click();
    const rowDefer = rail.locator('.rr-row:has(.rr-action--neutral:not([disabled]))').first();
    if (await rowDefer.count()) await rowDefer.locator('.rr-action--neutral').click();
    const finalRow = rail.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    await finalRow.locator('.candidate-row__name').click();
    await waitFor(async () => await page.locator('.candidate-row.is-active').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'aktive Variante nach RightRail-Block',
    });
    recordStep('rightrail-bulk-undo', 'ok');

    // BatchPanel: Profil, Quellen-Auswahl, Seitenwechsel, Verlauf und Schließen.
    await page.getByTestId('batch-trigger').click();
    const batchDialog = page.locator('.bt-dialog');
    await batchDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    if (await batchDialog.locator('.bt-summary').count()) {
      await batchDialog.locator('button[aria-label="Abschlussmeldung schließen"]').click();
    }
    const profileButtons = await batchDialog.locator('.bt-seg__btn').all();
    for (const button of profileButtons) await button.click();
    await batchDialog.locator('.bt-tracks__nav button').filter({hasText: 'Neu laden'}).click();
    await waitFor(async () => await batchDialog.locator('.bt-list .bt-row:not(.bt-row--head)').count() > 0, {
      timeoutMs: INTERACTION_MS, intervalMs: 100, label: 'Batch-Quellen neu geladen',
    });
    await batchDialog.locator('button').filter({hasText: /^Alle auswählen$/}).click();
    await batchDialog.locator('button').filter({hasText: /^Auswahl leeren$/}).click();
    const selectPage = batchDialog.getByLabel('Alle Quellen dieser Seite auswählen');
    await selectPage.check();
    await selectPage.uncheck();
    const nextPage = batchDialog.locator('.bt-pager button[aria-label="Nächste Seite"]');
    if (await nextPage.isEnabled()) {
      await nextPage.click();
      const previousPage = batchDialog.locator('.bt-pager button[aria-label="Vorherige Seite"]');
      if (await previousPage.isEnabled()) await previousPage.click();
    }
    await batchDialog.locator('.bt-history-head button').click();
    await page.waitForTimeout(300);
    const historyRow = batchDialog.locator('.bt-history__row').first();
    if (await historyRow.count()) {
      await historyRow.click();
      await batchDialog.locator('.bt-status').waitFor({state: 'visible', timeout: IMPORT_MS});
    }
    await batchDialog.locator('button').filter({hasText: /^Alle auswählen$/}).click();
    await waitFor(async () => await batchDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Zusatzbatch startbar',
    });
    await batchDialog.getByTestId('batch-start').click();
    await batchDialog.locator('.bt-status').waitFor({state: 'visible', timeout: IMPORT_MS});
    const pauseBatch = batchDialog.locator('.bt-controls').getByRole('button', {name: 'Pausieren', exact: true});
    await waitFor(async () => await pauseBatch.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Zusatzbatch pausierbar',
    });
    await ipcFault(app, {method: 'batch.pause', kind: 'error', code: 'E2E_BATCH_PAUSE_FAIL'});
    await pauseBatch.click();
    await batchDialog.locator('.inline-error').filter({
      hasText: 'E2E_BATCH_PAUSE_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await waitFor(async () => await pauseBatch.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Pausieren nach Fehler bereit',
    });
    await ipcFault(app, {method: 'batch.pause', kind: 'transform', delayMs: 700});
    await pauseBatch.click();
    await page.waitForTimeout(100);
    await invokeReactOnClick(pauseBatch, 'Pausieren während laufender Steuerung');
    const resumeBatch = batchDialog.locator('.bt-controls').getByRole('button', {name: 'Fortsetzen', exact: true});
    const retryBatch = batchDialog.locator('.bt-controls').getByRole('button', {name: 'Wiederholen', exact: true});
    const cancelBatch = batchDialog.locator('.bt-controls').getByRole('button', {name: 'Abbrechen', exact: true});
    await waitFor(async () => await resumeBatch.isEnabled(), {
      timeoutMs: HEAVY_MS, intervalMs: 100, label: 'Zusatzbatch pausiert',
    });
    await resumeBatch.click();
    await waitFor(async () => await pauseBatch.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Zusatzbatch nach Fortsetzen pausierbar',
    });
    await pauseBatch.click();
    await waitFor(async () => await resumeBatch.isEnabled(), {
      timeoutMs: HEAVY_MS, intervalMs: 100, label: 'Zusatzbatch erneut pausiert',
    });
    if (await retryBatch.isEnabled()) {
      await retryBatch.click();
      await page.waitForTimeout(500);
    }
    await waitFor(async () => await cancelBatch.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Zusatzbatch nach Retry abbrechbar',
    });
    await cancelBatch.click();
    await waitFor(async () => {
      const t = (await batchDialog.locator('.bt-status .bt-state').innerText().catch(() => '')).trim().toLowerCase();
      return t === 'abgebrochen';
    }, {timeoutMs: 120000, intervalMs: 300, label: 'Zusatzbatch abgebrochen'});
    const clearBatchSelection = batchDialog.locator('button').filter({hasText: 'Auswahl leeren'});
    if (await clearBatchSelection.isEnabled()) await clearBatchSelection.click();
    await batchDialog.locator('.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first().check();
    await waitFor(async () => await batchDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Ein-Quellen-Abschlussbatch startbar',
    });
    await batchDialog.getByTestId('batch-start').click();
    await batchDialog.locator('.bt-summary').waitFor({state: 'visible', timeout: 120000});
    await batchDialog.locator('button[aria-label="Abschlussmeldung schließen"]').click();
    await batchDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Zusatzblock geschlossen',
    });
    recordStep('batch-controls-cover', 'ok');

    // RequestsPanel: Formate, Warnung, Commit, Fehler, Leeren und Namenspräfix.
    await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
    const rq = page.locator('.rq-modal');
    await rq.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const importSec = rq.locator('.rq-section').first();
    await importSec.getByRole('tab', {name: 'JSON', exact: true}).click();
    await importSec.getByRole('tab', {name: 'TXT', exact: true}).click();
    await importSec.getByRole('tab', {name: 'Markdown', exact: true}).click();
    await importSec.getByRole('tab', {name: 'TXT', exact: true}).click();
    const rqText = importSec.locator('.rq-text');
    await rqText.fill('E2E-PARSE-ROWS');
    await ipcFault(app, {
      method: 'request.parse', kind: 'response',
      value: {
        rows: [
          {external_key: 'R1', base_name: 'BASE1', parser_rule: 'manual', expected_count: null, scope: 'file'},
          {external_key: 'R2', base_name: 'BASE2', parser_rule: 'manual', expected_count: 2, scope: 'file', filename: 'F2.wav'},
        ],
        warnings: [],
        catalog_hash: 'e2e-catalog',
        source: 'txt',
      },
    });
    await importSec.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitFor(async () => await importSec.locator('.rq-table-wrap').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Request-Vorschau mit Fallback-Zeilen',
    });
    await waitFor(async () => (await importSec.locator('.rq-table-wrap').innerText()).includes('—'), {
      timeoutMs: INTERACTION_MS, label: 'Request-Zeile mit expected_count null',
    });
    recordStep('requests-parse-row-fallbacks', 'ok');
    await clearIpcFaults(app);
    await rqText.fill('ID: E2E-TXT-75\nDateiname: `e2e-txt-75.wav`\n');
    await importSec.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitFor(async () => await importSec.locator('.rq-table-wrap').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'TXT-Request-Vorschau',
    });
    await importSec.getByLabel('Warnungen bestätigt').check();
    await ipcFault(app, {method: 'request.commit', kind: 'error', code: 'E2E_REQUEST_COMMIT_FAIL'});
    await importSec.getByRole('button', {name: 'Übernehmen', exact: true}).click();
    await rq.locator('.inline-error').filter({
      hasText: 'E2E_REQUEST_COMMIT_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await importSec.getByRole('button', {name: 'Übernehmen', exact: true}).click();
    await waitFor(async () => await importSec.locator('.inline-success').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'TXT-Request-Commit',
    });
    await importSec.getByRole('tab', {name: 'JSON', exact: true}).click();
    await rqText.fill('{');
    await importSec.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await rq.locator('.inline-error').first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rq.locator('.modal__foot button').filter({hasText: 'Leeren'}).click();
    await rqText.fill('x'.repeat(4 * 1024 * 1024 + 1));
    await importSec.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await rq.locator('.inline-error').filter({
      hasText: 'EINGABE_ZU_GROSS',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rq.locator('.modal__foot button').filter({hasText: 'Leeren'}).click();
    const namingSec = rq.locator('.rq-section').filter({hasText: 'Namenspräfix'}).first();
    await namingSec.locator('input.rq-input').fill('E2E');
    await namingSec.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitFor(async () => await namingSec.locator('.rq-table').count() > 0
      || await namingSec.locator('.rq-empty').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Namenspräfix-Vorschau',
    });
    const namingApply = namingSec.getByRole('button', {name: 'Anwenden', exact: true});
    if (await namingApply.isEnabled()) {
      await namingApply.click();
      await waitFor(async () => await namingSec.locator('.inline-success').count() > 0, {
        timeoutMs: INTERACTION_MS, label: 'Namenspräfix angewendet',
      });
    }
    await rq.locator('.modal__foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Auftragsdialog nach Zusatzblock geschlossen',
    });
    recordStep('requests-controls-cover', 'ok');

    // RevisionTools: Formulare, Entwurf, Vorschlagsliste und Alternativaktionen.
    await page.getByLabel('Start (Frame)').fill('1000');
    await page.getByLabel('Ende (exklusiv)').fill('5000');
    await ipcFault(app, {
      method: 'editor.get_draft',
      kind: 'response',
      value: {
        draft: {
          draft_id: 'e2e-draft-wrong', assignment_id: 'wrong-assignment',
          track_id: 'wrong-track', start_frame: 0, end_frame_exclusive: 10,
          state_version: 1, candidate_id: null,
        },
      },
    });
    await page.getByTestId('revision-tools-trigger').click();
    const rv = page.locator('.rv-dialog');
    await rv.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rv.locator('.inline-error').filter({
      hasText: 'Entwurf passt nicht zur aktuellen Auswahl',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    const draftLoad = rv.getByTestId('draft-load');
    await waitFor(async () => await draftLoad.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Entwurf laden nach Mismatch aktiv',
    });
    await draftLoad.click();
    await page.waitForTimeout(300);
    const malformedDrafts = [
      {value: {draft: []}, error: 'Ungültige Entwurfsantwort'},
      {value: {draft: {
        draft_id: '', assignment_id: 'a', track_id: 't',
        start_frame: 0, end_frame_exclusive: 10, state_version: 1,
      }}, error: 'Ungültige Entwurfsantwort'},
      {value: {draft: {
        draft_id: 'd', assignment_id: '', track_id: 't',
        start_frame: 0, end_frame_exclusive: 10, state_version: 1,
      }}, error: 'Ungültige Entwurfsantwort'},
      {value: {draft: {
        draft_id: 'd', assignment_id: 'a', track_id: '',
        start_frame: 0, end_frame_exclusive: 10, state_version: 1,
      }}, error: 'Ungültige Entwurfsantwort'},
      {value: {draft: {
        draft_id: 'd', assignment_id: 'a', track_id: 't',
        start_frame: 5, end_frame_exclusive: 5, state_version: 1,
      }}, error: 'Ungültiger Entwurfsbereich'},
      {value: {draft: {
        draft_id: 'd', assignment_id: 'a', track_id: 't',
        start_frame: 0, end_frame_exclusive: 10, state_version: 0,
      }}, error: 'Ungültige Entwurfsversion'},
    ];
    for (const entry of malformedDrafts) {
      await waitFor(async () => await draftLoad.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Entwurf laden nach Malformed-Fall aktiv',
      });
      await ipcFault(app, {
        method: 'editor.get_draft', kind: 'response', value: entry.value,
      });
      await draftLoad.click();
      await page.waitForTimeout(150);
      await rv.locator('.inline-error').filter({
        hasText: entry.error,
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    }
    recordStep('revision-draft-malformed-shapes', 'ok');
    await clearIpcFaults(app);
    await waitFor(async () => await draftLoad.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Entwurf laden nach Malformed-Fällen aktiv',
    });
    await draftLoad.click();
    await page.waitForTimeout(300);
    await rv.getByLabel('Vorschlagziel').selectOption('existing');
    await rv.getByLabel('Vorschlagziel').selectOption('new');
    await rv.getByLabel('Herkunft des Vorschlags').selectOption('manual');
    await rv.getByLabel('Herkunft des Vorschlags').selectOption('editor');
    await rv.getByLabel('Basisname').fill('e2e-rv');
    await rv.getByLabel('Basisname').fill('');
    await rv.getByLabel('Namenspräfix').fill('rv');
    await rv.getByLabel('Namenspräfix').fill('');
    const emptyCreate = rv.getByTestId('proposal-create');
    await waitFor(async () => await emptyCreate.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Vorschlag mit leerem Basisnamen testbar',
    });
    await emptyCreate.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Basisname für eine neue Variante erforderlich.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rv.getByLabel('Namenspräfix').fill('e2e-rvp');
    await rv.getByLabel('Basisname').fill('e2e-rvp-base');
    await ipcFault(app, {method: 'editor.commit', kind: 'error', code: 'E2E_PROPOSAL_PREFIX_FAIL'});
    await emptyCreate.click();
    await rv.locator('.inline-error').filter({
      hasText: 'E2E_PROPOSAL_PREFIX_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('revision-proposal-prefix-param', 'ok');
    await clearIpcFaults(app);
    await rv.getByLabel('Namenspräfix').fill('');
    await rv.getByLabel('Basisname').fill('');
    await ipcFault(app, {
      method: 'proposal.list', kind: 'response',
      value: {candidate_id: 'wrong-candidate', proposals: [], state_version: -1},
    });
    const rvRefresh = rv.locator('.rv-headrow button').filter({hasText: 'Aktualisieren'});
    await rvRefresh.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Ungültige Vorschlagsliste',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await waitFor(async () => await rvRefresh.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Vorschlagsliste nach Fehler aktualisierbar',
    });
    await rvRefresh.click();
    await page.waitForTimeout(300);
    const activeRevisionName = (await page.locator('.candidate-detail__name strong').innerText()).trim();
    const activeRevisionCandidate = await page.evaluate(async ({name}) => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      const found = (Array.isArray(res?.items) ? res.items : [])
        .find((candidate) => candidate.name === name);
      return found ? found.candidate_id : null;
    }, {name: activeRevisionName});
    assert.ok(activeRevisionCandidate, 'Aktiver Kandidat für Revision-Listen-Mock nicht gefunden');
    const revisionList = await page.evaluate(async ({candidateId}) => {
      return await window.studio.call('proposal.list', {candidate_id: candidateId});
    }, {candidateId: activeRevisionCandidate});
    assert.ok(Array.isArray(revisionList?.proposals) && revisionList.proposals.length > 0,
      'Keine Vorschläge für Revision-Listen-Mock vorhanden');
    const revisionListQuiet = {
      ...revisionList,
      proposals: revisionList.proposals.map((proposal) => ({
        ...proposal,
        revision_no: null,
        warnings: [],
      })),
    };
    await ipcFault(app, {
      method: 'proposal.list', kind: 'response', value: revisionListQuiet,
    });
    await rvRefresh.click();
    await rv.locator('.rv-item').first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await waitFor(async () => await rv.locator('.rv-warn').count() === 0
      && await rv.locator('.rv-item .rv-muted').filter({hasText: /^Rev\./}).count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Revision-Liste ohne Revision und Warnungen',
    });
    recordStep('revision-list-no-rev-no-warnings', 'ok');
    await clearIpcFaults(app);
    await ipcFault(app, {
      method: 'proposal.list', kind: 'response',
      value: {
        candidate_id: activeRevisionCandidate,
        current_revision_id: null,
        state_version: 1,
        proposals: [
          {
            candidate_id: activeRevisionCandidate,
            revision_id: 'e2e-rv-good-rev',
            state_version: 1,
            assignment_id: 'e2e-rv-assignment',
            track_id: 'e2e-rv-track',
            start_frame: 0,
            end_frame_exclusive: 10,
            frames: 10,
            rate: 48000,
            name: 'E2E_RV_GOOD',
            decision: 'unreviewed',
            warnings: [],
            artifact_id: null,
            proposal_id: 'e2e-rv-good-prop',
            proposal_state: 'pending',
            is_current: false,
            revision_no: 1,
          },
          {
            candidate_id: activeRevisionCandidate,
            revision_id: 'e2e-rv-malformed-rev',
            start_frame: 0,
            end_frame_exclusive: 10,
            decision: 'unreviewed',
          },
        ],
      },
    });
    await rvRefresh.click();
    await waitFor(async () => await rv.locator('.rv-state--unbekannt').count() === 1
      && await rv.locator('.rv-warn').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Vorschlag mit Fallback-Feldern sichtbar',
    });
    recordStep('revision-proposal-malformed-fallbacks', 'ok');
    await ipcFault(app, {
      method: 'proposal.adopt', kind: 'response',
      value: {
        candidate_id: activeRevisionCandidate,
        revision_id: 'e2e-rv-good-rev',
        state_version: 1,
      },
    });
    await rv.locator('.rv-item').filter({hasText: 'pending'}).first()
      .getByRole('button', {name: 'Übernehmen & akzeptieren', exact: true}).click();
    await page.waitForTimeout(400);
    recordStep('revision-adopt-accepted-no-warnings', 'ok');
    await clearIpcFaults(app);
    await rvRefresh.click();
    await page.waitForTimeout(300);
    const draftSave = rv.getByTestId('draft-save');
    await waitFor(async () => await draftSave.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Entwurf speichern für Fehlerfall aktiv',
    });
    await ipcFault(app, {method: 'editor.save_draft', kind: 'response', value: []});
    await draftSave.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Ungültige Entwurfsantwort',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('revision-save-draft-malformed', 'ok');
    await clearIpcFaults(app);
    await ipcFault(app, {method: 'editor.save_draft', kind: 'response', value: {}});
    await draftSave.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Ungültige Entwurfsantwort',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('revision-save-draft-invalid-record', 'ok');
    await clearIpcFaults(app);
    await patchPlatformThrow(page, 'crypto', 'string');
    await draftSave.click();
    await rv.locator('.inline-error').filter({
      hasText: 'E2E_NON_ERROR_STRING',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await restorePlatform(page, 'crypto');
    await patchPlatformThrow(page, 'crypto', 'code');
    await draftSave.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Unbekannter Fehler',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await restorePlatform(page, 'crypto');
    recordStep('revision-save-draft-nonerror', 'ok');
    await clearIpcFaults(app);
    await ipcFault(app, {method: 'editor.save_draft', kind: 'error', code: 'E2E_SAVE_DRAFT_FAIL'});
    await draftSave.click();
    await rv.locator('.inline-error').filter({
      hasText: 'E2E_SAVE_DRAFT_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await draftSave.click();
    await waitFor(async () => /Entwurf:/.test(
      await rv.locator('.rv-meta').innerText().catch(() => '')), {
      timeoutMs: INTERACTION_MS, label: 'Entwurf nach Fehler gespeichert',
    });
    const rvActiveName = await page.locator('.source-row.is-active .source-row__name').innerText();
    const rvActiveAssignment = await page.evaluate(async (name) => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      return (res?.items ?? []).find((it) => it.basename === name)?.assignment_id ?? null;
    }, rvActiveName);
    assert.ok(rvActiveAssignment, 'Keine aktive Assignment-ID für Revision-Mocks');
    const saveDraftResponse = (assignmentId, candidateId) => ({
      draft_id: `e2e-save-${candidateId}`,
      assignment_id: assignmentId,
      track_id: 'e2e-save-track',
      start_frame: 0,
      end_frame_exclusive: 10,
      state_version: 1,
      candidate_id: candidateId,
      base_revision_id: null,
      loop: null,
      updated_at: '',
    });
    await ipcFault(app, {
      method: 'editor.save_draft', kind: 'response',
      value: saveDraftResponse('wrong-assignment', null),
    });
    await draftSave.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Entwurfsantwort passt nicht zur Aufgabe',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    assert.ok(await page.locator('.candidate-row.is-active').count() >= 1,
      'Keine aktive Variante für Save-Draft-Kandidatenmismatch');
    await ipcFault(app, {
      method: 'editor.save_draft', kind: 'response',
      value: saveDraftResponse(rvActiveAssignment, 'wrong-candidate'),
    });
    await draftSave.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Entwurfsantwort passt nicht zur Variante',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    const draftReset = rv.getByTestId('draft-reset');
    await waitFor(async () => await draftReset.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Entwurf zurücksetzen für Fehlerfall aktiv',
    });
    await ipcFault(app, {
      method: 'editor.reset', kind: 'response',
      value: {deleted: true, draft_id: 'not-the-current-draft'},
    });
    await draftReset.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Zurückgesetzter Entwurf passt nicht zur Sitzung',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await ipcFault(app, {
      method: 'editor.reset', kind: 'response',
      value: {deleted: 'nein', draft_id: 'invalid'},
    });
    await draftReset.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Ungültige Antwort beim Zurücksetzen',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await ipcFault(app, {method: 'editor.reset', kind: 'error', code: 'E2E_RESET_FAIL'});
    await draftReset.click();
    await rv.locator('.inline-error').filter({
      hasText: 'E2E_RESET_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await draftReset.click();
    await page.waitForTimeout(300);
    await rv.locator('.rv-headrow button').filter({hasText: 'Aktualisieren'}).click();
    await page.waitForTimeout(300);
    const listenButton = rv.getByLabel('Vorschlag anhören').first();
    if (await listenButton.count() && await listenButton.isEnabled()) await listenButton.click();
    const dismissButton = rv.locator('.rv-item button').filter({hasText: 'Verwerfen'}).first();
    if (await dismissButton.count()) {
      await ipcFault(app, {
        method: 'proposal.dismiss', kind: 'response',
        value: {candidate_id: 'wrong', revision_id: 'wrong', state_version: -1},
      });
      await dismissButton.click();
      await rv.locator('.inline-error').filter({
        hasText: 'Ungültige Antwort beim Verwerfen',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      await clearIpcFaults(app);
      await waitFor(async () => await dismissButton.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Verwerfen nach Fehler erneut aktiv',
      });
      await dismissButton.click();
      await page.waitForTimeout(500);
    }
    await rv.getByLabel('Basisname').fill('e2e-rv-null');
    await rv.getByLabel('Vorschlagziel').selectOption('new');
    await rv.getByTestId('proposal-create').click();
    await waitFor(async () => await rv.locator('.rv-item button')
      .filter({hasText: 'Nur übernehmen'}).count() > 0, {
      timeoutMs: HEAVY_MS, intervalMs: 150, label: 'neuer Vorschlag für Nur-übernehmen',
    });
    const rvWarnBoxes = rv.locator('.rv-warn input[type="checkbox"]');
    if (await rvWarnBoxes.count()) {
      await rvWarnBoxes.first().check();
      await rvWarnBoxes.first().uncheck();
    }
    const adoptOnly = rv.locator('.rv-item button').filter({hasText: 'Nur übernehmen'}).first();
    if (await adoptOnly.count()) {
      await ipcFault(app, {
        method: 'proposal.adopt', kind: 'response',
        value: {candidate_id: 'wrong', revision_id: 'wrong', state_version: -1},
      });
      await adoptOnly.click();
      await rv.locator('.inline-error').filter({
        hasText: 'Ungültige Antwort beim Übernehmen',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      await clearIpcFaults(app);
      await waitFor(async () => await adoptOnly.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Nur übernehmen nach Fehler erneut aktiv',
      });
      await adoptOnly.click();
      await page.waitForTimeout(500);
    }
    await rv.getByLabel('Basisname').fill('e2e-rv-drop');
    await rv.getByLabel('Vorschlagziel').selectOption('new');
    await rv.getByTestId('proposal-create').click();
    await waitFor(async () => await rv.locator('.rv-item button')
      .filter({hasText: 'Verwerfen'}).count() > 0, {
      timeoutMs: HEAVY_MS, intervalMs: 150, label: 'neuer Vorschlag zum Verwerfen',
    });
    const finalDismiss = rv.locator('.rv-item button').filter({hasText: 'Verwerfen'}).first();
    await ipcFault(app, {
      method: 'proposal.dismiss', kind: 'response',
      value: {candidate_id: 'wrong', revision_id: 'wrong', state_version: -1},
    });
    await finalDismiss.click();
    await rv.locator('.inline-error').filter({
      hasText: 'Ungültige Antwort beim Verwerfen',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await finalDismiss.click();
    await page.waitForTimeout(500);
    await rv.locator('button[aria-label="Vorschlagsdialog schließen"]').click();
    await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog nach Zusatzblock geschlossen',
    });
    recordStep('revision-tools-extra', 'ok');

    await page.getByTestId('revision-tools-trigger').click();
    await rv.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rv.getByLabel('Basisname').fill('bad/name');
    await rv.getByLabel('Vorschlagziel').selectOption('new');
    await rv.getByTestId('proposal-create').click();
    await rv.locator('.inline-error').first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rv.locator('button[aria-label="Vorschlagsdialog schließen"]').click();
    await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog nach Namensfehler geschlossen',
    });
    recordStep('revision-tools-name-error', 'ok');

    // ImportPanel: Optionen, Drag-Events, Fehler-/Erfolgsauswahl und Quellenklick.
    const copyMode = page.getByTestId('import-copy-mode');
    await copyMode.check();
    await copyMode.uncheck();
    const preflight = page.getByTestId('import-preflight');
    await preflight.uncheck();
    await preflight.check();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.bad]}, {paths: [payload.valid]});
    }, {bad: join(runRoot, 'missing-import-76.wav'), valid: fixture});
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').first().waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.locator('.panel--import .import-preview').or(
      page.getByTestId('import-confirm')), {timeoutMs: IMPORT_MS, label: 'Datei-Importvorschau'});
    if (await page.getByTestId('import-cancel').count()) {
      await page.getByTestId('import-cancel').click();
    }
    await page.locator('.dropzone').evaluate((el) => {
      for (const type of ['dragover', 'dragleave', 'drop']) {
        el.dispatchEvent(new DragEvent(type, {
          bubbles: true, cancelable: true, dataTransfer: new DataTransfer(),
        }));
      }
    });
    await page.locator('.source-row').first().click();
    await waitFor(async () => await page.locator('.source-row.is-active').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'Quellenklick im Importpanel',
    });
    const sourceFinalRow = page.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    await sourceFinalRow.locator('.candidate-row__name').click();
    await waitFor(async () => await page.locator('.candidate-row.is-active').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'aktive Variante nach Importpanel-Block',
    });
    recordStep('importpanel-controls', 'ok');

    // Ordner-Import mit einer gültigen und einer ungültigen Datei: Commit-Fehlerpfad.
    const badImportFolder = join(runRoot, 'bad-import');
    mkdirSync(badImportFolder, {recursive: true});
    writeFileSync(join(badImportFolder, 'kaputt.wav'), 'keine gueltige Mediendatei');
    writeFileSync(join(badImportFolder, 'gueltig.mkv'), readFileSync(fixture));
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: badImportFolder});
    await page.getByTestId('import-folder').click();
    await waitOrError(page, page.getByTestId('import-confirm'), {
      timeoutMs: IMPORT_MS, label: 'Ordner-Importvorschau',
    });
    const badConfirm = page.getByTestId('import-confirm');
    if (await badConfirm.count() && await badConfirm.isEnabled()) await badConfirm.click();
    await page.locator('.panel--import .import-problems--error').waitFor({
      state: 'visible', timeout: HEAVY_MS,
    });
    recordStep('importpanel-invalid-file', 'ok');

    await app.evaluate(() => {
      globalThis.__e2eQueue.push({canceled: true});
    });
    await page.getByTestId('import-files').click();
    await page.waitForTimeout(300);
    recordStep('importpanel-dialog-cancel', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {method: 'import.preview', kind: 'error', code: 'E2E_IMPORT_PREVIEW_FAIL'});
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'E2E_IMPORT_PREVIEW_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-preview-error', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {method: 'import.preview', kind: 'error', code: 'DIALOG_CANCELED'});
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'Auswahl abgebrochen.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-preview-cancel-code', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.preview', kind: 'response',
      value: {items: [null], errors: []},
    });
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: /size_bytes|Cannot read propert/,
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-preview-malformed-item', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.preview', kind: 'response',
      value: {items: [{basename: 'neg.wav', size_bytes: -1}], errors: []},
    });
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.locator('.panel--import .import-preview'), {
      timeoutMs: IMPORT_MS, label: 'Importvorschau mit ungültiger Größe',
    });
    if (await page.getByTestId('import-cancel').count()) await page.getByTestId('import-cancel').click();
    recordStep('importpanel-preview-invalid-size', 'ok');
    await page.getByTestId('import-preflight').check();
    await page.getByTestId('import-copy-mode').check();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.locator('.panel--import .import-preview'), {
      timeoutMs: IMPORT_MS, label: 'Importvorschau im Referenzmodus',
    });
    await waitFor(async () => /^Referenzieren \(\d+\)$/.test(
      (await page.getByTestId('import-confirm').innerText()).trim()), {
      timeoutMs: IMPORT_MS, label: 'Referenzmodus Bestätigungstext',
    });
    await waitFor(async () => (await page.locator('.panel--import').innerText())
      .includes('Original bleibt an seinem Ort'), {
      timeoutMs: INTERACTION_MS, label: 'Referenzmodus Hinweis sichtbar',
    });
    await page.getByTestId('import-cancel').click();
    await page.getByTestId('import-copy-mode').uncheck();
    await waitFor(async () => await page.locator('.panel--import .import-preview').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Referenzvorschau geschlossen',
    });
    recordStep('importpanel-reference-copy-mode', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.getByTestId('import-confirm'), {
      timeoutMs: IMPORT_MS, label: 'Importvorschau vor Commit-Fehler',
    });
    await waitFor(async () => await page.getByTestId('import-confirm').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Importbestätigung vor Commit-Fehler',
    });
    await ipcFault(app, {method: 'import.commit', kind: 'error', code: 'E2E_IMPORT_COMMIT_FAIL'});
    await page.getByTestId('import-confirm').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'E2E_IMPORT_COMMIT_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-commit-error', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.preview',
      kind: 'response',
      value: {
        items: Array.from({length: 61}, (_, i) => ({
          basename: i < 2 ? 'dup.wav' : `file-${i}.wav`,
          size_bytes: i * 100,
        })),
        errors: [{}, {code: 'UNKNOWN_X'}],
      },
    });
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .import-problems--warn').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await page.locator('.panel--import .import-problems--error').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await page.locator('.panel--import .import-preview__more').filter({
      hasText: '… 1 weitere',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-preview-edge', 'ok');
    const importCancel = page.getByTestId('import-cancel');
    if (await importCancel.count() && await importCancel.isEnabled()) await importCancel.click();
    await waitFor(async () => await page.locator('.panel--import .import-preview').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Importvorschau abgebrochen',
    });
    await page.getByTestId('import-preflight').uncheck();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {method: 'import.commit', kind: 'error', code: 'E2E_IMPORT_DIRECT_FAIL'});
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'E2E_IMPORT_DIRECT_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.getByTestId('import-preflight').check();
    recordStep('importpanel-direct-commit-error', 'ok');
    await page.getByTestId('import-preflight').uncheck();
    await patchPlatformThrow(page, 'crypto', 'string');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'Unbekannter Fehler.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await restorePlatform(page, 'crypto');
    recordStep('importpanel-nonerror-string', 'ok');
    await patchPlatformThrow(page, 'crypto', 'code');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'Fehler (E2E_NON_ERROR_CODE)',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await restorePlatform(page, 'crypto');
    recordStep('importpanel-nonerror-code', 'ok');
    const importDropZone = page.locator('.panel--import .dropzone');
    await importDropZone.dispatchEvent('dragover');
    await waitFor(async () => /dropzone--over/.test(await importDropZone.getAttribute('class') ?? ''), {
      timeoutMs: INTERACTION_MS, label: 'Dropzone DragOver aktiv',
    });
    await importDropZone.dispatchEvent('dragleave');
    await waitFor(async () => !/dropzone--over/.test(await importDropZone.getAttribute('class') ?? ''), {
      timeoutMs: INTERACTION_MS, label: 'Dropzone DragOver wieder aus',
    });
    recordStep('importpanel-dragover-state', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {method: 'import.commit', kind: 'error', code: 'IMPORT_PARTIAL'});
    const tracksForInvalidFrames = await page.evaluate(async () => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      return (Array.isArray(res?.items) ? res.items : []).map((track, index) => (
        index === 0 ? {...track, frames: 0} : track
      ));
    });
    assert.ok(tracksForInvalidFrames.length > 0, 'Keine Tracks für Frames-0-Mock vorhanden');
    await ipcFault(app, {
      method: 'tracks.list', kind: 'response',
      value: {items: tracksForInvalidFrames, total: tracksForInvalidFrames.length},
    });
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'Der Import wurde nur teilweise ausgeführt',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.locator('.wavehost .inline-error').filter({
      hasText: 'Ungültige Länge der Quelle',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    const invalidWave = page.locator('.wave');
    await invalidWave.focus();
    await page.keyboard.press('+');
    const invalidWaveBox = await invalidWave.boundingBox();
    assert.ok(invalidWaveBox, 'Wellenform bei Frames 0 nicht messbar');
    await page.mouse.move(
      invalidWaveBox.x + invalidWaveBox.width / 2,
      invalidWaveBox.y + invalidWaveBox.height / 2,
    );
    await page.keyboard.down('Control');
    await page.mouse.wheel(0, -200);
    await page.keyboard.up('Control');
    await invokeReactOnClick(page.locator('.wave__zoom button[aria-label="Vergrößern"]'),
      'Vergrößern bei Frames 0');
    await invokeReactOnClick(page.locator('.wave__zoom button[aria-label="Gesamtansicht anzeigen"]'),
      'Gesamtansicht bei Frames 0');
    recordStep('wave-frames-zero-guards', 'ok');
    await clearIpcFaults(app);
    await page.getByTestId('import-preflight').check();
    recordStep('importpanel-partial-invalid-frames', 'ok');
    const activeImportSource = (await page.locator('.source-row.is-active .source-row__name').innerText()).trim();
    const activeImportAssignment = await page.evaluate(async ({name}) => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const found = (Array.isArray(res?.items) ? res.items : [])
        .find((item) => item.basename === name);
      return found ? found.assignment_id : null;
    }, {name: activeImportSource});
    assert.ok(activeImportAssignment, 'Aktive Quelle für Import-Commit-Fehlerantwort nicht gefunden');
    await page.getByTestId('import-preflight').uncheck();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.commit', kind: 'response',
      value: {
        items: [{assignment_id: activeImportAssignment}],
        errors: [{basename: 'partial.wav', code: 'E2E_COMMIT_PARTIAL'}],
      },
    });
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'partial.wav',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.locator('.panel--import .import-problems--error').filter({
      hasText: 'E2E_COMMIT_PARTIAL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.getByTestId('import-preflight').check();
    recordStep('importpanel-commit-response-errors', 'ok');
    await page.getByTestId('import-preflight').uncheck();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.commit', kind: 'response',
      value: {items: null, errors: [{basename: '', message: 'E2E_MSG_FALLBACK'}]},
    });
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .import-problems--error').filter({
      hasText: 'E2E_MSG_FALLBACK',
    }).waitFor({state: 'visible', timeout: IMPORT_MS});
    recordStep('importpanel-commit-malformed-items', 'ok');
    await clearIpcFaults(app);
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.commit', kind: 'response', value: {items: null, errors: null},
    });
    await page.getByTestId('import-files').click();
    await page.locator('.toast').filter({hasText: 'Import: 0 Quellen'}).last()
      .waitFor({state: 'visible', timeout: IMPORT_MS});
    await waitFor(async () => await page.getByTestId('import-files').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Import nach malformed Errors-Array bereit',
    });
    recordStep('importpanel-commit-malformed-errors', 'ok');
    await clearIpcFaults(app);
    await page.getByTestId('import-preflight').check();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {method: 'import.preview', kind: 'response', value: {}});
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.locator('.panel--import .import-preview'), {
      timeoutMs: IMPORT_MS, label: 'Importvorschau mit malformed Antwort',
    });
    await waitFor(async () => await page.getByTestId('import-confirm').isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Importbestätigung bei leerer Malformed-Vorschau gesperrt',
    });
    await page.getByTestId('import-cancel').click();
    await waitFor(async () => await page.locator('.panel--import .import-preview').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Malformed-Vorschau geschlossen',
    });
    recordStep('importpanel-preview-malformed-response', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.getByTestId('import-confirm'), {
      timeoutMs: IMPORT_MS, label: 'Importvorschau vor Busy-Commit',
    });
    const importBusyConfirm = page.getByTestId('import-confirm');
    await waitFor(async () => await importBusyConfirm.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Importbestätigung für Busy-Commit aktiv',
    });
    await ipcFault(app, {
      method: 'import.commit', kind: 'response', delayMs: 800,
      value: {items: [], errors: []},
    });
    await importBusyConfirm.click();
    await invokeReactOnClick(importBusyConfirm, 'Import-Bestätigung während Commit');
    await invokeReactOnClick(page.getByTestId('import-cancel'), 'Import-Abbruch während Commit');
    await page.waitForTimeout(1200);
    recordStep('importpanel-busy-commit-guards', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push(
        {paths: [payload.path]},
        {paths: [payload.path]},
      );
    }, {path: fixture});
    await ipcFault(app, {method: 'import.preview', kind: 'transform', delayMs: 800});
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .import-preview').waitFor({
      state: 'visible', timeout: IMPORT_MS,
    });
    await invokeReactOnClick(page.getByTestId('import-files'), 'Import-Dateien während laufender Vorschau');
    await page.locator('.panel--import .import-preview__stats').waitFor({
      state: 'visible', timeout: IMPORT_MS,
    });
    if (await page.getByTestId('import-cancel').count()) {
      await page.getByTestId('import-cancel').click();
    }
    await waitFor(async () => await page.locator('.panel--import .import-preview').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Importvorschau nach Start-Busy-Guard geschlossen',
    });
    recordStep('importpanel-start-busy-guard', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.preview', kind: 'response', value: {items: [], errors: []},
    });
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .import-preview').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await page.locator('.panel--import .import-preview__stats').filter({
      hasText: '0 Dateien',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    assert.equal(await page.locator('.panel--import .import-preview__list').count(), 0,
      'Leere Importvorschau darf keine Quellenliste zeigen');
    recordStep('importpanel-preview-empty', 'ok');
    const importCancelEmpty = page.getByTestId('import-cancel');
    if (await importCancelEmpty.count() && await importCancelEmpty.isEnabled()) await importCancelEmpty.click();
    await waitFor(async () => await page.locator('.panel--import .import-preview').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Leere Importvorschau abgebrochen',
    });

    await app.evaluate(() => globalThis.__e2eQueue.push({throw: 'E2E_PICK_FILES_THROW'}));
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'INTERNAL_ERROR',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-pick-files-throw', 'ok');
    await app.evaluate(() => globalThis.__e2eQueue.push({throw: 'E2E_PICK_FOLDER_THROW'}));
    await page.getByTestId('import-folder').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'INTERNAL_ERROR',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-pick-folder-throw', 'ok');
    await app.evaluate(() => globalThis.__e2eQueue.push({canceled: true}));
    await page.getByTestId('import-folder').click();
    await page.waitForTimeout(300);
    recordStep('importpanel-pick-folder-cancel', 'ok');
    await waitFor(async () => await page.locator('.rr-panel .busybar').count() === 0
      && await page.locator('.rr-panel .inline-error').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail für Kandidatenfehler idle',
    });
    await page.getByTestId('import-preflight').uncheck();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {method: 'import.commit', kind: 'error', code: 'IMPORT_PARTIAL'});
    await ipcFault(app, {
      method: 'candidates.list', kind: 'error', code: 'E2E_RR_CANDIDATES_STATE',
    });
    await page.getByTestId('import-files').click();
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'Der Import wurde nur teilweise ausgeführt',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.locator('.rr-panel .inline-error').filter({
      hasText: 'E2E_RR_CANDIDATES_STATE',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-partial-candidates-error', 'ok');
    await clearIpcFaults(app);
    await page.getByTestId('import-preflight').check();
    const railStateRecover = page.locator('.rr-panel')
      .getByRole('button', {name: 'Varianten aktualisieren', exact: true});
    await railStateRecover.click();
    await waitFor(async () => await page.locator('.rr-panel .inline-error').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail-Kandidatenfehler zurückgesetzt',
    });
    await page.evaluate(() => {
      const input = document.createElement('input');
      input.type = 'file';
      input.id = 'e2e-real-drop-input';
      input.multiple = true;
      input.style.display = 'none';
      document.body.appendChild(input);
    });
    await page.setInputFiles('#e2e-real-drop-input', fixture);
    await page.evaluate(() => {
      const input = document.getElementById('e2e-real-drop-input');
      if (!input) throw new Error('Datei-Input für Drop fehlt');
      const dt = new DataTransfer();
      for (const file of input.files) dt.items.add(file);
      const zone = document.querySelector('.dropzone');
      if (!zone) throw new Error('Dropzone fehlt');
      zone.dispatchEvent(new DragEvent('drop', {
        bubbles: true, cancelable: true, dataTransfer: dt,
      }));
      input.remove();
    });
    await page.locator('.panel--import .import-preview').waitFor({
      state: 'visible', timeout: IMPORT_MS,
    });
    await page.locator('.panel--import .import-preview__list').filter({
      hasText: 'foley-noise.mkv',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-real-drop-success', 'ok');
    const realDropCancel = page.getByTestId('import-cancel');
    if (await realDropCancel.count() && await realDropCancel.isEnabled()) {
      await realDropCancel.click();
    }
    await waitFor(async () => await page.locator('.panel--import .import-preview').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Echter Drop-Vorschau abgebrochen',
    });
    await page.locator('.dropzone').evaluate((el) => {
      const dt = new DataTransfer();
      dt.items.add(new File(['keine mediendatei'], 'drop-probe.wav', {type: 'audio/wav'}));
      el.dispatchEvent(new DragEvent('drop', {
        bubbles: true, cancelable: true, dataTransfer: dt,
      }));
    });
    await page.locator('.toast--error').filter({
      hasText: 'Drop fehlgeschlagen',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('importpanel-drop-error', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.getByTestId('import-confirm'), {
      timeoutMs: IMPORT_MS, label: 'Importvorschau vor unbekanntem Assignment',
    });
    const unknownAssignmentConfirm = page.getByTestId('import-confirm');
    await waitFor(async () => await unknownAssignmentConfirm.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Importbestätigung für unbekanntes Assignment aktiv',
    });
    await ipcFault(app, {
      method: 'import.commit', kind: 'response',
      value: {items: [{assignment_id: 'e2e-unknown-assignment'}], errors: []},
    });
    await unknownAssignmentConfirm.click();
    await page.waitForTimeout(500);
    recordStep('store-refresh-unknown-assignment', 'ok');
    await page.locator('.source-row').first().click();
    await waitFor(async () => await page.locator('.source-row.is-active').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'Aktive Quelle nach unbekanntem Assignment wiederhergestellt',
    });
    await waitFor(async () => await page.locator('.candidate-row').count() > 0, {
      timeoutMs: HEAVY_MS, label: 'Varianten nach unbekanntem Assignment wiederhergestellt',
    });

    // Letzte CenterView-/Media-Handler: Reset auf letzten Render, Media-Events, Ablehnen.
    await page.getByLabel('Präfix', {exact: true}).fill('e2e');
    await page.getByLabel('Präfix', {exact: true}).fill('');
    await page.getByLabel('Basisname', {exact: true}).fill('e2e');
    await page.getByLabel('Basisname', {exact: true}).fill('');
    await page.getByLabel('Präfix', {exact: true}).fill('e2e');
    await page.getByLabel('Basisname', {exact: true}).fill('e2e-base');
    recordStep('render-prefix-basename-params', 'ok');
    await page.getByLabel('Start (Frame)').fill('1000');
    await page.getByLabel('Ende (exklusiv)').fill('5000');
    await page.getByTestId('render').click();
    const resetLast = page.getByRole('button', {name: 'Auf letzte Variante', exact: true});
    await waitFor(async () => await resetLast.isEnabled(), {
      timeoutMs: HEAVY_MS, intervalMs: 100, label: 'letzter Render für Auswahl-Reset',
    });
    await resetLast.click();
    await page.getByLabel('Präfix', {exact: true}).fill('');
    await page.getByLabel('Basisname', {exact: true}).fill('');
    const existingRenderCandidate = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      const first = (Array.isArray(res?.items) ? res.items : [])[0] ?? null;
      return first ? {...first, name: `E2E_REPLACE_${first.name}`} : null;
    });
    assert.ok(existingRenderCandidate, 'Kein bestehender Kandidat für Store-Replace vorhanden');
    await ipcFault(app, {
      method: 'editor.commit', kind: 'response', value: existingRenderCandidate,
    });
    const renderExistingButton = page.getByTestId('render');
    await waitFor(async () => await renderExistingButton.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Render-Button für Store-Replace aktiv',
    });
    await renderExistingButton.click();
    await page.locator('.toast').filter({
      hasText: `Variante erzeugt: ${existingRenderCandidate.name}`,
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    recordStep('store-render-replace-existing', 'ok');
    await clearIpcFaults(app);
    const playCandidate = page.locator('.transport button').filter({hasText: 'Variante hören'});
    for (const eventType of ['error', 'ended', 'abort']) {
      await playCandidate.click();
      await page.waitForTimeout(400);
      await page.evaluate((type) => {
        const el = globalThis.__e2eAudio;
        if (el) el.dispatchEvent(new Event(type));
      }, eventType);
      await page.waitForTimeout(300);
      if (eventType === 'error') {
        await page.waitForTimeout(200);
        const toastClose = page.locator('.toast__close').first();
        if (await toastClose.count()) await toastClose.click();
      }
    }
    const seqRow = page.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const seqClear = page.locator('.rr-bulk__mark-actions button').filter({hasText: 'Leeren'});
    if (await seqClear.isEnabled()) await seqClear.click();
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').check();
    await page.locator('.rr-seqbtn').filter({hasText: 'Endlos'}).click();
    await page.waitForTimeout(500);
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('ended'));
    });
    await page.waitForTimeout(800);
    await page.getByLabel('Stopp').click();
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').uncheck();
    recordStep('media-loop-next-round', 'ok');
    const nextRoundStaleCandidate = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      const item = (Array.isArray(res?.items) ? res.items : []).find((c) => c.decision !== 'rejected');
      return item ?? null;
    });
    assert.ok(nextRoundStaleCandidate, 'Kein Kandidat für Next-Round-Stale-Tests');
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').check();
    await page.locator('.rr-seqbtn').filter({hasText: 'Endlos'}).click();
    await page.waitForTimeout(500);
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').uncheck();
    await ipcFault(app, {
      method: 'candidates.list', kind: 'error', delayMs: 800, code: 'E2E_NEXT_ROUND_STALE',
    });
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('ended'));
    });
    await page.waitForTimeout(200);
    await page.getByLabel('Stopp').click();
    await page.waitForTimeout(900);
    recordStep('media-loop-next-round-stale-error', 'ok');
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').check();
    await page.locator('.rr-seqbtn').filter({hasText: 'Endlos'}).click();
    await page.waitForTimeout(500);
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').uncheck();
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', delayMs: 800,
      value: {items: [nextRoundStaleCandidate], total: 1},
    });
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('ended'));
    });
    await page.waitForTimeout(200);
    await page.getByLabel('Stopp').click();
    await page.waitForTimeout(900);
    recordStep('media-loop-next-round-stale-success', 'ok');
    await playCandidate.click();
    await page.waitForTimeout(400);
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('error'));
      const stop = document.querySelector('.transport button[aria-label="Stopp"]');
      if (stop) stop.click();
    });
    await page.waitForTimeout(400);
    recordStep('media-clip-error-after-stop-guard', 'ok');
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').check();
    await page.locator('.rr-seqbtn').filter({hasText: 'Endlos'}).click();
    await page.waitForTimeout(500);
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('ended'));
      setTimeout(() => {
        const stop = document.querySelector('.transport button[aria-label="Stopp"]');
        if (stop) stop.click();
      }, 0);
    });
    await page.waitForTimeout(600);
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').uncheck();
    recordStep('media-loop-timer-stop-guard', 'ok');

    await seqRow.locator('.rr-row__mark input[type="checkbox"]').check();
    await page.locator('.rr-seqbtn').filter({hasText: 'Endlos'}).click();
    await page.waitForTimeout(500);
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').uncheck();
    await page.waitForTimeout(200);
    await ipcFault(app, {
      method: 'candidates.list', kind: 'error', code: 'E2E_NEXT_ROUND_FAIL', persistent: true,
    });
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('ended'));
    });
    await page.locator('.toast--error').filter({
      hasText: 'E2E_NEXT_ROUND_FAIL',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.getByLabel('Stopp').click();
    await clearIpcFaults(app);
    recordStep('media-loop-next-round-error', 'ok');

    await seqRow.locator('.rr-row__mark input[type="checkbox"]').check();
    await page.locator('.rr-seqbtn').filter({hasText: 'Endlos'}).click();
    await page.waitForTimeout(500);
    await seqRow.locator('.rr-row__mark input[type="checkbox"]').uncheck();
    const railSearch = page.getByLabel('Varianten durchsuchen');
    await railSearch.fill('zzz-kein-treffer');
    await page.waitForTimeout(400);
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('ended'));
    });
    await page.locator('.toast').filter({
      hasText: 'Keine abspielbaren Varianten mehr.',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await railSearch.fill('');
    await page.getByLabel('Stopp').click();
    recordStep('media-loop-next-round-empty', 'ok');
    await playCandidate.click();
    await page.waitForTimeout(400);
    await page.getByLabel('Pause').click();
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.locator('body').click({position: {x: 5, y: 5}});
    await page.keyboard.press('Space');
    await page.waitForTimeout(400);
    await page.keyboard.press('Space');
    await page.waitForTimeout(300);
    await page.getByLabel('Stopp').click();
    recordStep('media-resume-space', 'ok');

    await page.evaluate(() => {
      const proto = HTMLMediaElement.prototype;
      const prev = proto.play;
      globalThis.__e2eRejectPlayValue = null;
      proto.play = function patchedReject(...a) {
        if (globalThis.__e2eRejectPlayValue) return Promise.reject(globalThis.__e2eRejectPlayValue);
        return prev.apply(this, a);
      };
    });
    await page.evaluate(() => { globalThis.__e2eRejectPlayValue = 'E2E_NON_ERROR_REJECT'; });
    await playCandidate.click();
    await page.locator('.toast--error').filter({
      hasText: 'PLAYBACK_FAILED',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.evaluate(() => { globalThis.__e2eRejectPlayValue = null; });
    recordStep('media-play-reject-nonerror', 'ok');

    await page.evaluate(() => {
      const proto = HTMLMediaElement.prototype;
      const prev = proto.pause;
      globalThis.__e2eThrowPause = false;
      proto.pause = function patchedPause(...a) {
        if (globalThis.__e2eThrowPause) {
          globalThis.__e2eThrowPause = false;
          throw new Error('E2E_PAUSE_THROW');
        }
        return prev.apply(this, a);
      };
    });
    await page.getByLabel('Start (Frame)').fill('1000');
    await page.getByLabel('Ende (exklusiv)').fill('5000');
    await page.getByTestId('play').click();
    await page.waitForTimeout(600);
    await page.evaluate(() => {
      globalThis.__e2eThrowPause = true;
      const el = globalThis.__e2eAudio;
      if (el) {
        el.currentTime = Number(el.duration) || 1;
        el.dispatchEvent(new Event('timeupdate'));
      }
    });
    await page.waitForTimeout(400);
    await page.getByLabel('Stopp').click();
    recordStep('media-range-timeupdate-catch', 'ok');

    await page.evaluate(() => { globalThis.__e2eThrowPause = true; });
    await page.getByLabel('Stopp').click();
    await page.waitForTimeout(200);
    recordStep('media-release-pause-catch', 'ok');

    await playCandidate.click();
    await page.waitForTimeout(400);
    await page.getByLabel('Pause').click();
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.locator('body').click({position: {x: 5, y: 5}});
    await page.evaluate(() => { globalThis.__e2eRejectPlayValue = 'E2E_RESUME_NON_ERROR'; });
    await page.keyboard.press('Space');
    await page.locator('.toast--error').filter({
      hasText: 'Resume fehlgeschlagen',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.evaluate(() => { globalThis.__e2eRejectPlayValue = null; });
    await page.getByLabel('Stopp').click();
    recordStep('media-resume-reject-fallback', 'ok');

    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (!el) return;
      globalThis.__e2eOwnCurrentTimeDesc = Object.getOwnPropertyDescriptor(el, 'currentTime');
      Object.defineProperty(el, 'currentTime', {
        configurable: true,
        get() { return 0; },
        set() { throw new Error('E2E_CURRENTTIME_THROW'); },
      });
    });
    await page.getByTestId('play').click();
    await page.waitForTimeout(400);
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (el) el.dispatchEvent(new Event('loadedmetadata'));
    });
    await page.waitForTimeout(300);
    await page.getByLabel('Stopp').click();
    await page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (!el) return;
      const desc = globalThis.__e2eOwnCurrentTimeDesc;
      if (desc) Object.defineProperty(el, 'currentTime', desc);
      else delete el.currentTime;
    });
    recordStep('media-metadata-currenttime-catch', 'ok');

    await page.locator('.candidate-detail__actions')
      .getByRole('button', {name: 'Ablehnen', exact: true}).click();
    await page.waitForTimeout(300);
    assert.ok(await page.locator('.candidate-row.is-active').count() >= 1,
      'Keine aktive Variante nach CenterView-/Media-Block');
    recordStep('centerview-media-events', 'ok');

    // LoopPanel: Präfix, ungültiger Crossfade und Backdrop-Schließen.
    await page.locator('.app-header').getByRole('button', {name: 'Loop', exact: true}).click();
    const loopDialog = page.locator('.lp-dialog');
    await loopDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await loopDialog.getByLabel('Namenspräfix').fill('lp');
    await loopDialog.getByLabel('Namenspräfix').fill('');
    await loopDialog.getByLabel('Crossfade-Frames für Vorschlag').fill('1');
    await loopDialog.getByTestId('loop-propose').click();
    await loopDialog.locator('.inline-error').first().waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    const loopRender = loopDialog.getByTestId('loop-render');
    await loopDialog.getByLabel('Crossfade-Frames für Render').fill('0');
    const loopEndFrame = loopDialog.getByLabel('End-Frame (exklusiv)', {exact: true});
    const loopEndMax = Number(await loopEndFrame.getAttribute('max'));
    await loopEndFrame.fill(String(loopEndMax + 1));
    await waitFor(async () => await loopRender.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Loop-Render für Bounds-Guard aktiv',
    });
    await loopRender.click();
    await loopDialog.locator('.inline-error').filter({
      hasText: 'Start/Ende ungültig für diesen Track.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('looppanel-bounds-guard', 'ok');
    await loopEndFrame.fill(String(loopEndMax));
    await waitFor(async () => await loopRender.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Loop-Render gültig konfiguriert',
    });
    await ipcFault(app, {method: 'loop.render', kind: 'error', code: 'E2E_LOOP_RENDER'});
    await loopRender.click();
    await loopDialog.locator('.inline-error').filter({
      hasText: 'E2E_LOOP_RENDER',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('looppanel-render-error', 'ok');
    await page.locator('.lp-backdrop').click({position: {x: 5, y: 5}});
    await waitFor(async () => await page.locator('.lp-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Loop-Dialog per Backdrop geschlossen',
    });
    recordStep('looppanel-error-backdrop', 'ok');

    // Kandidat muss im Review-Panel aktiv markiert sein (echte Auswahl per Klick).
    const active = await page.locator('.candidate-row.is-active').count();
    assert.ok(active >= 1, 'Keine aktive Variante im Review-Panel');

    // Kontrollierte IPC-Fault-Injection: Fehlerhelfer, Pager und Naming-Apply-UI.
    await clearIpcFaults(app);
    const railFault = page.locator('.rr-panel');
    const railRefresh = railFault.getByRole('button', {name: 'Varianten aktualisieren', exact: true});
    await ipcFault(app, {method: 'candidates.list', kind: 'error', code: 'E2E_CANDIDATES_FAIL'});
    await ipcFault(app, {method: 'candidates.list', kind: 'error', code: 'E2E_CANDIDATES_FAIL'});
    await railRefresh.click();
    await railFault.locator('.inline-error').first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-store-rightrail-error', 'ok');
    await waitFor(async () => await railRefresh.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail-Refresh nach Fehler bereit',
    });
    await railRefresh.click();
    await waitFor(async () => await railFault.locator('.inline-error').count() === 0
      && await railRefresh.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail-Fehler zurückgesetzt',
    });
    await ipcFault(app, {method: 'candidates.list', kind: 'transform', total: 201, persistent: true});
    await railRefresh.click();
    const railNext = railFault.getByRole('button', {name: 'Nächste Seite', exact: true});
    await waitFor(async () => await railNext.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail nächste Seite',
    });
    await railNext.click();
    const railPrev = railFault.getByRole('button', {name: 'Vorherige Seite', exact: true});
    await waitFor(async () => await railPrev.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail vorherige Seite',
    });
    await railPrev.click();
    await waitFor(async () => await railRefresh.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail nach Pager bereit',
    });
    await waitFor(async () => await railNext.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail erneut nächste Seite aktiv',
    });
    await railNext.click();
    await waitFor(async () => await railPrev.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail Offset 200 aktiv',
    });
    await waitFor(async () => await railRefresh.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail für Offset-Korrektur bereit',
    });
    await clearIpcFaults(app);
    await railRefresh.click();
    await waitFor(async () => await railNext.isDisabled()
      && await railFault.locator('.rr-row').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail Offset-Korrektur auf erste Seite',
    });
    recordStep('ipc-rightrail-offset-correction', 'ok');
    recordStep('ipc-rightrail-pager', 'ok');
    await railFault.getByRole('tab', {name: 'Alle', exact: true}).click();
    await railFault.getByLabel('Varianten durchsuchen').fill('');
    await waitFor(async () => await railFault.locator('.rr-row').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail vor Filter-Hinweis geladen',
    });
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', value: {items: [], total: 5},
    });
    await railFault.getByRole('tab', {name: 'Mit Warnung', exact: true}).click();
    await railFault.locator('.empty__body').filter({
      hasText: 'Filter zurücksetzen',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-filter-empty-hint', 'ok');
    await clearIpcFaults(app);
    await railFault.getByRole('tab', {name: 'Alle', exact: true}).click();
    await waitFor(async () => await railFault.locator('.rr-row').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail nach Filter-Hinweis geladen',
    });
    const railClearMarks = railFault.locator('.rr-bulk__mark-actions button')
      .filter({hasText: 'Leeren'});
    if (await railClearMarks.isEnabled()) await railClearMarks.click();
    const localOnlyBase = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      return (Array.isArray(res?.items) ? res.items : [])
        .find((candidate) => candidate.decision !== 'rejected') ?? null;
    });
    assert.ok(localOnlyBase, 'Keine Basisvariante für lokal-only RightRail-Test');
    const localOnly = [0, 1].map((i) => ({
      ...localOnlyBase,
      candidate_id: `e2e-local-only-${i}`,
      name: `E2E_LOCAL_ONLY_${i}`,
      warnings: [],
      decision: 'unreviewed',
    }));
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', persistent: true,
      value: {items: localOnly, total: localOnly.length},
    });
    await railFault.getByRole('tab', {name: 'Mit Warnung', exact: true}).click();
    await waitFor(async () => await railFault.locator('.candidate-row').filter({
      hasText: 'E2E_LOCAL_ONLY_',
    }).count() === 2, {
      timeoutMs: INTERACTION_MS, label: 'lokal-only RightRail-Varianten sichtbar',
    });
    await waitFor(async () => await railFault.locator('.candidate-row__warn').count() === 0
      && await railFault.locator('.rr-warn-panel').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'lokal-only Varianten ohne Warnungen',
    });
    for (const row of await railFault.locator('.rr-row').filter({
      hasText: 'E2E_LOCAL_ONLY_',
    }).all()) {
      await row.locator('.rr-row__mark input[type="checkbox"]').check();
    }
    const localOnlySequence = railFault.locator('.rr-seqbtn').filter({hasText: 'Sequenz'});
    await waitFor(async () => await localOnlySequence.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'lokal-only Sequenz aktiv',
    });
    await localOnlySequence.click();
    await page.waitForTimeout(500);
    const localOnlyStop = page.getByLabel('Stopp');
    if (await localOnlyStop.isEnabled()) await localOnlyStop.click();
    recordStep('ipc-rightrail-local-only-sequence', 'ok');
    await clearIpcFaults(app);
    await railFault.getByRole('tab', {name: 'Alle', exact: true}).click();
    await waitFor(async () => await railFault.locator('.rr-row').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail nach lokal-only Test geladen',
    });
    if (await railClearMarks.isEnabled()) {
      await railClearMarks.click({timeout: 3000}).catch(() => {});
    }

    await railFault.getByRole('tab', {name: 'Alle', exact: true}).click();
    await railFault.getByLabel('Varianten durchsuchen').fill('');
    await waitFor(async () => await railFault.locator('.rr-action--neutral').count() > 0, {
      timeoutMs: HEAVY_MS, label: 'RightRail-Zeilen mit Zurückstellen',
    });
    const deferSample = railFault.locator('.rr-action--neutral').first();
    await deferSample.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await deferSample.click();
    await page.waitForTimeout(300);
    recordStep('ipc-rightrail-row-defer', 'ok');

    const markClear = railFault.locator('.rr-bulk__mark-actions button').filter({hasText: 'Leeren'});
    if (await markClear.isEnabled()) await markClear.click();
    await railFault.getByRole('tab', {name: 'Abgelehnt', exact: true}).click();
    const rejectedRows = railFault.locator('.rr-row');
    await waitFor(async () => await rejectedRows.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'abgelehnte RightRail-Zeilen vorhanden',
    });
    const railSequence = railFault.locator('.rr-seqbtn').filter({hasText: 'Sequenz'});
    await waitFor(async () => await railSequence.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sequenz bei abgelehntem Filter aktiv',
    });
    await railSequence.click();
    await page.locator('.toast').filter({
      hasText: 'Keine abspielbaren Varianten in der aktuellen Auswahl.',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-sequence-empty', 'ok');
    await railFault.getByRole('tab', {name: 'Alle', exact: true}).click();
    await railFault.getByLabel('Varianten durchsuchen').fill('');
    if (await markClear.isEnabled()) await markClear.click();
    await waitFor(async () => await railSequence.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sequenz bei voller Liste aktiv',
    });
    await ipcFault(app, {
      method: 'candidates.list', kind: 'error', code: 'E2E_SEQUENCE_FAIL', persistent: true,
    });
    await railSequence.click();
    await page.locator('.toast--error').filter({
      hasText: 'E2E_SEQUENCE_FAIL',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    recordStep('ipc-rightrail-sequence-error', 'ok');

    const markAllButton = railFault.locator('.rr-bulk__mark-actions button')
      .filter({hasText: 'Alle gefilterten'});
    await waitFor(async () => await markAllButton.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Alle-gefilterten Markieren aktiv',
    });
    await ipcFault(app, {
      method: 'candidates.list', kind: 'error', code: 'E2E_MARK_ALL_FAIL', persistent: true,
    });
    await markAllButton.click();
    await railFault.locator('.rr-bulk .inline-error').filter({
      hasText: 'E2E_MARK_ALL_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    recordStep('ipc-rightrail-mark-all-error', 'ok');

    const bulkRow = railFault.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    await bulkRow.locator('.rr-row__mark input[type="checkbox"]').check();
    const bulkReject = railFault.locator('.rr-bulk__buttons button')
      .filter({hasText: /^Ablehnen \(/});
    await waitFor(async () => await bulkReject.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sammelablehnung nach Markierung',
    });
    await bulkReject.click();
    await railFault.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {method: 'review.bulk', kind: 'error', code: 'E2E_BULK_FAIL'});
    await railFault.getByTestId('rr-bulk-confirm').click();
    await railFault.locator('.rr-bulk .inline-error').filter({
      hasText: 'E2E_BULK_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-bulk-error', 'ok');
    await waitFor(async () => await railFault.getByTestId('rr-bulk-confirm').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sammelbestätigung nach Fehler bereit',
    });
    await railFault.getByTestId('rr-bulk-confirm').click();
    const railUndo = railFault.getByTestId('rr-undo');
    await railUndo.waitFor({state: 'visible', timeout: HEAVY_MS});
    await ipcFault(app, {method: 'review.undo', kind: 'error', code: 'E2E_UNDO_FAIL'});
    await railUndo.click();
    await railFault.locator('.rr-undo-fail').first().waitFor({
      state: 'visible', timeout: HEAVY_MS,
    });
    recordStep('ipc-rightrail-undo-error', 'ok');
    const conflictRow = railFault.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const conflictMark = conflictRow.locator('.rr-row__mark input[type="checkbox"]');
    if (!(await conflictMark.isChecked())) await conflictMark.check();
    await waitFor(async () => await bulkReject.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sammelablehnung für Konflikt bereit',
    });
    await bulkReject.click();
    await railFault.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await patchPlatformThrow(page, 'crypto', 'string');
    await railFault.getByTestId('rr-bulk-confirm').click();
    await railFault.locator('.rr-bulk .inline-error').filter({
      hasText: 'Unbekannter Fehler',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await restorePlatform(page, 'crypto');
    recordStep('rightrail-bulk-nonerror-fallback', 'ok');
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response',
      value: {
        action_id: null,
        results: [{status: 'conflict', code: 'E2E_BULK_CONFLICT'}],
        counts: {applied: 0, skipped: 0, conflict: 1, total: 1},
        applied_ids: [],
      },
    });
    await railFault.getByTestId('rr-bulk-confirm').click();
    await railFault.locator('.rr-bulk .inline-error').filter({
      hasText: 'Konflikte: E2E_BULK_CONFLICT',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.locator('.toast--error').filter({
      hasText: 'nicht übernommen',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-bulk-conflict', 'ok');

    const unknownUndoRow = railFault.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const unknownUndoMark = unknownUndoRow.locator('.rr-row__mark input[type="checkbox"]');
    if (!(await unknownUndoMark.isChecked())) await unknownUndoMark.check();
    await waitFor(async () => await bulkReject.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sammelablehnung für Undo-Unbekannt bereit',
    });
    await bulkReject.click();
    await railFault.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response',
      value: {
        action_id: 'E2E-UNKNOWN-ACTION',
        results: [{candidate_id: 'unknown-candidate', status: 'applied'}],
        counts: {applied: 1, skipped: 0, conflict: 0, total: 1},
        applied_ids: [{candidate_id: 'unknown-candidate'}],
      },
    });
    await railFault.getByTestId('rr-bulk-confirm').click();
    await railUndo.waitFor({state: 'visible', timeout: HEAVY_MS});
    await railUndo.click();
    await railFault.locator('.rr-undo-fail').filter({
      hasText: 'UNKNOWN_CANDIDATE',
    }).waitFor({state: 'visible', timeout: HEAVY_MS});
    recordStep('ipc-rightrail-undo-unknown', 'ok');

    const noIdUndoRow = railFault.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const noIdUndoMark = noIdUndoRow.locator('.rr-row__mark input[type="checkbox"]');
    if (!(await noIdUndoMark.isChecked())) await noIdUndoMark.check();
    await waitFor(async () => await bulkReject.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sammelablehnung für Undo ohne Kandidaten-ID bereit',
    });
    await bulkReject.click();
    await railFault.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response',
      value: {
        action_id: 'E2E-NO-ID-ACTION',
        results: [],
        counts: {applied: 1, skipped: 0, conflict: 0, total: 1},
        applied_ids: [{}],
      },
    });
    await railFault.getByTestId('rr-bulk-confirm').click();
    await railUndo.waitFor({state: 'visible', timeout: HEAVY_MS});
    await railUndo.click();
    await page.locator('.toast').filter({
      hasText: 'Rückgängig: 0 übernommen',
    }).last().waitFor({state: 'visible', timeout: HEAVY_MS});
    recordStep('ipc-rightrail-undo-missing-id', 'ok');

    const badIdUndoRow = railFault.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const badIdUndoMark = badIdUndoRow.locator('.rr-row__mark input[type="checkbox"]');
    if (!(await badIdUndoMark.isChecked())) await badIdUndoMark.check();
    await waitFor(async () => await bulkReject.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Sammelablehnung für Undo mit ungültiger ID bereit',
    });
    await bulkReject.click();
    await railFault.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response',
      value: {
        action_id: 'E2E-BAD-ID-ACTION',
        results: [],
        counts: {applied: 1, skipped: 0, conflict: 0, total: 1},
        applied_ids: [{candidate_id: 4242}],
      },
    });
    await railFault.getByTestId('rr-bulk-confirm').click();
    const badIdUndo = railFault.getByTestId('rr-undo');
    await badIdUndo.waitFor({state: 'visible', timeout: HEAVY_MS});
    await badIdUndo.click();
    await railFault.locator('.rr-bulk .inline-error').waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-undo-bad-candidate-id', 'ok');

    await ipcFault(app, {method: 'review.set', kind: 'error', code: 'E2E_RR_ACTION_FAIL'});
    await railFault.locator('.rr-action--bad').first().click();
    await page.locator('.toast--error').filter({
      hasText: 'E2E_RR_ACTION_FAIL',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    recordStep('ipc-rightrail-action-error', 'ok');

    const chunkBase = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      return (Array.isArray(res?.items) ? res.items : [])
        .find((candidate) => candidate.decision !== 'rejected') ?? null;
    });
    assert.ok(chunkBase, 'Keine Basisvariante für Bulk-Mehrchunk-Test');
    const chunkCandidates = Array.from({length: 201}, (_, i) => ({
      ...chunkBase,
      candidate_id: `e2e-chunk-${i}`,
      name: `E2E_CHUNK_${i}`,
      warnings: [],
      decision: 'unreviewed',
    }));
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', persistent: true,
      value: {items: chunkCandidates, total: chunkCandidates.length},
    });
    await railFault.getByRole('tab', {name: 'Mit Warnung', exact: true}).click();
    await waitFor(async () => await railFault.locator('.rr-row')
      .filter({hasText: 'E2E_CHUNK_'}).count() === 201, {
      timeoutMs: HEAVY_MS, label: 'Bulk-Mehrchunk Kandidaten geladen',
    });
    const markAllChunk = railFault.locator('.rr-bulk__mark-actions button')
      .filter({hasText: 'Alle gefilterten'});
    await waitFor(async () => await markAllChunk.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Alle 201 Chunk-Kandidaten markierbar',
    });
    await markAllChunk.click();
    const bulkRejectChunk = railFault.locator('.rr-bulk__buttons button')
      .filter({hasText: /^Ablehnen \(/});
    await waitFor(async () => await bulkRejectChunk.isEnabled()
      && /\(201\)/.test(await bulkRejectChunk.innerText()), {
      timeoutMs: HEAVY_MS, label: 'Bulk-Ablehnung mit 201 Markierungen aktiv',
    });
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response',
      value: {
        action_id: 'e2e-bulk-chunk-1',
        counts: {applied: 200, skipped: 0, conflict: 0, total: 200},
        results: [],
        applied_ids: [{candidate_id: chunkCandidates[0].candidate_id}],
      },
    });
    await ipcFault(app, {
      method: 'review.bulk', kind: 'error', code: 'E2E_BULK_CHUNK2_FAIL',
    });
    await bulkRejectChunk.click();
    const chunkConfirm = railFault.getByTestId('rr-bulk-confirm');
    await chunkConfirm.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await waitFor(async () => await chunkConfirm.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Bulk-Mehrchunk Bestätigung aktiv',
    });
    await chunkConfirm.click();
    await railFault.locator('.rr-bulk .inline-error').filter({
      hasText: 'E2E_BULK_CHUNK2_FAIL',
    }).waitFor({state: 'visible', timeout: HEAVY_MS});
    recordStep('ipc-rightrail-bulk-chunk-catch', 'ok');
    const clearChunkMarks = railFault.locator('.rr-bulk__mark-actions button')
      .filter({hasText: 'Leeren'});
    if (await clearChunkMarks.isEnabled()) await clearChunkMarks.click();
    await clearIpcFaults(app);
    await railFault.getByRole('tab', {name: 'Alle', exact: true}).click();
    await waitFor(async () => await railFault.locator('.rr-row').count() > 0, {
      timeoutMs: HEAVY_MS, label: 'RightRail nach Bulk-Mehrchunk-Test geladen',
    });

    await page.waitForTimeout(600);
    await ipcFault(app, {method: 'candidates.list', kind: 'response', value: {}});
    await railFault.locator('button[aria-label="Varianten aktualisieren"]').click();
    await waitFor(async () => await railFault.locator('.rr-row').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail nach malformed Listenantwort leer',
    });
    recordStep('ipc-rightrail-malformed-list-response', 'ok');
    await clearIpcFaults(app);
    await railFault.locator('button[aria-label="Varianten aktualisieren"]').click();
    await waitFor(async () => await railFault.locator('.rr-row').count() > 0, {
      timeoutMs: HEAVY_MS, label: 'RightRail nach malformed Listenantwort wiederhergestellt',
    });

    const bulkShapeReject = railFault.locator('.rr-bulk__buttons')
      .getByRole('button', {name: /Ablehnen \(\d+\)/});
    const shapeBulkRow = railFault.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const shapeBulkMark = shapeBulkRow.locator('.rr-row__mark input[type="checkbox"]');
    if (!(await shapeBulkMark.isChecked())) await shapeBulkMark.check();
    await waitFor(async () => await bulkShapeReject.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Bulk für malformed Antwort bereit',
    });
    await bulkShapeReject.click();
    await railFault.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {method: 'review.bulk', kind: 'response', value: {}});
    await railFault.getByTestId('rr-bulk-confirm').click();
    await page.locator('.toast').filter({hasText: 'Sammelbewertung: 0 übernommen'}).last()
      .waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-bulk-malformed-response', 'ok');
    await clearIpcFaults(app);
    if (!(await shapeBulkMark.isChecked())) await shapeBulkMark.check();
    await waitFor(async () => await bulkShapeReject.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Bulk für Skip/Konflikt-Zusammenfassung bereit',
    });
    await bulkShapeReject.click();
    await railFault.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response',
      value: {
        action_id: 'E2E-SKIP-CONFLICT',
        results: [],
        counts: {applied: 1, skipped: 1, conflict: 1, total: 3},
        applied_ids: [],
      },
    });
    await railFault.getByTestId('rr-bulk-confirm').click();
    await page.locator('.toast').filter({hasText: '1 übersprungen'})
      .filter({hasText: '1 Konflikt(e)'}).last()
      .waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-bulk-skip-conflict-summary', 'ok');
    await clearIpcFaults(app);

    await page.getByTestId('batch-trigger').click();
    const batchFaultDialog = page.locator('.bt-dialog');
    await batchFaultDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    if (await batchFaultDialog.locator('.bt-summary').count()) {
      await batchFaultDialog.locator('button[aria-label="Abschlussmeldung schließen"]').click();
    }
    await ipcFault(app, {method: 'batch.list', kind: 'error', code: 'E2E_BATCH_FAIL'});
    await batchFaultDialog.locator('.bt-history-head button').click();
    await batchFaultDialog.locator('.inline-error').first().waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    recordStep('ipc-batch-error', 'ok');
    await ipcFault(app, {method: 'batch.list', kind: 'transform', total: 51, persistent: true});
    await batchFaultDialog.locator('.bt-history-head button').click();
    const historyPager = batchFaultDialog.locator(
      '.bt-tracks__nav[aria-label="Stapelverlauf-Seiten"]');
    await historyPager.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await historyPager.getByRole('button', {name: 'Weiter', exact: true}).click();
    const historyBack = historyPager.getByRole('button', {name: 'Zurück', exact: true});
    await waitFor(async () => await historyBack.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batchverlauf zurück',
    });
    await historyBack.click();
    await clearIpcFaults(app);
    await batchFaultDialog.locator('.bt-history-head button').click();
    await batchFaultDialog.locator('.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]')
      .first().check();
    await waitFor(async () => await batchFaultDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Start für Create-Fehler bereit',
    });
    await ipcFault(app, {method: 'batch.create', kind: 'error', code: 'E2E_BATCH_CREATE_FAIL'});
    await batchFaultDialog.getByTestId('batch-start').click();
    await batchFaultDialog.locator('.inline-error').filter({
      hasText: 'E2E_BATCH_CREATE_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-batch-create-error', 'ok');
    await ipcFault(app, {method: 'batch.status', kind: 'error', code: 'E2E_BATCH_STATUS_FAIL'});
    await batchFaultDialog.locator('.bt-history__row').first().click();
    await batchFaultDialog.locator('.inline-error').filter({
      hasText: 'E2E_BATCH_STATUS_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-batch-status-error', 'ok');
    const completedHistory = batchFaultDialog.locator('.bt-history__row').filter({
      hasText: 'Abgeschlossen',
    }).first();
    if (await completedHistory.count()) {
      await completedHistory.click();
      await batchFaultDialog.locator('.bt-summary').waitFor({
        state: 'visible', timeout: INTERACTION_MS,
      });
      await batchFaultDialog.locator('button[aria-label="Abschlussmeldung schließen"]').click();
    }
    const batchMockStates = [
      'draft', 'queued', 'running', 'paused', 'pausing', 'cancelling',
      'completed', 'completed_with_issues', 'cancelled', 'interrupted', 'bogus',
    ];
    await ipcFault(app, {
      method: 'batch.list', kind: 'response',
      value: {
        batches: batchMockStates.map((state, i) => ({
          batch_id: `e2e-batch-state-${i}`, state, total: 1, succeeded: 1, failed: 0,
        })),
        total: batchMockStates.length,
      },
    });
    await batchFaultDialog.locator('.bt-history-head button').click();
    await batchFaultDialog.locator('.bt-history__row').filter({
      hasText: 'Unbekannt',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await batchFaultDialog.locator('.bt-history__row').filter({
      hasText: 'Wird pausiert',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-batch-state-labels', 'ok');
    await clearIpcFaults(app);
    await batchFaultDialog.locator('.bt-history-head button').click();
    await waitFor(async () => await batchFaultDialog.locator('.bt-history__row').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchverlauf wieder geladen',
    });
    const batchMockItems = [
      {assignment_id: 'unknown-queued', state: 'queued', error_code: null,
        candidate_ids: [], candidate_count: 0},
      {assignment_id: 'unknown-running', state: 'running', error_code: null,
        candidate_ids: [], candidate_count: 0},
      {assignment_id: 'unknown-ok', state: 'succeeded', error_code: null,
        candidate_ids: ['candidate-1'], candidate_count: 1},
      {assignment_id: 'unknown-failed', state: 'failed', error_code: 'E2E_ITEM_FAIL',
        candidate_ids: [], candidate_count: 0},
      {assignment_id: 'unknown-failed-null', state: 'failed', error_code: null,
        candidate_ids: [], candidate_count: 0},
      {assignment_id: 'unknown-cancelled', state: 'cancelled', error_code: null,
        candidate_ids: [], candidate_count: 0},
      {assignment_id: 'unknown-interrupted', state: 'interrupted', error_code: null,
        candidate_ids: [], candidate_count: 0},
      {assignment_id: 'unknown-unknown', state: 'bogus', error_code: null,
        candidate_ids: [], candidate_count: 0},
      {assignment_id: 'unknown-no-events', state: 'failed', error_code: 'NO_EVENTS',
        candidate_ids: [], candidate_count: 0},
    ];
    await ipcFault(app, {
      method: 'batch.status', kind: 'response',
      value: {
        batch_id: 'e2e-mock-status', state: 'completed_with_issues', total: 9,
        succeeded: 1, failed: 3, items: batchMockItems,
      },
    });
    await batchFaultDialog.locator('.bt-history__row').first().click();
    await batchFaultDialog.locator('.bt-summary').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await batchFaultDialog.locator('button[aria-label="Abschlussmeldung schließen"]').click();
    await batchFaultDialog.locator('.bt-errors').filter({
      hasText: 'Fehler im Stapel',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await batchFaultDialog.locator('.bt-item__state').filter({
      hasText: 'Unterbrochen',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await batchFaultDialog.locator('.bt-item__state').filter({
      hasText: '—',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-batch-status-items', 'ok');
    await ipcFault(app, {
      method: 'batch.status', kind: 'response',
      value: {
        batch_id: 'e2e-mock-status-no-failed', state: 'completed', total: 1,
        succeeded: 1, failed: 0, items: [],
      },
    });
    await batchFaultDialog.locator('.bt-history__row').first().click();
    await batchFaultDialog.locator('.bt-summary').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await waitFor(async () => await batchFaultDialog.locator('.bt-errors').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchstatus ohne Fehlerliste',
    });
    recordStep('ipc-batch-status-no-failed', 'ok');
    await clearIpcFaults(app);
    await batchFaultDialog.locator('button[aria-label="Abschlussmeldung schließen"]').click();
    await page.locator('.bt-backdrop').click({position: {x: 5, y: 5}});
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Fault-Phase per Backdrop geschlossen',
    });
    recordStep('ipc-batch-backdrop-close', 'ok');
    recordStep('ipc-batch-pager', 'ok');

    await ipcFault(app, {method: 'tracks.list', kind: 'error', code: 'E2E_BATCH_TRACKS_FAIL'});
    await page.getByTestId('batch-trigger').click();
    const batchTracksFault = page.locator('.bt-dialog');
    await batchTracksFault.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await batchTracksFault.locator('.inline-error').filter({
      hasText: 'E2E_BATCH_TRACKS_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-batch-tracks-error', 'ok');
    await clearIpcFaults(app);
    await batchTracksFault.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Tracks-Fehler geschlossen',
    });
    await ipcFault(app, {method: 'tracks.list', kind: 'transform', total: 17});
    await page.getByTestId('batch-trigger').click();
    const batchTracksTotal = page.locator('.bt-dialog');
    await batchTracksTotal.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await waitFor(async () => await batchTracksTotal.locator(
      '.bt-list .bt-row:not(.bt-row--head)').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Tracks mit Total geladen',
    });
    await clearIpcFaults(app);
    await batchTracksTotal.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Tracks-Total geschlossen',
    });
    recordStep('ipc-batch-tracks-total', 'ok');

    await page.getByTestId('batch-trigger').click();
    const batchPollDialog = page.locator('.bt-dialog');
    await batchPollDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchPollTrack = batchPollDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchPollTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Poll Quelle geladen',
    });
    await batchPollTrack.check();
    const batchPollStart = batchPollDialog.getByTestId('batch-start');
    await waitFor(async () => await batchPollStart.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Poll Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-poll-batch', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-poll-batch', state: 'running'},
    });
    await ipcFault(app, {
      method: 'candidates.list', kind: 'error', code: 'E2E_RR_CANDIDATES_STATE',
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-poll-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchPollStart.click();
    await page.locator('.rr-panel .inline-error').filter({
      hasText: 'E2E_RR_CANDIDATES_STATE',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-rightrail-store-candidates-error', 'ok');
    await batchPollDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    await page.waitForTimeout(400);
    await clearIpcFaults(app);
    await ipcFault(app, {method: 'batch.status', kind: 'error', code: 'E2E_BATCH_POLL_FAIL'});
    await batchPollDialog.locator('.inline-error').filter({
      hasText: 'E2E_BATCH_POLL_FAIL',
    }).waitFor({state: 'visible', timeout: HEAVY_MS});
    recordStep('ipc-batch-poll-error', 'ok');
    await clearIpcFaults(app);
    await batchPollDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Poll-Fehler geschlossen',
    });
    const railRecoverAfterBatch = page.locator('.rr-panel')
      .getByRole('button', {name: 'Varianten aktualisieren', exact: true});
    await railRecoverAfterBatch.click();
    await waitFor(async () => await page.locator('.rr-panel .inline-error').filter({
      hasText: 'E2E_RR_CANDIDATES_STATE',
    }).count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'RightRail-Kandidatenfehler nach Batch zurückgesetzt',
    });

    await page.getByTestId('batch-trigger').click();
    const batchMismatchDialog = page.locator('.bt-dialog');
    await batchMismatchDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchMismatchTrack = batchMismatchDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchMismatchTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Mismatch Quelle geladen',
    });
    await batchMismatchTrack.check();
    const batchMismatchStart = batchMismatchDialog.getByTestId('batch-start');
    await waitFor(async () => await batchMismatchStart.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Mismatch Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-mismatch-batch', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-mismatch-batch', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-other-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchMismatchStart.click();
    await batchMismatchDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.waitForTimeout(300);
    recordStep('ipc-batch-status-id-mismatch', 'ok');
    await clearIpcFaults(app);
    await batchMismatchDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach ID-Mismatch geschlossen',
    });

    await page.getByTestId('batch-trigger').click();
    const batchUnmountDialog = page.locator('.bt-dialog');
    await batchUnmountDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchUnmountTrack = batchUnmountDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchUnmountTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Unmount Quelle geladen',
    });
    await batchUnmountTrack.check();
    await waitFor(async () => await batchUnmountDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Unmount Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-unmount-batch', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-unmount-batch', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-unmount-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchUnmountDialog.getByTestId('batch-start').click();
    await batchUnmountDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    await page.waitForTimeout(300);
    await batchUnmountDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog mit laufendem Timer geschlossen',
    });
    await clearIpcFaults(app);
    recordStep('ipc-batch-unmount-timer', 'ok');

    const openBatchForPollClose = async (suffix) => {
      await page.getByTestId('batch-trigger').click();
      const dlg = page.locator('.bt-dialog');
      await dlg.waitFor({state: 'visible', timeout: INTERACTION_MS});
      const track = dlg.locator('.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
      await waitFor(async () => await track.count() > 0, {
        timeoutMs: INTERACTION_MS, label: `Batch-Quelle für ${suffix}`,
      });
      await track.check();
      const startBtn = dlg.getByTestId('batch-start');
      await waitFor(async () => await startBtn.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: `Batch-Start für ${suffix}`,
      });
      return {dlg, startBtn};
    };
    {
      const {dlg, startBtn} = await openBatchForPollClose('Generation-Erfolg');
      await ipcFault(app, {
        method: 'batch.create', kind: 'response',
        value: {batch_id: 'e2e-gen-batch', state: 'draft'},
      });
      await ipcFault(app, {
        method: 'batch.start', kind: 'response',
        value: {batch_id: 'e2e-gen-batch', state: 'running'},
      });
      await ipcFault(app, {
        method: 'batch.status', kind: 'response',
        value: {batch_id: 'e2e-gen-batch', state: 'running', total: 1, succeeded: 0, failed: 0, items: []},
      });
      await ipcFault(app, {
        method: 'batch.status', kind: 'response', delayMs: 800,
        value: {batch_id: 'e2e-gen-batch', state: 'running', total: 1, succeeded: 0, failed: 0, items: []},
      });
      await startBtn.click();
      await waitFor(async () => await dlg.locator('.bt-status .bt-state').filter({
        hasText: 'Läuft',
      }).count() > 0, {timeoutMs: INTERACTION_MS, label: 'Poll-Generation Läuft sichtbar'});
      await page.waitForTimeout(150);
      await dlg.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
      await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Dialog für Poll-Generation geschlossen',
      });
      await page.waitForTimeout(1000);
      recordStep('ipc-batch-poll-generation-mismatch', 'ok');
    }
    {
      const {dlg, startBtn} = await openBatchForPollClose('Generation-Fehler');
      await ipcFault(app, {
        method: 'batch.create', kind: 'response',
        value: {batch_id: 'e2e-gen-fail-batch', state: 'draft'},
      });
      await ipcFault(app, {
        method: 'batch.start', kind: 'response',
        value: {batch_id: 'e2e-gen-fail-batch', state: 'running'},
      });
      await ipcFault(app, {
        method: 'batch.status', kind: 'response',
        value: {batch_id: 'e2e-gen-fail-batch', state: 'running', total: 1, succeeded: 0, failed: 0, items: []},
      });
      await ipcFault(app, {
        method: 'batch.status', kind: 'error', delayMs: 800, code: 'E2E_POLL_GEN_FAIL',
      });
      await startBtn.click();
      await waitFor(async () => await dlg.locator('.bt-status .bt-state').filter({
        hasText: 'Läuft',
      }).count() > 0, {timeoutMs: INTERACTION_MS, label: 'Poll-Generation-Fehler Läuft sichtbar'});
      await page.waitForTimeout(150);
      await dlg.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
      await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Dialog für Poll-Generation-Fehler geschlossen',
      });
      await page.waitForTimeout(1000);
      recordStep('ipc-batch-poll-generation-error-mismatch', 'ok');
    }

    const manyTracks = await page.evaluate(async () => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const base = (Array.isArray(res?.items) ? res.items : [])[0];
      if (!base) return [];
      return Array.from({length: 501}, (_, i) => ({
        ...base,
        assignment_id: `e2e-many-${i}`,
        artifact_id: `e2e-many-artifact-${i}`,
        basename: `e2e-many-${i}.wav`,
      }));
    });
    assert.equal(manyTracks.length, 501, '501 Mock-Quellen nicht erzeugt');
    await ipcFault(app, {
      method: 'tracks.list', kind: 'response',
      value: {items: manyTracks, total: 501},
    });
    await page.getByTestId('batch-trigger').click();
    const batchManyDialog = page.locator('.bt-dialog');
    await batchManyDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const selectAllMany = batchManyDialog.getByRole('button', {
      name: 'Alle auswählen', exact: true,
    });
    await waitFor(async () => ((await selectAllMany.getAttribute('title')) || '')
      .includes('Nur 500 Quellen pro Stapel'), {
      timeoutMs: HEAVY_MS, label: 'Batch-Titel bei >500 Quellen',
    });
    recordStep('ipc-batch-too-many-tracks', 'ok');
    await clearIpcFaults(app);
    await batchManyDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach >500 Quellen geschlossen',
    });

    const maxTracks = manyTracks.slice(0, 500);
    await ipcFault(app, {
      method: 'tracks.list', kind: 'response',
      value: {items: maxTracks, total: 500},
    });
    await page.getByTestId('batch-trigger').click();
    const batchMaxDialog = page.locator('.bt-dialog');
    await batchMaxDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const selectAllMax = batchMaxDialog.getByRole('button', {
      name: 'Alle auswählen', exact: true,
    });
    await waitFor(async () => await selectAllMax.isEnabled(), {
      timeoutMs: HEAVY_MS, label: 'Alle auswählen bei genau 500 Quellen aktiv',
    });
    await selectAllMax.click();
    await waitFor(async () => (await batchMaxDialog.locator('.bt-tracks__head strong')
      .innerText()).trim() === '500', {
      timeoutMs: HEAVY_MS, label: '500 Quellen ausgewählt',
    });
    await selectAllMax.click();
    await page.waitForTimeout(100);
    recordStep('ipc-batch-max-create-limit', 'ok');
    const overMaxTracks = [
      {...manyTracks[0], assignment_id: 'e2e-over-max-500',
        artifact_id: 'e2e-over-max-500-artifact', basename: 'e2e-over-max-500.wav'},
      ...maxTracks,
    ];
    await ipcFault(app, {
      method: 'tracks.list', kind: 'response',
      value: {items: overMaxTracks, total: overMaxTracks.length},
    });
    await batchMaxDialog.locator('.bt-tracks__nav button').filter({hasText: 'Neu laden'}).click();
    await waitFor(async () => await batchMaxDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head)').first().locator('.bt-row__name')
      .filter({hasText: 'e2e-over-max-500.wav'}).count() === 1, {
      timeoutMs: HEAVY_MS, label: 'Zusätzliche Quelle nach Batch-Neuladen',
    });
    const overLimitCheckbox = batchMaxDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head)').first().locator('input[type="checkbox"]');
    assert.equal(await overLimitCheckbox.isDisabled(), true,
      'Zusätzliche Quelle muss bei 500 Markierungen gesperrt sein');
    await invokeReactOnChange(overLimitCheckbox, true, 'Quelle 501 trotz Limit auswählen');
    await page.waitForTimeout(100);
    assert.equal((await batchMaxDialog.locator('.bt-tracks__head strong').innerText()).trim(), '500',
      'Auswahl darf über 500 nicht wachsen');
    recordStep('ipc-batch-toggle-over-limit', 'ok');
    await batchMaxDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Max-500 geschlossen',
    });

    const overLimitBase = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      return (Array.isArray(res?.items) ? res.items : [])
        .find((candidate) => candidate.decision === 'accepted')
        ?? (Array.isArray(res?.items) ? res.items : [])[0] ?? null;
    });
    assert.ok(overLimitBase, 'Keine Basisvariante für Export-Überlimit');
    const overLimitCandidates = Array.from({length: 501}, (_, i) => ({
      ...overLimitBase,
      candidate_id: `e2e-overlimit-${i}`,
      name: `E2E_OVERLIMIT_${i}`,
      decision: 'accepted',
    }));
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', persistent: true,
      value: {items: overLimitCandidates, total: overLimitCandidates.length},
    });
    await page.getByTestId('batch-trigger').click();
    const batchOverLimitDialog = page.locator('.bt-dialog');
    await batchOverLimitDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchOverLimitTrack = batchOverLimitDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchOverLimitTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Überlimit Quelle geladen',
    });
    await batchOverLimitTrack.check();
    await waitFor(async () => await batchOverLimitDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Überlimit Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-overlimit-batch', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-overlimit-batch', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-overlimit-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchOverLimitDialog.getByTestId('batch-start').click();
    await batchOverLimitDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    await batchOverLimitDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog für Export-Überlimit geschlossen',
    });
    await page.getByTestId('export').click();
    const exportOverLimit = page.locator('.modal');
    await exportOverLimit.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const overLimitTarget = join(runRoot, 'export-overlimit');
    mkdirSync(overLimitTarget, {recursive: true});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: overLimitTarget});
    await exportOverLimit.getByRole('button', {name: 'Ziel wählen', exact: true}).click();
    await waitFor(async () => {
      const txt = await exportOverLimit.locator('.field__path').first().innerText();
      return txt && !/Noch nicht gewählt/i.test(txt);
    }, {timeoutMs: INTERACTION_MS, label: 'Export-Überlimit-Ziel gewählt'});
    await exportOverLimit.locator('.inline-warn').filter({
      hasText: 'höchstens 500',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await waitFor(async () => (await exportOverLimit.locator('.export-summary').innerText())
      .includes('501'), {
      timeoutMs: INTERACTION_MS, label: 'Export-Überlimit 501 Varianten',
    });
    const overLimitPreview = exportOverLimit.getByRole('button', {name: 'Vorschau', exact: true});
    await waitFor(async () => await overLimitPreview.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Export-Vorschau bei Überlimit deaktiviert',
    });
    await invokeReactOnClick(overLimitPreview, 'Export-Vorschau bei Überlimit');
    await exportOverLimit.locator('.inline-error').filter({
      hasText: 'Zu viele akzeptierte Varianten (501)',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-export-overlimit-guard', 'ok');
    await clearIpcFaults(app);
    await page.keyboard.press('Escape');
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Export-Überlimit-Dialog geschlossen',
    });

    await page.getByTestId('batch-trigger').click();
    const batchRestoreDialog = page.locator('.bt-dialog');
    await batchRestoreDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchRestoreTrack = batchRestoreDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchRestoreTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Wiederherstellung Quelle geladen',
    });
    await batchRestoreTrack.check();
    await waitFor(async () => await batchRestoreDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Wiederherstellung Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-restore-batch', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-restore-batch', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-restore-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchRestoreDialog.getByTestId('batch-start').click();
    await batchRestoreDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    recordStep('ipc-export-overlimit-candidates-restored', 'ok');
    await batchRestoreDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Wiederherstellung geschlossen',
    });
    await clearIpcFaults(app);

    const pagingBase = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      return (Array.isArray(res?.items) ? res.items : [])
        .find((candidate) => candidate.decision !== 'rejected')
        ?? (Array.isArray(res?.items) ? res.items : [])[0] ?? null;
    });
    assert.ok(pagingBase, 'Keine Basisvariante für Paging-Offset');
    const pagingCandidates = Array.from({length: 200}, (_, i) => ({
      ...pagingBase,
      candidate_id: `e2e-paging-${i}`,
      name: `E2E_PAGING_${i}`,
      warnings: [],
      decision: 'accepted',
    }));
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', persistent: true,
      value: {items: pagingCandidates, total: 201},
    });
    await page.getByTestId('batch-trigger').click();
    const batchPagingDialog = page.locator('.bt-dialog');
    await batchPagingDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchPagingTrack = batchPagingDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchPagingTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Paging Quelle geladen',
    });
    await batchPagingTrack.check();
    await waitFor(async () => await batchPagingDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Paging Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-paging-batch', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-paging-batch', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-paging-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchPagingDialog.getByTestId('batch-start').click();
    await batchPagingDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    await batchPagingDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog für Paging-Offset geschlossen',
    });
    const pagingRow = page.locator('.rr-row').filter({hasText: 'E2E_PAGING_0'}).first();
    await pagingRow.waitFor({state: 'visible', timeout: HEAVY_MS});
    await pagingRow.locator('.candidate-row__name').click();
    await waitFor(async () => (await page.locator('.candidate-detail__name strong').innerText())
      .trim() === 'E2E_PAGING_0', {
      timeoutMs: INTERACTION_MS, label: 'Paging-Kandidat ohne Warnungen ausgewählt',
    });
    await waitFor(async () => await page.locator('.candidate-detail .warnbox').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'CenterView ohne Warnungsbox',
    });
    recordStep('ipc-paging-offset-no-warning', 'ok');
    await clearIpcFaults(app);

    await page.getByTestId('batch-trigger').click();
    const batchPagingRestoreDialog = page.locator('.bt-dialog');
    await batchPagingRestoreDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchPagingRestoreTrack = batchPagingRestoreDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchPagingRestoreTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Paging-Wiederherstellung Quelle geladen',
    });
    await batchPagingRestoreTrack.check();
    await waitFor(async () => await batchPagingRestoreDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Paging-Wiederherstellung Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-paging-restore', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-paging-restore', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-paging-restore', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchPagingRestoreDialog.getByTestId('batch-start').click();
    await batchPagingRestoreDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    await batchPagingRestoreDialog.locator('.bt-foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batchdialog nach Paging-Wiederherstellung geschlossen',
    });
    await clearIpcFaults(app);
    await waitFor(async () => await page.locator('.rr-row')
      .filter({hasText: 'E2E_PAGING_'}).count() === 0, {
      timeoutMs: HEAVY_MS, label: 'Paging-Kandidaten nach Wiederherstellung entfernt',
    });
    const restoredCandidateRow = page.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    await restoredCandidateRow.waitFor({state: 'visible', timeout: HEAVY_MS});
    await restoredCandidateRow.locator('.candidate-row__name').click();
    await waitFor(async () => await page.locator('.candidate-detail__name strong').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'Echte Variante nach Paging-Wiederherstellung aktiv',
    });

    await ipcFault(app, {method: 'request.list', kind: 'error', code: 'E2E_REQUEST_LIST_FAIL'});
    await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
    const rqListFault = page.locator('.rq-modal');
    await rqListFault.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rqListFault.locator('.inline-error').first().waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await rqListFault.locator('.modal__foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Auftragsdialog nach Listenfehler geschlossen',
    });
    recordStep('ipc-requests-list-error', 'ok');
    await ipcFault(app, {method: 'request.list', kind: 'transform', total: 201, persistent: true});
    await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
    const rqFault = page.locator('.rq-modal');
    await rqFault.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const ordersSection = rqFault.locator('.rq-section').filter({hasText: 'Aufträge'}).first();
    const ordersNext = ordersSection.getByRole('button', {name: 'Weiter', exact: true});
    await waitFor(async () => await ordersNext.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Auftragsliste nächste Seite',
    });
    await ordersNext.click();
    const ordersBack = ordersSection.getByRole('button', {name: 'Zurück', exact: true});
    await waitFor(async () => await ordersBack.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Auftragsliste vorherige Seite',
    });
    await ordersBack.click();
    recordStep('ipc-requests-pager', 'ok');

    await ipcFault(app, {method: 'naming.preview', kind: 'error', code: 'E2E_NAMING_PREVIEW_FAIL'});
    const namingFault = rqFault.locator('.rq-section').filter({
      hasText: 'Namenspräfix',
    }).first();
    await namingFault.locator('input.rq-input').fill('IPC');
    await namingFault.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await rqFault.locator('.inline-error').first().waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    recordStep('ipc-naming-preview-error', 'ok');
    await ipcFault(app, {
      method: 'naming.preview', kind: 'transform', total: 201, unlock: true, persistent: true,
    });
    await namingFault.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitFor(async () => await namingFault.locator('.rq-table').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Namenspräfix-Vorschau Fault',
    });
    const namingNext = namingFault.getByRole('button', {name: 'Weiter', exact: true});
    await waitFor(async () => await namingNext.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Namenspräfix nächste Seite',
    });
    await namingNext.click();
    const namingBack = namingFault.getByRole('button', {name: 'Zurück', exact: true});
    await waitFor(async () => await namingBack.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Namenspräfix vorherige Seite',
    });
    await namingBack.click();
    const namingApplyNonErr = namingFault.getByRole('button', {name: 'Anwenden', exact: true});
    await waitFor(async () => await namingApplyNonErr.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Namenspräfix Nicht-Error anwendbar',
    });
    await patchPlatformThrow(page, 'date-now', 'string');
    await namingApplyNonErr.click();
    await rqFault.locator('.inline-error').filter({hasText: 'FEHLER'}).waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await restorePlatform(page, 'date-now');
    recordStep('requests-naming-apply-nonerror', 'ok');
    await ipcFault(app, {method: 'naming.apply', kind: 'error', code: 'E2E_NAMING_APPLY_FAIL'});
    const namingApplyFault = namingFault.getByRole('button', {name: 'Anwenden', exact: true});
    await waitFor(async () => await namingApplyFault.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Namenspräfix Fault anwendbar',
    });
    await namingApplyFault.click();
    await rqFault.locator('.inline-error').filter({
      hasText: 'E2E_NAMING_APPLY_FAIL',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-naming-apply-error', 'ok');
    await ipcFault(app, {
      method: 'naming.apply', kind: 'response', value: {committed: [], count: 1},
    });
    await namingApplyFault.click();
    await namingFault.locator('.inline-success').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await clearIpcFaults(app);
    await ipcFault(app, {
      method: 'naming.preview', kind: 'response',
      value: {prefix: 'IPC', preview_hash: 'e2e-naming-no-offset', items: [], total: 0, limit: 200},
    });
    await namingFault.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await namingFault.locator('.rq-empty').waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('requests-naming-preview-offset-fallback', 'ok');
    await clearIpcFaults(app);
    await rqFault.locator('.modal__foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Auftragsdialog nach Fault-Phase geschlossen',
    });
    recordStep('ipc-naming-pager-apply', 'ok');

    const mappingRows = [
      {
        alias_id: 'e2e-unassigned', assignment_id: null, state_version: null,
        source_sha256: 'e2e-a', basename: 'unassigned-row.wav', rule: 'unresolved',
        request_external_key: null, request_id: null, request_revision: null,
        options: [], status: 'unassigned',
      },
      {
        alias_id: 'e2e-ambiguous', assignment_id: null, state_version: 1,
        source_sha256: 'e2e-b', basename: 'ambiguous-row.wav', rule: 'source_name',
        request_external_key: 'AMB-ROW', request_id: 'AMB-ROW', request_revision: 1,
        options: ['AMB-ROW'], status: 'ambiguous',
      },
    ];
    await ipcFault(app, {
      method: 'request.list', kind: 'response',
      value: {
        items: [], total: 201, limit: 200, offset: 0, mapping: mappingRows,
        catalog_hash: 'e2e-catalog', preview_hash: 'e2e-preview',
      },
    });
    await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
    const rqMappingFault = page.locator('.rq-modal');
    await rqMappingFault.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const mappingSection = rqMappingFault.locator('.rq-section').filter({
      hasText: 'Zuordnung',
    }).first();
    await mappingSection.locator('tbody tr').filter({
      hasText: 'unassigned-row.wav',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    const assignFault = mappingSection.getByRole('button', {name: 'Zuordnen', exact: true});
    await mappingSection.locator('tbody tr').filter({hasText: 'unassigned-row.wav'}).click();
    await assignFault.click();
    await rqMappingFault.locator('.inline-error').filter({
      hasText: 'ZUORDNUNG_UNAUFLOESBAR',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-requests-assign-unassigned', 'ok');
    await mappingSection.locator('tbody tr').filter({hasText: 'ambiguous-row.wav'}).click();
    await assignFault.click();
    await rqMappingFault.locator('.inline-error').filter({
      hasText: 'ZUORDNUNG_OHNE_ASSIGNMENT',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-requests-assign-no-assignment', 'ok');
    await ipcFault(app, {
      method: 'request.list', kind: 'response',
      value: {
        items: [], total: 201, limit: 200, offset: 200,
        mapping: [{
          alias_id: 'e2e-matched', assignment_id: 'e2e-assignment', state_version: 1,
          source_sha256: 'e2e-c', basename: 'matched-row.wav', rule: 'manual',
          request_external_key: 'MATCH-ROW', request_id: 'MATCH-ROW', request_revision: 1,
          options: [], status: 'matched',
        }],
        catalog_hash: 'e2e-catalog', preview_hash: '',
      },
    });
    const mappingOrders = rqMappingFault.locator('.rq-section').filter({
      hasText: 'Aufträge',
    }).first();
    await mappingOrders.getByRole('button', {name: 'Weiter', exact: true}).click();
    await mappingSection.locator('tbody tr').filter({
      hasText: 'matched-row.wav',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await mappingSection.locator('tbody tr').filter({hasText: 'matched-row.wav'}).click();
    await assignFault.click();
    await rqMappingFault.locator('.inline-error').filter({
      hasText: 'PREVIEW_HASH_FEHLT',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-requests-assign-preview-hash', 'ok');
    await clearIpcFaults(app);
    await page.locator('.modal-backdrop').click({position: {x: 5, y: 5}});
    await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Auftragsdialog nach Assign-Guards per Backdrop geschlossen',
    });
    recordStep('requests-backdrop-close', 'ok');

    // CenterView: Render- und Entscheidungsfehler.
    await page.getByLabel('Start (Frame)').fill('1000');
    await page.getByLabel('Ende (exklusiv)').fill('5000');
    await ipcFault(app, {method: 'editor.commit', kind: 'error', code: 'E2E_RENDER_FAIL'});
    await page.getByTestId('render').click();
    await page.locator('.inline-error').filter({hasText: 'E2E_RENDER_FAIL'}).waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    const centerAcks = await page.locator('input[data-testid^="ack-"]').all();
    for (const cb of centerAcks) if (!(await cb.isChecked())) await cb.check();
    await ipcFault(app, {method: 'review.set', kind: 'error', code: 'E2E_REVIEW_FAIL'});
    await ipcFault(app, {method: 'review.set', kind: 'error', code: 'E2E_REVIEW_FAIL'});
    await ipcFault(app, {method: 'review.set', kind: 'error', code: 'E2E_REVIEW_FAIL'});
    const acceptCenter = page.getByTestId('accept');
    if (await acceptCenter.isEnabled()) await acceptCenter.click();
    await page.waitForTimeout(300);
    await page.locator('.candidate-detail__actions')
      .getByRole('button', {name: 'Ablehnen', exact: true}).click();
    await page.waitForTimeout(300);
    await page.locator('.candidate-detail__actions')
      .getByRole('button', {name: 'Zurückstellen', exact: true}).click();
    await page.waitForTimeout(300);
    await clearIpcFaults(app);
    recordStep('centerview-error-sweep', 'ok');

    const keySearch = railFault.getByLabel('Varianten durchsuchen');
    if (await keySearch.isVisible()) await keySearch.fill('');
    await railFault.getByRole('tab', {name: 'Mit Warnung', exact: true}).click();
    let keyRow = railFault.locator('.rr-row')
      .filter({has: railFault.locator('.dot--unreviewed')}).first();
    if (await keyRow.count() === 0) {
      await railFault.getByRole('tab', {name: 'Offen', exact: true}).click();
      keyRow = railFault.locator('.rr-row').first();
    }
    await waitFor(async () => await keyRow.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Keyboard-Testkandidat vorhanden',
    });
    await keyRow.locator('.candidate-row__name').click();
    await page.waitForTimeout(300);
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.locator('body').click({position: {x: 5, y: 5}});
    for (let i = 0; i < 10; i += 1) {
      await page.keyboard.press(i % 2 === 0 ? 'ArrowUp' : 'ArrowDown');
      await page.waitForTimeout(80);
    }
    await keyRow.locator('.candidate-row__name').click();
    await page.waitForTimeout(300);
    const keyWarningBoxes = page.locator('input[data-testid^="ack-"]');
    for (let i = 0; i < await keyWarningBoxes.count(); i += 1) {
      if (await keyWarningBoxes.nth(i).isChecked()) await keyWarningBoxes.nth(i).uncheck();
    }
    if (await keyWarningBoxes.count()) {
      await keyWarningBoxes.first().check();
      await keyWarningBoxes.first().uncheck();
    }
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.locator('body').click({position: {x: 5, y: 5}});
    await page.keyboard.press('a');
    await page.waitForTimeout(300);
    for (let i = 0; i < await keyWarningBoxes.count(); i += 1) {
      await keyWarningBoxes.nth(i).check();
    }
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.locator('body').click({position: {x: 5, y: 5}});
    await page.keyboard.press('a');
    await page.waitForTimeout(500);
    await page.keyboard.press('s');
    await page.waitForTimeout(500);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(200);
    recordStep('centerview-keyboard-cover', 'ok');
    await railFault.getByRole('tab', {name: 'Alle', exact: true}).click();
    const cleanRow = railFault.locator('.rr-row')
      .filter({hasNot: railFault.locator('.candidate-row__warn')})
      .filter({has: railFault.locator('.candidate-row:not(.is-rejected)')}).first();
    if (await cleanRow.count()) {
      await cleanRow.locator('.candidate-row__name').click();
      await page.waitForTimeout(300);
      recordStep('centerview-clean-candidate', 'ok');
    }

    const sourceForPeaks = page.locator('.source-row:not(.is-active)').first();
    if (await sourceForPeaks.count()) {
      const invalidPeakName = (await sourceForPeaks.locator('.source-row__name').innerText()).trim();
      await ipcFault(app, {
        method: 'media.peaks', kind: 'response', value: {min: [1], max: [-1], frames: 1},
      });
      await sourceForPeaks.click();
      await waitFor(async () => {
        const active = await page.locator('.source-row.is-active .source-row__name').allInnerTexts();
        return active.some((n) => n.trim() === invalidPeakName);
      }, {timeoutMs: INTERACTION_MS, label: 'Quelle mit ungültigen Peaks aktiv'});
      await page.waitForTimeout(300);
      recordStep('ipc-store-peaks-invalid-minmax', 'ok');
      await clearIpcFaults(app);
      await ipcFault(app, {method: 'media.peaks', kind: 'error', code: 'E2E_PEAKS_FAIL'});
      await sourceForPeaks.click();
      await page.locator('.wavehost .inline-error').filter({
        hasText: 'E2E_PEAKS_FAIL',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      recordStep('ipc-store-peaks-error', 'ok');
      await clearIpcFaults(app);
    }

    if (!(await page.getByTestId('export').isEnabled())) {
      const openFaultRow = page.locator('.rr-row')
        .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
      await openFaultRow.locator('.candidate-row__name').click();
      await waitFor(async () => await page.locator('.candidate-row.is-active').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'aktive Variante für Export-Faults',
      });
      await acceptActiveCandidate('Aktive Variante für Export-Faults akzeptierbar');
      await waitFor(async () => await page.getByTestId('export').isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Export für Faults aktiv',
      });
    }
    const faultFolderTarget = join(runRoot, 'fault-export-folder');
    const faultManagedTarget = join(runRoot, 'fault-export-managed');
    const faultWorkTarget = join(runRoot, 'fault-export-work');
    mkdirSync(faultFolderTarget, {recursive: true});
    mkdirSync(faultManagedTarget, {recursive: true});
    mkdirSync(faultWorkTarget, {recursive: true});

    await page.getByTestId('export').click();
    const exportFault = page.locator('.modal');
    await exportFault.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportFault.locator('.seg__btn').filter({hasText: /^Ordner$/}).click();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultFolderTarget});
    await exportFault.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportFault.locator('.field__path').first().innerText())
      .includes(basename(faultFolderTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Fault-Ordnerziel gewählt',
    });
    await exportFault.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportFault.locator('.preview-list').waitFor({state: 'visible', timeout: HEAVY_MS});
    await ipcFault(app, {method: 'export.start', kind: 'error', code: 'DELIVERY_PENDING'});
    await exportFault.getByTestId('confirm-export').click();
    const genericResolve = exportFault.getByRole('button', {
      name: 'Unterbrochenen Export auflösen', exact: true,
    });
    await genericResolve.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {method: 'export.recover', kind: 'error', code: 'AUTHORIZATION_STALE'});
    await genericResolve.click();
    const genericDiscard = exportFault.getByRole('button', {
      name: 'Unterbrochenen Export verwerfen', exact: true,
    });
    await genericDiscard.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'export.recover', kind: 'response',
      value: {status: 'ok', recovered: true, action: 'rollback'},
    });
    await genericDiscard.click();
    await exportFault.locator('.inline-success').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await page.waitForTimeout(300);
    await exportFault.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Export-Faultdialog (Ordner) geschlossen',
    });
    recordStep('ipc-export-recovery-generic', 'ok');

    await page.getByTestId('export').click();
    const exportFaultManaged = page.locator('.modal');
    await exportFaultManaged.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportFaultManaged.locator('.seg__btn').filter({hasText: /^Verwaltet$/}).click();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultManagedTarget});
    await exportFaultManaged.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportFaultManaged.locator('.field__path').first().innerText())
      .includes(basename(faultManagedTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Fault-Verwaltungsziel gewählt',
    });
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultWorkTarget});
    await exportFaultManaged.locator('button', {hasText: 'Arbeitsverzeichnis wählen'}).click();
    await waitFor(async () => (await exportFaultManaged.locator('.field__path').nth(1).innerText())
      .includes(basename(faultWorkTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Fault-Arbeitsverzeichnis gewählt',
    });
    await exportFaultManaged.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportFaultManaged.locator('.preview-list').waitFor({state: 'visible', timeout: HEAVY_MS});
    await exportFaultManaged.locator('label.check input').check();
    await ipcFault(app, {method: 'export.start', kind: 'error', code: 'DELIVERY_PENDING'});
    await exportFaultManaged.getByTestId('confirm-export').click();
    const managedFinish = exportFaultManaged.getByRole('button', {
      name: 'Unterbrochenen Export abschließen', exact: true,
    });
    await managedFinish.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'export.recover', kind: 'error', code: 'AUTHORIZATION_STALE', delayMs: 700,
    });
    await managedFinish.click();
    await page.waitForTimeout(120);
    await invokeReactOnClick(managedFinish, 'Abschließen während laufender Wiederherstellung');
    const managedRollback = exportFaultManaged.getByRole('button', {
      name: 'Unterbrochenen Export zurückrollen', exact: true,
    });
    await managedRollback.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {method: 'export.recover', kind: 'error', code: 'E2E_RECOVER_FAIL'});
    await managedRollback.click();
    await page.waitForTimeout(300);
    await exportFaultManaged.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Export-Faultdialog (verwaltet) geschlossen',
    });
    recordStep('ipc-export-recovery-managed', 'ok');

    await page.getByTestId('export').click();
    const exportRecoverySuccess = page.locator('.modal');
    await exportRecoverySuccess.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportRecoverySuccess.locator('.seg__btn').filter({hasText: /^Ordner$/}).click();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultFolderTarget});
    await exportRecoverySuccess.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportRecoverySuccess.locator('.field__path').first().innerText())
      .includes(basename(faultFolderTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Recovery-Erfolgsziel gewählt',
    });
    await ipcFault(app, {
      method: 'export.status', kind: 'response', value: {kind: 'folder', pending: true},
    });
    await exportRecoverySuccess.getByTestId('inspect-recovery').click();
    const recoverySuccessResolve = exportRecoverySuccess.getByRole('button', {
      name: 'Unterbrochenen Export auflösen', exact: true,
    });
    await recoverySuccessResolve.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'export.recover', kind: 'response', value: {status: 'invalid'},
    });
    await recoverySuccessResolve.click();
    await exportRecoverySuccess.locator('.inline-error').filter({
      hasText: 'nicht automatisch aufgelöst',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {method: 'export.recover', kind: 'response', value: {}});
    await recoverySuccessResolve.click();
    await exportRecoverySuccess.locator('.inline-error').filter({
      hasText: 'wurde nicht aufgelöst',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'export.recover', kind: 'response',
      value: {status: 'ok', recovered: true, action: 'finish', entries: 2},
    });
    await recoverySuccessResolve.click();
    await exportRecoverySuccess.locator('.inline-success').filter({
      hasText: 'Unterbrochener Export abgeschlossen',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportRecoverySuccess.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Recovery-Erfolgsdialog geschlossen',
    });
    recordStep('ipc-export-recovery-success', 'ok');

    await page.getByTestId('export').click();
    const exportRecoveryNoChanges = page.locator('.modal');
    await exportRecoveryNoChanges.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultFolderTarget});
    await exportRecoveryNoChanges.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportRecoveryNoChanges.locator('.field__path').first().innerText())
      .includes(basename(faultFolderTarget)), {
      timeoutMs: INTERACTION_MS, label: 'No-Changes-Recoveryziel gewählt',
    });
    await ipcFault(app, {
      method: 'export.status', kind: 'response', value: {kind: 'folder', pending: true},
    });
    await exportRecoveryNoChanges.getByTestId('inspect-recovery').click();
    const recoveryNoChangesResolve = exportRecoveryNoChanges.getByRole('button', {
      name: 'Unterbrochenen Export auflösen', exact: true,
    });
    await recoveryNoChangesResolve.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'export.recover', kind: 'response', value: {status: 'no_changes'},
    });
    await recoveryNoChangesResolve.click();
    await exportRecoveryNoChanges.locator('.inline-success').filter({
      hasText: 'Kein unterbrochener Export mehr vorhanden',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportRecoveryNoChanges.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'No-Changes-Recoverydialog geschlossen',
    });
    recordStep('ipc-export-recovery-no-changes', 'ok');

    const faultUxTarget = join(runRoot, 'fault-export-ux');
    mkdirSync(faultUxTarget, {recursive: true});

    await page.getByTestId('export').click();
    const exportUx = page.locator('.modal');
    await exportUx.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportUx.locator('.seg__btn').filter({hasText: /^Ordner$/}).click();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultUxTarget});
    await exportUx.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportUx.locator('.field__path').first().innerText())
      .includes(basename(faultUxTarget)), {
      timeoutMs: INTERACTION_MS, label: 'UX-Exportziel gewählt',
    });
    await ipcFault(app, {method: 'export.preview', kind: 'error', code: 'E2E_EXPORT_PREVIEW_FAIL'});
    await exportUx.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportUx.locator('.inline-error').filter({
      hasText: 'E2E_EXPORT_PREVIEW_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-export-preview-error', 'ok');
    await page.keyboard.press('Escape');
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Exportdialog per Escape geschlossen',
    });
    recordStep('ipc-export-escape', 'ok');

    await page.getByTestId('export').click();
    const exportMock = page.locator('.modal');
    await exportMock.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportMock.locator('.seg__btn').filter({hasText: /^Ordner$/}).click();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultUxTarget});
    await exportMock.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportMock.locator('.field__path').first().innerText())
      .includes(basename(faultUxTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Mock-Exportziel gewählt',
    });
    await ipcFault(app, {
      method: 'export.preview',
      kind: 'response',
      value: {
        preview_hash: 'a'.repeat(64),
        count: 13,
        items: Array.from({length: 13}, (_, i) => ({
          candidate_id: `cand-${i}`, name: `Item ${i}`,
        })),
        blocked: [
          {candidate_id: 'blocked-1', code: 'BLOCKED_X', reasons: [{code: 'R1'}, {code: 'R2'}]},
          {candidate_id: 'blocked-2'},
        ],
      },
    });
    await exportMock.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportMock.locator('.preview-list').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportMock.locator('.preview-list__blocked').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await exportMock.locator('.preview-list').getByText('… und 1 weitere').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    recordStep('ipc-export-preview-blocked', 'ok');
    await ipcFault(app, {method: 'export.preview', kind: 'transform', delayMs: 700});
    await exportMock.locator('button').filter({hasText: /^Vorschau$/}).click();
    await page.waitForTimeout(100);
    await invokeReactOnClick(exportMock.getByTestId('inspect-recovery'),
      'Recovery-Status während laufender Vorschau');
    await exportMock.locator('.seg__btn').filter({hasText: /^Delta$/}).click();
    await page.waitForTimeout(1000);
    assert.equal(await exportMock.locator('.preview-list').count(), 0,
      'Veraltete Vorschau muss nach Moduswechsel verworfen sein');
    recordStep('ipc-export-preview-stale-success', 'ok');
    await ipcFault(app, {
      method: 'export.preview', kind: 'error', delayMs: 700, code: 'E2E_EXPORT_STALE_FAIL',
    });
    await exportMock.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportMock.locator('.seg__btn').filter({hasText: /^Voll$/}).click();
    await page.waitForTimeout(1000);
    assert.equal(await exportMock.locator('.inline-error').count(), 0,
      'Veralteter Vorschau-Fehler muss verworfen sein');
    recordStep('ipc-export-preview-stale-error', 'ok');
    await exportMock.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Mock-Exportdialog geschlossen',
    });

    await page.getByTestId('export').click();
    const exportStatus = page.locator('.modal');
    await exportStatus.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportStatus.locator('.seg__btn').filter({hasText: /^Ordner$/}).click();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultUxTarget});
    await exportStatus.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportStatus.locator('.field__path').first().innerText())
      .includes(basename(faultUxTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Status-Exportziel gewählt',
    });
    await ipcFault(app, {
      method: 'export.status', kind: 'response', value: {kind: 'folder', pending: true},
    });
    await exportStatus.getByTestId('inspect-recovery').click();
    await exportStatus.getByRole('button', {
      name: 'Unterbrochenen Export auflösen', exact: true,
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-export-status-pending', 'ok');
    await exportStatus.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Status-Exportdialog geschlossen',
    });

    await page.getByTestId('export').click();
    const exportStatusError = page.locator('.modal');
    await exportStatusError.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultUxTarget});
    await exportStatusError.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportStatusError.locator('.field__path').first().innerText())
      .includes(basename(faultUxTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Statusfehler-Exportziel gewählt',
    });
    await ipcFault(app, {method: 'export.status', kind: 'error', code: 'E2E_EXPORT_STATUS_FAIL'});
    await exportStatusError.getByTestId('inspect-recovery').click();
    await exportStatusError.locator('.inline-error').filter({
      hasText: 'E2E_EXPORT_STATUS_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-export-status-error', 'ok');
    await exportStatusError.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Statusfehler-Exportdialog geschlossen',
    });

    await page.getByTestId('export').click();
    const exportNoChanges = page.locator('.modal');
    await exportNoChanges.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportNoChanges.locator('.seg__btn').filter({hasText: /^Ordner$/}).click();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: faultUxTarget});
    await exportNoChanges.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportNoChanges.locator('.field__path').first().innerText())
      .includes(basename(faultUxTarget)), {
      timeoutMs: INTERACTION_MS, label: 'No-Changes-Exportziel gewählt',
    });
    await exportNoChanges.locator('button').filter({hasText: /^Vorschau$/}).click();
    await exportNoChanges.locator('.preview-list').waitFor({state: 'visible', timeout: HEAVY_MS});
    await ipcFault(app, {
      method: 'export.start', kind: 'response',
      value: {run_id: null, count: 0, verified: true, name: null, status: 'no_changes'},
    });
    await exportNoChanges.getByTestId('confirm-export').click();
    await exportNoChanges.locator('.inline-success').filter({
      hasText: 'keine Änderungen',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('ipc-export-no-changes', 'ok');
    await exportNoChanges.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'No-Changes-Exportdialog geschlossen',
    });

    await page.getByTestId('recovery').click();
    const recoveryDialog = page.locator('.modal');
    await recoveryDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await recoveryDialog.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Wiederherstellungsdialog geschlossen',
    });
    recordStep('recovery-dialog-cover', 'ok');

    await ipcFault(app, {method: 'project.close', kind: 'error', code: 'E2E_PROJECT_CLOSE_FAIL'});
    await page.getByRole('button', {name: 'Projekt schließen', exact: true}).click();
    await page.locator('.toast--error').filter({
      hasText: 'Projekt schließen fehlgeschlagen',
    }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await waitFor(async () => await page.getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }).isEnabled(), {timeoutMs: INTERACTION_MS, label: 'Projekt schließen nach Fehler bereit'});
    await page.getByRole('button', {name: 'Projekt schließen', exact: true}).click();
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    recordStep('project-close-error-cover', 'ok');

    // Dialog-Abbruch im Splash.
    await app.evaluate(() => {
      globalThis.__e2eQueue.push({canceled: true});
    });
    await waitFor(async () => await page.getByTestId('project-open').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Projekt öffnen nach Fehler bereit',
    });
    await page.getByTestId('project-open').click();
    await page.waitForTimeout(400);
    assert.equal(await page.locator('.splash').count(), 1, 'Splash muss nach Abbruch bleiben');
    recordStep('project-open-cancel-cover', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await ipcFault(app, {method: 'project.open', kind: 'error', code: 'E2E_PROJECT_OPEN_FAIL'});
    await page.getByTestId('project-open').click();
    await page.locator('.splash .inline-error').filter({
      hasText: 'E2E_PROJECT_OPEN_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    await clearIpcFaults(app);
    await waitFor(async () => await page.getByTestId('project-open').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Projekt öffnen nach Fehler erneut bereit',
    });
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await ipcFault(app, {method: 'tracks.list', kind: 'error', code: 'E2E_TRACKS_FAIL'});
    await page.getByTestId('project-open').click();
    await page.locator('.app-shell').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.locator('.panel--import .inline-error').filter({
      hasText: 'E2E_TRACKS_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('project-open-tracks-error', 'ok');

    await clearIpcFaults(app);
    const tracksZeroRate = await page.evaluate(async () => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const items = (Array.isArray(res?.items) ? res.items : []).map((track, index) => (
        index === 0 ? {...track, rate: 0} : track
      ));
      return {items, total: items.length};
    });
    assert.ok(tracksZeroRate.items.length > 0, 'Keine Tracks für Rate-0-Format');
    await page.locator('.app-header').getByRole('button', {name: 'Projekt schließen', exact: true}).click();
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await ipcFault(app, {method: 'tracks.list', kind: 'response', value: tracksZeroRate});
    await page.getByTestId('project-open').click();
    await page.locator('.panel--center .panel__head .badge--muted').filter({
      hasText: '—',
    }).waitFor({state: 'visible', timeout: IMPORT_MS});
    recordStep('format-rate-zero-badge', 'ok');
    await page.locator('.app-header').getByRole('button', {name: 'Loop', exact: true}).click();
    await page.locator('.lp-dialog').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.locator('.lp-dialog .lp-note').filter({hasText: '—'}).waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await page.locator('.lp-dialog').getByRole('button', {
      name: 'Loop-Dialog schließen', exact: true,
    }).click();
    await waitFor(async () => await page.locator('.lp-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Loop-Dialog nach Rate-0-Format geschlossen',
    });
    recordStep('loop-fmtsec-zero-rate', 'ok');
    const rateZeroDraft = await page.evaluate(async () => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const item = (Array.isArray(res?.items) ? res.items : [])[0] ?? null;
      if (!item) return null;
      return {
        draft: {
          draft_id: 'e2e-rate0-draft', assignment_id: item.assignment_id,
          track_id: item.track_id, start_frame: 0, end_frame_exclusive: 10, state_version: 1,
        },
      };
    });
    assert.ok(rateZeroDraft, 'Kein Track für Entwurfs-Mock bei Rate 0');
    await ipcFault(app, {method: 'editor.get_draft', kind: 'response', value: rateZeroDraft});
    await page.getByTestId('revision-tools-trigger').click();
    await page.locator('.rv-dialog').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.locator('.rv-dialog .rv-meta').filter({hasText: '0–10 f'}).waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    recordStep('revision-fmtframes-zero-rate', 'ok');
    await page.locator('.rv-dialog').getByRole('button', {
      name: 'Vorschlagsdialog schließen', exact: true,
    }).click();
    await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Vorschlagsdialog nach Rate-0-Format geschlossen',
    });

    const tracksFractionRate = await page.evaluate(async () => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const items = (Array.isArray(res?.items) ? res.items : []).map((track, index) => (
        index === 0 ? {...track, rate: 48000.5} : track
      ));
      return {items, total: items.length};
    });
    assert.ok(tracksFractionRate.items.length > 0, 'Keine Tracks für gebrochene Rate');
    await page.locator('.app-header').getByRole('button', {name: 'Projekt schließen', exact: true}).click();
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await ipcFault(app, {method: 'tracks.list', kind: 'response', value: tracksFractionRate});
    await page.getByTestId('project-open').click();
    await page.locator('.panel--center .panel__head .badge--muted').filter({
      hasText: '48000.50 Hz',
    }).waitFor({state: 'visible', timeout: IMPORT_MS});
    recordStep('format-rate-fraction-badge', 'ok');

    const tracksShortFrames = await page.evaluate(async () => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const items = (Array.isArray(res?.items) ? res.items : []).map((track, index) => (
        index === 0 ? {...track, frames: 8} : track
      ));
      return {items, total: items.length};
    });
    assert.ok(tracksShortFrames.items.length > 0, 'Keine Tracks für Kurz-Frames');

    // Unmount-Races: RightRail-Bulk/Undo/Markieren, Batch-Create und Loop-Anfragen
    // laufen nach dem Projekt-Schließen (Unmount) auf.
    const unmountBulkTarget = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      const items = Array.isArray(res?.items) ? res.items : [];
      const candidate = items.find((c) => c.decision !== 'rejected') ?? items[0] ?? null;
      return candidate ? {candidate_id: candidate.candidate_id} : null;
    });
    assert.ok(unmountBulkTarget, 'Kein Kandidat für Bulk-Unmount');
    const rrUnmountPanel = page.locator('.rr-panel');
    const rrUnmountRow = rrUnmountPanel.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const rrUnmountMark = rrUnmountRow.locator('.rr-row__mark input[type="checkbox"]');
    if (!(await rrUnmountMark.isChecked())) await rrUnmountMark.check();
    await rrUnmountPanel.getByRole('button', {name: /^Zurückstellen \(\d+\)$/}).click();
    await rrUnmountPanel.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response',
      value: {
        action_id: 'e2e-unmount-bulk-a', results: [],
        counts: {applied: 1, skipped: 0, conflict: 0, total: 1},
        applied_ids: [{candidate_id: unmountBulkTarget.candidate_id}],
      },
    });
    await rrUnmountPanel.getByTestId('rr-bulk-confirm').click();
    const rrUndoUnmount = rrUnmountPanel.getByTestId('rr-undo');
    await rrUndoUnmount.waitFor({state: 'visible', timeout: HEAVY_MS});
    await page.waitForTimeout(500);
    await page.getByTestId('batch-trigger').click();
    const batchUnmountRaceDialog = page.locator('.bt-dialog');
    await batchUnmountRaceDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchRaceTrack = batchUnmountRaceDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchRaceTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Race Quelle geladen',
    });
    await batchRaceTrack.check();
    const batchRaceStart = batchUnmountRaceDialog.getByTestId('batch-start');
    await waitFor(async () => await batchRaceStart.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Race Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response', delayMs: 1800,
      value: {batch_id: 'e2e-unmount-create', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response', delayMs: 1800,
      value: {batch_id: 'e2e-unmount-create', state: 'running'},
    });
    await batchRaceStart.click();
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Loop', exact: true,
    }), 'Loop öffnen während Batch-Dialog');
    await page.locator('.lp-dialog').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'loop.propose', kind: 'response', delayMs: 1800,
      value: {
        candidate: {start_frame: 0, end_frame_exclusive: 1},
        rate: 48000,
        crossfade: {input_frames: 1, output_frames: 1, crossfade_frames: 0},
        seam: {wrap_jump_peak: 0, wrap_slope_change_peak: 0, internal_step_peak: 0},
        final: {peak: 0, rms: 0},
        warnings: [],
      },
    });
    await ipcFault(app, {
      method: 'loop.render', kind: 'response', delayMs: 1800,
      value: {
        name: 'e2e-unmount-render', candidate_id: 'e2e-unmount-render-candidate',
        start_frame: 0, end_frame_exclusive: 1, decision: 'unreviewed',
      },
    });
    await invokeReactOnClick(page.locator('.lp-dialog').getByTestId('loop-propose'),
      'Loop-Vorschlag für Unmount-Race');
    await invokeReactOnClick(page.locator('.lp-dialog').getByTestId('loop-render'),
      'Loop-Render für Unmount-Race');
    await ipcFault(app, {
      method: 'candidates.detail', kind: 'response', delayMs: 2000, value: {},
    });
    await invokeReactOnClick(rrUndoUnmount, 'Undo für Unmount-Race');
    if (!(await rrUnmountMark.isChecked())) {
      await invokeReactOnChange(rrUnmountMark, true, 'RR-Mark für Bulk-Unmount-Race');
    }
    await waitFor(async () => await rrUnmountPanel.getByRole('button', {
      name: /^Zurückstellen \(\d+\)$/,
    }).isEnabled(), {timeoutMs: INTERACTION_MS, label: 'Bulk-Unmount-Race aktiv'});
    await invokeReactOnClick(rrUnmountPanel.getByRole('button', {name: /^Zurückstellen \(\d+\)$/}),
      'Bulk-Unmount-Race öffnen');
    await rrUnmountPanel.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'review.bulk', kind: 'response', delayMs: 2000,
      value: {
        action_id: 'e2e-unmount-bulk-b', results: [],
        counts: {applied: 1, skipped: 0, conflict: 0, total: 1},
        applied_ids: [{candidate_id: unmountBulkTarget.candidate_id}],
      },
    });
    await invokeReactOnClick(rrUnmountPanel.getByTestId('rr-bulk-confirm'),
      'Bulk-Unmount-Race bestätigen');
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', delayMs: 2000, value: {items: [], total: 0},
    });
    await invokeReactOnClick(rrUnmountPanel.getByRole('button', {
      name: 'Alle gefilterten', exact: true,
    }), 'Alle gefilterten für Unmount-Race');
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen während Loop-Anfragen');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(4200);
    recordStep('loop-request-unmounted-success', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für Fehler-Unmount-Races geöffnet',
    });
    await page.locator('.rr-panel .rr-row .candidate-row:not(.is-rejected)')
      .first().locator('.candidate-row__name').click();
    await waitFor(async () => await page.locator('.candidate-row.is-active').count() >= 1, {
      timeoutMs: INTERACTION_MS, label: 'Aktive Variante für Adopt/Dismiss-Race',
    });
    const rvRaceCandidateName = (await page.locator('.candidate-detail__name strong').innerText()).trim();
    const rvRaceCandidateId = await page.evaluate(async ({name}) => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      const found = (Array.isArray(res?.items) ? res.items : []).find((c) => c.name === name);
      return found ? found.candidate_id : null;
    }, {name: rvRaceCandidateName});
    assert.ok(rvRaceCandidateId, 'Aktive Variante für Adopt/Dismiss-Race nicht gefunden');
    await page.getByTestId('batch-trigger').click();
    const batchErrorRaceDialog = page.locator('.bt-dialog');
    await batchErrorRaceDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await invokeReactOnClick(batchErrorRaceDialog.getByTestId('batch-start'),
      'Batch-Start ohne Auswahl');
    const batchErrorTrack = batchErrorRaceDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchErrorTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Fehler-Race Quelle geladen',
    });
    await batchErrorTrack.check();
    await waitFor(async () => await batchErrorRaceDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Fehler-Race Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'error', delayMs: 1500, code: 'E2E_UNMOUNT_CREATE_FAIL',
    });
    await batchErrorRaceDialog.getByTestId('batch-start').click();
    const rrErrorPanel = page.locator('.rr-panel');
    const rrErrorRow = rrErrorPanel.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    const rrErrorMark = rrErrorRow.locator('.rr-row__mark input[type="checkbox"]');
    if (!(await rrErrorMark.isChecked())) {
      await invokeReactOnChange(rrErrorMark, true, 'RR-Mark für Bulk-Fehler-Race');
    }
    await waitFor(async () => await rrErrorPanel.getByRole('button', {
      name: /^Zurückstellen \(\d+\)$/,
    }).isEnabled(), {timeoutMs: INTERACTION_MS, label: 'Bulk-Fehler-Race aktiv'});
    await invokeReactOnClick(rrErrorPanel.getByRole('button', {name: /^Zurückstellen \(\d+\)$/}),
      'Bulk-Fehler-Race öffnen');
    await rrErrorPanel.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'review.bulk', kind: 'error', delayMs: 1500, code: 'E2E_UNMOUNT_BULK_FAIL',
    });
    await invokeReactOnClick(rrErrorPanel.getByTestId('rr-bulk-confirm'), 'Bulk-Fehler-Race bestätigen');
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Loop', exact: true,
    }), 'Loop öffnen während Fehler-Races');
    await page.locator('.lp-dialog').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'loop.propose', kind: 'error', delayMs: 1500, code: 'E2E_LOOP_UNMOUNT_PROPOSE',
    });
    await ipcFault(app, {
      method: 'loop.render', kind: 'error', delayMs: 1500, code: 'E2E_LOOP_UNMOUNT_RENDER',
    });
    await invokeReactOnClick(page.locator('.lp-dialog').getByTestId('loop-propose'),
      'Loop-Vorschlag für Fehler-Race');
    await invokeReactOnClick(page.locator('.lp-dialog').getByTestId('loop-render'),
      'Loop-Render für Fehler-Race');
    await ipcFault(app, {
      method: 'proposal.list', kind: 'response',
      value: {
        candidate_id: rvRaceCandidateId, current_revision_id: null, state_version: 1,
        proposals: [
          {
            candidate_id: rvRaceCandidateId, revision_id: 'e2e-race-rev-1', state_version: 1,
            assignment_id: 'e2e-race-assignment', track_id: 'e2e-race-track',
            start_frame: 0, end_frame_exclusive: 10, frames: 10, rate: 48000,
            name: 'E2E_RACE_PROP_1', decision: 'unreviewed', warnings: [], artifact_id: null,
            proposal_id: 'e2e-race-prop-1', proposal_state: 'pending', is_current: false, revision_no: 1,
          },
          {
            candidate_id: rvRaceCandidateId, revision_id: 'e2e-race-rev-2', state_version: 1,
            assignment_id: 'e2e-race-assignment', track_id: 'e2e-race-track',
            start_frame: 0, end_frame_exclusive: 10, frames: 10, rate: 48000,
            name: 'E2E_RACE_PROP_2', decision: 'unreviewed', warnings: [], artifact_id: null,
            proposal_id: 'e2e-race-prop-2', proposal_state: 'pending', is_current: false, revision_no: 2,
          },
        ],
      },
    });
    await invokeReactOnClick(page.getByTestId('revision-tools-trigger'),
      'Vorschlagsdialog für Adopt/Dismiss-Race öffnen');
    const rvAdoptRace = page.locator('.rv-dialog');
    await rvAdoptRace.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await waitFor(async () => await rvAdoptRace.locator('.rv-item').count() >= 2, {
      timeoutMs: INTERACTION_MS, label: 'Vorschläge für Adopt/Dismiss-Race geladen',
    });
    await ipcFault(app, {
      method: 'proposal.adopt', kind: 'response', delayMs: 1500,
      value: {candidate_id: rvRaceCandidateId, revision_id: 'e2e-race-rev-1', state_version: 1},
    });
    await ipcFault(app, {
      method: 'proposal.adopt', kind: 'error', delayMs: 1500, code: 'E2E_UNMOUNT_ADOPT_FAIL',
    });
    await ipcFault(app, {
      method: 'proposal.dismiss', kind: 'response', delayMs: 1500,
      value: {candidate_id: rvRaceCandidateId, revision_id: 'e2e-race-rev-2', state_version: 1},
    });
    await ipcFault(app, {
      method: 'proposal.dismiss', kind: 'error', delayMs: 1500, code: 'E2E_UNMOUNT_DISMISS_FAIL',
    });
    const adoptRaceButtons = rvAdoptRace.locator('.rv-item__actions')
      .getByRole('button', {name: 'Nur übernehmen', exact: true});
    await waitFor(async () => await adoptRaceButtons.count() >= 2, {
      timeoutMs: INTERACTION_MS, label: 'Adopt-Buttons für Race vorhanden',
    });
    await invokeReactOnClick(adoptRaceButtons.nth(0), 'Adopt-Erfolg für Unmount-Race');
    await invokeReactOnClick(adoptRaceButtons.nth(1), 'Adopt-Fehler für Unmount-Race');
    const dismissRaceButtons = rvAdoptRace.locator('.rv-item__actions')
      .getByRole('button', {name: 'Verwerfen', exact: true});
    await waitFor(async () => await dismissRaceButtons.count() >= 2, {
      timeoutMs: INTERACTION_MS, label: 'Dismiss-Buttons für Race vorhanden',
    });
    await invokeReactOnClick(dismissRaceButtons.nth(0), 'Dismiss-Erfolg für Unmount-Race');
    await invokeReactOnClick(dismissRaceButtons.nth(1), 'Dismiss-Fehler für Unmount-Race');
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen während Fehler-Races');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(2200);
    recordStep('loop-request-unmounted-error', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für Proposal-/Poll-Unmount-Races geöffnet',
    });
    await page.getByTestId('revision-tools-trigger').click();
    const rvProposalRace = page.locator('.rv-dialog');
    await rvProposalRace.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await invokeReactOnClick(rvProposalRace.locator('.rv-headrow button')
      .filter({hasText: 'Aktualisieren'}), 'Vorschläge aktualisieren ohne aktive Variante');
    await rvProposalRace.getByLabel('Vorschlagziel').selectOption('new');
    await rvProposalRace.getByLabel('Basisname').fill('e2e-unmount-propose');
    await ipcFault(app, {
      method: 'editor.commit', kind: 'error', delayMs: 1400, code: 'E2E_UNMOUNT_PROPOSAL_FAIL',
    });
    await ipcFault(app, {
      method: 'editor.commit', kind: 'response', delayMs: 1500, value: {candidate_id: null},
    });
    await rvProposalRace.getByTestId('proposal-create').click();
    await invokeReactOnClick(rvProposalRace.getByTestId('proposal-create'),
      'Zweiter Proposal-Create für Erfolgs-Unmount-Race');
    await invokeReactOnClick(page.locator('.app-header').getByTestId('batch-trigger'),
      'Batch öffnen während Proposal-Unmount-Race');
    const pollUnmountDialog = page.locator('.bt-dialog');
    await pollUnmountDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const pollUnmountTrack = pollUnmountDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await pollUnmountTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Poll-Unmount Quelle geladen',
    });
    await invokeReactOnChange(pollUnmountTrack, true, 'Batch-Quelle für Poll-Unmount-Race');
    const pollUnmountStart = pollUnmountDialog.getByTestId('batch-start');
    await waitFor(async () => await pollUnmountStart.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Poll-Unmount Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-poll-unmount', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-poll-unmount', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response',
      value: {batch_id: 'e2e-poll-unmount', state: 'running', total: 1, succeeded: 0, failed: 0, items: []},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'error', delayMs: 1600, code: 'E2E_POLL_UNMOUNT_FAIL',
    });
    await invokeReactOnClick(pollUnmountStart, 'Batch-Start für Poll-Unmount-Race');
    await waitFor(async () => await pollUnmountDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).count() > 0, {timeoutMs: INTERACTION_MS, label: 'Poll-Unmount Läuft sichtbar'});
    await page.waitForTimeout(150);
    const rrSeqUnmount = page.locator('.rr-panel').locator('.rr-seqbtn')
      .filter({hasText: 'Sequenz'});
    await rrSeqUnmount.waitFor({state: 'attached', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', delayMs: 1200, value: {items: [], total: 0},
    });
    await invokeReactOnClick(rrSeqUnmount, 'Sequenz für Unmount-Race');
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen während Proposal-/Poll-Unmount-Races');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(1900);
    recordStep('proposal-poll-unmounted-error', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für SelectBatch-Unmount-Race geöffnet',
    });
    await page.getByTestId('batch-trigger').click();
    const batchSelectRaceDialog = page.locator('.bt-dialog');
    await batchSelectRaceDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchSelectRaceTrack = batchSelectRaceDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchSelectRaceTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'SelectBatch-Race Quelle geladen',
    });
    await batchSelectRaceTrack.check();
    await waitFor(async () => await batchSelectRaceDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'SelectBatch-Race Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-select-race', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-select-race', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', delayMs: 1500,
      value: {batch_id: 'e2e-select-race', state: 'running', total: 1, succeeded: 0, failed: 0, items: []},
    });
    await batchSelectRaceDialog.getByTestId('batch-start').click();
    await page.waitForTimeout(400);
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen während SelectBatch-Erfolg');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(1700);
    recordStep('batch-select-unmounted-success', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für SelectBatch-Fehler-Unmount geöffnet',
    });
    await page.getByTestId('batch-trigger').click();
    const batchSelectErrDialog = page.locator('.bt-dialog');
    await batchSelectErrDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchSelectErrTrack = batchSelectErrDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchSelectErrTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'SelectBatch-Fehler-Race Quelle geladen',
    });
    await batchSelectErrTrack.check();
    await waitFor(async () => await batchSelectErrDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'SelectBatch-Fehler-Race Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-select-err', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-select-err', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'error', delayMs: 1500, code: 'E2E_SELECT_RACE_FAIL',
    });
    await batchSelectErrDialog.getByTestId('batch-start').click();
    await page.waitForTimeout(400);
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen während SelectBatch-Fehler');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(1700);
    recordStep('batch-select-unmounted-error', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für Batch-Steuerungs-Unmount geöffnet',
    });
    await page.getByTestId('batch-trigger').click();
    const batchCtrlRaceDialog = page.locator('.bt-dialog');
    await batchCtrlRaceDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchCtrlRaceTrack = batchCtrlRaceDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchCtrlRaceTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Steuerungs-Race Quelle geladen',
    });
    await batchCtrlRaceTrack.check();
    await waitFor(async () => await batchCtrlRaceDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Steuerungs-Race Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-ctrl-race', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-ctrl-race', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {batch_id: 'e2e-ctrl-race', state: 'running', total: 1, succeeded: 0, failed: 0, items: []},
    });
    await batchCtrlRaceDialog.getByTestId('batch-start').click();
    const pauseCtrlRace = batchCtrlRaceDialog.locator('.bt-controls')
      .getByRole('button', {name: 'Pausieren', exact: true});
    await waitFor(async () => await pauseCtrlRace.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Pausieren für Batch-Steuerungs-Race aktiv',
    });
    await ipcFault(app, {
      method: 'batch.pause', kind: 'response', delayMs: 1500,
      value: {batch_id: 'e2e-ctrl-race', state: 'paused'},
    });
    await pauseCtrlRace.click();
    await page.waitForTimeout(150);
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen während Batch-Pause-Erfolg');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(1700);
    await clearIpcFaults(app);
    recordStep('batch-control-unmounted-success', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für Batch-Steuerungs-Fehler-Unmount geöffnet',
    });
    await page.getByTestId('batch-trigger').click();
    const batchCtrlErrDialog = page.locator('.bt-dialog');
    await batchCtrlErrDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchCtrlErrTrack = batchCtrlErrDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchCtrlErrTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Steuerungs-Fehler-Race Quelle geladen',
    });
    await batchCtrlErrTrack.check();
    await waitFor(async () => await batchCtrlErrDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Steuerungs-Fehler-Race Start aktiv',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-ctrl-err', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-ctrl-err', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {batch_id: 'e2e-ctrl-err', state: 'running', total: 1, succeeded: 0, failed: 0, items: []},
    });
    await batchCtrlErrDialog.getByTestId('batch-start').click();
    const pauseCtrlErr = batchCtrlErrDialog.locator('.bt-controls')
      .getByRole('button', {name: 'Pausieren', exact: true});
    await waitFor(async () => await pauseCtrlErr.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Pausieren für Batch-Steuerungs-Fehler-Race aktiv',
    });
    await ipcFault(app, {
      method: 'batch.pause', kind: 'error', delayMs: 1500, code: 'E2E_CTRL_RACE_FAIL',
    });
    await pauseCtrlErr.click();
    await page.waitForTimeout(150);
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen während Batch-Pause-Fehler');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(1700);
    await clearIpcFaults(app);
    recordStep('batch-control-unmounted-error', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await patchPlatformThrow(page, 'abort-controller', 'string');
    await page.getByTestId('project-open').click();
    await page.locator('.app-header').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(300);
    await restorePlatform(page, 'abort-controller');
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen nach Store-Fehlerfallback');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    recordStep('store-refresh-nonerror-fallback', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für Revision-Refresh-Guard geöffnet',
    });
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.keyboard.press('ArrowDown');
    await waitFor(async () => await page.locator('.candidate-detail:not(.candidate-detail--empty)').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'Pfeil runter ohne Vorauswahl aktiviert Variante',
    });
    await page.locator('.candidate-detail__actions').getByRole('button', {name: 'Auswahl aufheben', exact: true}).click();
    await waitFor(async () => await page.locator('.candidate-detail--empty').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'Variante nach Pfeiltasten-Test abgewählt',
    });
    await page.keyboard.press('ArrowUp');
    await waitFor(async () => await page.locator('.candidate-detail:not(.candidate-detail--empty)').count() === 1, {
      timeoutMs: INTERACTION_MS, label: 'Pfeil hoch ohne Vorauswahl aktiviert Variante',
    });
    await page.locator('.candidate-detail__actions').getByRole('button', {name: 'Auswahl aufheben', exact: true}).click();
    await page.waitForTimeout(100);
    recordStep('center-arrow-unselected-index', 'ok');
    await page.getByTestId('revision-tools-trigger').click();
    const rvRefreshGuard = page.locator('.rv-dialog');
    await rvRefreshGuard.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.waitForTimeout(400);
    const rvActiveSourceName = (await page.locator('.source-row.is-active .source-row__name').innerText()).trim();
    const refreshAssignment = await page.evaluate(async (name) => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      return (Array.isArray(res?.items) ? res.items : [])
        .find((it) => it.basename === name)?.assignment_id ?? null;
    }, rvActiveSourceName);
    assert.ok(refreshAssignment, 'Keine Assignment für Revision-Refresh-Guard');
    await invokeReactOnChange(page.getByTestId('import-preflight'), false,
      'Import-Preflight für Refresh-Guard aus');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await ipcFault(app, {
      method: 'import.commit', kind: 'response',
      value: {items: [{assignment_id: refreshAssignment}], errors: []},
    });
    await invokeReactOnClick(page.getByTestId('import-files'),
      'Import-Refresh bei offenem Vorschlagsdialog');
    await page.locator('.toast').filter({hasText: 'Import: 1 Quelle'}).first().waitFor({
      state: 'visible', timeout: IMPORT_MS,
    });
    await waitFor(async () => await page.getByTestId('import-files').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Import-Refresh abgeschlossen',
    });
    await page.waitForTimeout(300);
    await rvRefreshGuard.getByRole('button', {
      name: 'Vorschlagsdialog schließen', exact: true,
    }).click();
    await page.waitForTimeout(150);
    await invokeReactOnClick(page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen nach Revision-Refresh-Guard');
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    recordStep('revision-draft-refresh-guard', 'ok');

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await ipcFault(app, {method: 'tracks.list', kind: 'response', value: {items: [], total: 0}});
    await ipcFault(app, {method: 'candidates.list', kind: 'response', value: {}});
    await page.getByTestId('project-open').click();
    await page.locator('.app-header').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(400);
    recordStep('store-empty-tracks-malformed-candidates', 'ok');
    await page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }).click();
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.getByTestId('revision-tools-trigger').isEnabled(), {
      timeoutMs: IMPORT_MS, label: 'Projekt für Batch-Malformed-Listen geöffnet',
    });
    await ipcFault(app, {method: 'tracks.list', kind: 'response', value: {}});
    await ipcFault(app, {method: 'batch.list', kind: 'response', value: {}});
    await page.getByTestId('batch-trigger').click();
    const btMalformedLists = page.locator('.bt-dialog');
    await btMalformedLists.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.waitForTimeout(400);
    recordStep('batch-malformed-list-fallbacks', 'ok');
    await page.keyboard.press('Escape');
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Dialog nach Malformed-Listen geschlossen',
    });
    await ipcFault(app, {
      method: 'tracks.list', kind: 'response',
      value: {items: [{...tracksShortFrames.items[0], rate: 0, frames: 0}], total: 1},
    });
    await ipcFault(app, {
      method: 'batch.list', kind: 'response',
      value: {
        batches: [{batch_id: 'e2e-history-failed', state: 'completed_with_issues', total: 2, succeeded: 1, failed: 1}],
        total: 1,
      },
    });
    await page.getByTestId('batch-trigger').click();
    const btHistoryZero = page.locator('.bt-dialog');
    await btHistoryZero.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await btHistoryZero.locator('.bt-history-head button').click();
    await btHistoryZero.locator('.bt-history__row').first().waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('batch-history-failed-rate-zero', 'ok');
    await btHistoryZero.locator('.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first().check();
    await waitFor(async () => await btHistoryZero.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch mit Rate-0-Quelle startbar',
    });
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-zero-total', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-zero-total', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {batch_id: 'e2e-zero-total', state: 'running', total: 0, succeeded: 0, failed: 0, items: []},
    });
    await btHistoryZero.getByTestId('batch-start').click();
    await btHistoryZero.locator('.bt-status .bt-state').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await page.waitForTimeout(300);
    recordStep('batch-zero-total-progress', 'ok');
    await page.keyboard.press('Escape');
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Dialog nach Null-Total-Status geschlossen',
    });
    await clearIpcFaults(app);
    await page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }).click();
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    const tracksLongWave = {
      items: tracksShortFrames.items.map((track, index) => (
        index === 0 ? {...track, frames: 5760000} : track
      )),
      total: tracksShortFrames.total,
    };
    await ipcFault(app, {method: 'tracks.list', kind: 'response', value: tracksLongWave});
    await ipcFault(app, {
      method: 'media.peaks', kind: 'response', delayMs: 100,
      value: {min: [], max: [], frames: 5760000, rate: 48000},
    });
    await page.getByTestId('project-open').click();
    await page.locator('.wave').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(400);
    recordStep('wave-long-empty-peaks', 'ok');
    await page.locator('.app-header').getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }).click();
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});

    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: dirs.project});
    await ipcFault(app, {method: 'tracks.list', kind: 'response', value: tracksShortFrames});
    await ipcFault(app, {method: 'project.open', kind: 'transform', patch: {name: ''}});
    await ipcFault(app, {
      method: 'media.peaks', kind: 'response',
      value: {min: [0], max: [0.5], frames: 8, rate: 8000.000001},
    });
    await page.getByTestId('project-open').click();
    await page.locator('.wave').waitFor({state: 'visible', timeout: IMPORT_MS});
    await page.waitForTimeout(200);
    await waitFor(async () => (await page.locator('.app-header__sub').innerText()).trim() === '—', {
      timeoutMs: INTERACTION_MS, label: 'Leerer Projektname im Header als —',
    });
    recordStep('appheader-empty-project-name', 'ok');
    await page.locator('.wave').focus();
    await page.keyboard.press('+');
    await page.waitForTimeout(150);
    recordStep('wave-short-frames-clamp', 'ok');
    const currentSourceLabel = async () => {
      const activeRow = page.locator('.source-row.is-active');
      if (await activeRow.count() !== 1) return '';
      return (await activeRow.getAttribute('aria-label')) || (await activeRow.innerText()).trim();
    };
    const sourceBeforePrecision = await currentSourceLabel();
    await ipcFault(app, {
      method: 'media.peaks', kind: 'response', delayMs: 150,
      value: {min: [0], max: [0.5], frames: 48000, rate: 48000024},
    });
    await page.locator('.source-row').nth(1).click();
    await waitFor(async () => (await currentSourceLabel()) !== sourceBeforePrecision, {
      timeoutMs: INTERACTION_MS, label: 'Zweite Quelle für Tick-Clip-Rate aktiv',
    });
    await page.waitForTimeout(300);
    recordStep('wave-tick-clip-precision-rate', 'ok');
    await page.locator('.wave-actions').getByRole('button', {
      name: 'Auswahl aufheben', exact: true,
    }).click();
    await waitFor(async () => (await page.getByLabel('Start (Frame)').inputValue()) === '0', {
      timeoutMs: INTERACTION_MS, label: 'Auswahl-null Startwert 0',
    });
    await page.getByLabel('Ende (exklusiv)').fill('20');
    await waitFor(async () => (await page.getByLabel('Ende (exklusiv)').inputValue()) === '20', {
      timeoutMs: INTERACTION_MS, label: 'Ende ohne Vorauswahl gesetzt',
    });
    recordStep('center-selection-null-edit', 'ok');
    const waveBranchEl = page.locator('.wave');
    await waveBranchEl.focus();
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(100);
    await waveBranchEl.dblclick({position: {x: 300, y: 120}});
    await page.waitForTimeout(100);
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowRight');
    await waveBranchEl.dispatchEvent('wheel', {deltaY: -100, ctrlKey: true, clientX: 300});
    await waveBranchEl.dispatchEvent('wheel', {deltaY: 100, ctrlKey: true, clientX: 300});
    await waveBranchEl.dispatchEvent('wheel', {deltaY: 0, deltaX: 60, ctrlKey: false, clientX: 300});
    await waveBranchEl.dispatchEvent('wheel', {deltaY: 40, ctrlKey: false, clientX: 300});
    await page.keyboard.press('+');
    await page.keyboard.press('-');
    await page.keyboard.press('Alt+ArrowRight');
    await page.keyboard.press('Alt+ArrowLeft');
    await page.keyboard.press('PageDown');
    await page.keyboard.press('PageUp');
    await page.keyboard.press('Home');
    await page.keyboard.press('End');
    await page.waitForTimeout(200);
    recordStep('wave-interaction-branches', 'ok');
    await patchPlatformThrow(page, 'crypto', 'string');
    await page.getByTestId('render').click();
    await page.locator('.inline-error').filter({hasText: 'Render fehlgeschlagen'}).waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await restorePlatform(page, 'crypto');
    recordStep('center-render-nonerror-fallback', 'ok');
    const decisionCandidates = await page.evaluate(async () => {
      const res = await window.studio.call('candidates.list', {limit: 200, offset: 0});
      const items = Array.isArray(res?.items) ? res.items : [];
      return {
        preferred: items.find((c) => c.decision === 'unreviewed')
          ?? items.find((c) => c.decision !== 'accepted' && c.decision !== 'rejected') ?? null,
      };
    });
    const decisionName = decisionCandidates.preferred?.name ?? null;
    assert.ok(decisionName, 'Keine passende Variante für Entscheidungs-Fallbacks');
    await page.locator('.rr-panel .rr-row').filter({hasText: decisionName})
      .first().locator('.candidate-row__name').click();
    await waitFor(async () => (await page.locator('.candidate-detail__name').innerText().catch(() => ''))
      .includes(decisionName), {
      timeoutMs: INTERACTION_MS, label: 'Variante für Entscheidungs-Fallbacks aktiv',
    });
    const decisionAckBoxes = await page.locator('input[data-testid^="ack-"]').all();
    for (const box of decisionAckBoxes) {
      if (!(await box.isChecked())) await box.check();
    }
    await page.waitForTimeout(150);
    await patchPlatformThrow(page, 'crypto', 'string');
    await page.evaluate(() => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    });
    await page.keyboard.press('d');
    await page.waitForTimeout(250);
    await page.keyboard.press('s');
    await page.waitForTimeout(250);
    await page.getByTestId('accept').click();
    await page.waitForTimeout(350);
    await restorePlatform(page, 'crypto');
    recordStep('center-decision-nonerror-fallback', 'ok');
    await patchPlatformThrow(page, 'abort-controller', 'string');
    const playFallbackTransport = page.locator('.transport');
    await playFallbackTransport.locator('button').filter({hasText: 'Quelle hören'}).click();
    await page.waitForTimeout(150);
    await playFallbackTransport.locator('button').filter({hasText: 'Variante hören'}).click();
    await page.waitForTimeout(150);
    await playFallbackTransport.locator('button').filter({hasText: 'Loop'}).click();
    await page.waitForTimeout(250);
    await restorePlatform(page, 'abort-controller');
    recordStep('center-play-nonerror-fallbacks', 'ok');

    // Zweites, frisches Projekt: Namenspräfix ohne veröffentlichte Artefakte anwenden.
    await page.locator('.app-header').getByRole('button', {name: 'Projekt schließen', exact: true}).click();
    await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
    const projectTwo = join(runRoot, 'project-2');
    mkdirSync(projectTwo, {recursive: true});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: projectTwo});
    await ipcFault(app, {method: 'project.create', kind: 'response', value: {name: 'ungueltig'}});
    await page.getByTestId('project-create').click();
    await page.locator('.splash .inline-error').filter({
      hasText: 'Controller lieferte keine gültige Projekt-ID.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('project-create-invalid-id', 'ok');
    await clearIpcFaults(app);
    await waitFor(async () => await page.getByTestId('project-create').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Projekt anlegen nach Fehler bereit',
    });
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: projectTwo});
    await ipcFault(app, {method: 'project.create', kind: 'error', code: 'E2E_PROJECT_CREATE_FAIL'});
    await page.getByTestId('project-create').click();
    await page.locator('.splash .inline-error').filter({
      hasText: 'E2E_PROJECT_CREATE_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('project-create-error', 'ok');
    await clearIpcFaults(app);
    await waitFor(async () => await page.getByTestId('project-create').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Projekt anlegen nach Fehler bereit',
    });
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: projectTwo});
    await page.getByTestId('project-create').click();
    await page.locator('.app-shell').waitFor({state: 'visible', timeout: IMPORT_MS});
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: fixture});
    await page.getByTestId('import-files').click();
    await waitOrError(page, page.getByTestId('import-confirm').or(
      page.locator('.source-row').first()), {timeoutMs: IMPORT_MS, label: 'Import im frischen Projekt'});
    if (await page.getByTestId('import-confirm').count()) {
      await waitFor(async () => await page.getByTestId('import-confirm').isEnabled(), {
        timeoutMs: IMPORT_MS, label: 'Importbestätigung im frischen Projekt',
      });
      await page.getByTestId('import-confirm').click();
    }
    await waitOrError(page, page.locator('.source-row').first(), {
      timeoutMs: IMPORT_MS, label: 'Quelle im frischen Projekt',
    });
    await waitFor(async () => await page.getByTestId('render').isEnabled(), {
      timeoutMs: HEAVY_MS, intervalMs: 150, label: 'Render im frischen Projekt',
    });
    await page.getByTestId('render').click();
    await waitOrError(page, page.locator('.candidate-row').first(), {
      timeoutMs: HEAVY_MS, label: 'Kandidat im frischen Projekt',
    });
    await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
    const rqFresh = page.locator('.rq-modal');
    await rqFresh.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const namingFresh = rqFresh.locator('.rq-section').filter({hasText: 'Namenspräfix'}).first();
    await namingFresh.locator('input.rq-input').fill('FRESH');
    await namingFresh.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitFor(async () => await namingFresh.locator('.rq-table').count() > 0,
      {timeoutMs: INTERACTION_MS, label: 'Namenspräfix-Vorschau im frischen Projekt'});
    await namingFresh.locator('.inline-warn').waitFor({state: 'visible', timeout: INTERACTION_MS});
    const namingApplyFresh = namingFresh.getByRole('button', {name: 'Anwenden', exact: true});
    assert.equal(await namingApplyFresh.isEnabled(), false,
      'Namenspräfix muss bei veröffentlichtem Audioartefakt gesperrt bleiben');
    await rqFresh.locator('.modal__foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Auftragsdialog im frischen Projekt geschlossen',
    });
    recordStep('fresh-project-naming-locked', 'ok');

    // Whitebox-Guard-Pruefung: defensive Handler-Zweige, die ueber die reguläre
    // UI wegen disabled/Spiegelung nicht ausloesbar sind. Der Handler wird am
    // selben DOM-Control ueber React-Props aufgerufen; Zustandswechsel laufen
    // weiterhin ausschließlich durch die echte Komponente.
    const guardTarget = join(runRoot, 'whitebox-export-target');
    mkdirSync(guardTarget, {recursive: true});
    const guardWork = join(runRoot, 'whitebox-export-work');
    mkdirSync(guardWork, {recursive: true});
    const pushGuardTarget = async () => {
      await app.evaluate((_electron, payload) => {
        globalThis.__e2eQueue.push({paths: [payload.path]});
      }, {path: guardTarget});
    };

    if (await page.getByTestId('export').isDisabled()) {
      await invokeReactOnClick(page.getByTestId('export'), 'Export-Trigger ohne Annahme');
      const exportNoAccept = page.locator('.modal');
      await exportNoAccept.waitFor({state: 'visible', timeout: INTERACTION_MS});
      await invokeReactOnClick(exportNoAccept.locator('button').filter({hasText: /^Vorschau$/}),
        'Export-Vorschau ohne Ziel');
      await invokeReactOnClick(exportNoAccept.getByTestId('inspect-recovery'),
        'Export-Recovery-Status ohne Ziel');
      await invokeReactOnClick(exportNoAccept.getByTestId('confirm-export'),
        'Export bestätigen ohne Vorschau');
      recordStep('whitebox-export-run-guards', 'ok');
      await app.evaluate(() => globalThis.__e2eQueue.push({throw: 'E2E_EXPORT_TARGET_THROW'}));
      await exportNoAccept.locator('button', {hasText: 'Ziel wählen'}).click();
      await exportNoAccept.locator('.inline-error').filter({
        hasText: 'INTERNAL_ERROR',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      recordStep('whitebox-export-target-throw', 'ok');
      await pushGuardTarget();
      await exportNoAccept.locator('button', {hasText: 'Ziel wählen'}).click();
      await waitFor(async () => (await exportNoAccept.locator('.field__path').first().innerText())
        .includes(basename(guardTarget)), {
        timeoutMs: INTERACTION_MS, label: 'Whitebox-Exportziel gewählt',
      });
      const previewNoAccept = exportNoAccept.locator('button').filter({hasText: /^Vorschau$/});
      await waitFor(async () => await previewNoAccept.isDisabled(), {
        timeoutMs: INTERACTION_MS, label: 'Vorschau ohne akzeptierte Varianten deaktiviert',
      });
      await invokeReactOnClick(previewNoAccept, 'Vorschau ohne akzeptierte Varianten');
      await exportNoAccept.locator('.inline-error').filter({
        hasText: 'Keine akzeptierten Varianten ausgewählt.',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      recordStep('whitebox-export-no-accepted', 'ok');
      await exportNoAccept.locator('button[aria-label="Export schließen"]').click();
      await waitFor(async () => await page.locator('.modal').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Whitebox-Exportdialog ohne Annahme geschlossen',
      });
    }

    await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
    const rqWhite = page.locator('.rq-modal');
    await rqWhite.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const rqNamingEmpty = rqWhite.locator('.rq-section').filter({
      hasText: 'Namenspräfix',
    }).first();
    await ipcFault(app, {
      method: 'naming.preview', kind: 'response',
      value: {prefix: '', preview_hash: '', items: [], total: 0, limit: 200, offset: 0},
    });
    await rqNamingEmpty.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitFor(async () => await rqNamingEmpty.locator('.rq-empty').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Leere Namensvorschau für Anwenden-Guard',
    });
    await invokeReactOnClick(rqNamingEmpty.getByRole('button', {
      name: 'Anwenden', exact: true,
    }), 'Namenspräfix anwenden ohne Vorschau-Einträge');
    recordStep('whitebox-requests-naming-apply-without-preview', 'ok');
    const rqImportWhite = rqWhite.locator('.rq-section').first();
    const rqTextWhite = rqImportWhite.locator('.rq-text');
    await rqTextWhite.fill('');
    await invokeReactOnClick(rqImportWhite.getByRole('button', {
      name: 'Übernehmen', exact: true,
    }), 'Übernehmen ohne Vorschau');
    recordStep('whitebox-requests-commit-without-preview', 'ok');
    const rqParseWhite = rqImportWhite.getByRole('button', {name: 'Vorschau', exact: true});
    await waitFor(async () => await rqParseWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Request-Vorschau bei leerer Eingabe deaktiviert',
    });
    await invokeReactOnClick(rqParseWhite, 'Request-Vorschau mit leerer Eingabe');
    await rqWhite.locator('.inline-error').filter({
      hasText: 'EINGABE_LEER',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-requests-empty-input', 'ok');
    await rqImportWhite.getByRole('tab', {name: 'TXT', exact: true}).click();
    await rqTextWhite.fill('ID: E2E-TXT-75\nDateiname: `e2e-txt-75.wav`\n');
    await ipcFault(app, {method: 'request.parse', kind: 'transform', delayMs: 800});
    await rqParseWhite.click();
    await page.waitForTimeout(150);
    await invokeReactOnClick(rqWhite.locator('button[aria-label="Schließen"]').first(), 'Auftragsdialog schließen während busy');
    assert.equal(await rqWhite.count(), 1, 'Auftragsdialog schloss trotz busy');
    recordStep('requests-close-busy-guard', 'ok');
    await waitFor(async () => await rqImportWhite.locator('.rq-table-wrap').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Request-Vorschau',
    });
    await rqImportWhite.getByLabel('Warnungen bestätigt').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    const rqCommitWhite = rqImportWhite.getByRole('button', {name: 'Übernehmen', exact: true});
    await waitFor(async () => await rqCommitWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Request-Übernahme ohne Warnungsack deaktiviert',
    });
    await invokeReactOnClick(rqCommitWhite, 'Request-Übernahme ohne Warnungsack');
    await rqWhite.locator('.inline-error').filter({
      hasText: 'WARNUNGEN_BESTAETIGEN',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-requests-warning-ack', 'ok');
    const rqNamingWhite = rqWhite.locator('.rq-section').filter({
      hasText: 'Namenspräfix',
    }).first();
    await rqNamingWhite.locator('input.rq-input').fill('WHITE');
    await rqNamingWhite.getByRole('button', {name: 'Vorschau', exact: true}).click();
    await waitFor(async () => await rqNamingWhite.locator('.rq-table').count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Namensvorschau',
    });
    await rqNamingWhite.locator('.inline-warn').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    const rqApplyWhite = rqNamingWhite.getByRole('button', {name: 'Anwenden', exact: true});
    await waitFor(async () => await rqApplyWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Naming-Apply gesperrt',
    });
    await invokeReactOnClick(rqApplyWhite, 'Naming-Apply bei gesperrtem Artefakt');
    await rqWhite.locator('.inline-error').filter({
      hasText: 'NAMED_ARTIFACT_LOCKED',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-requests-naming-locked', 'ok');
    await rqWhite.locator('.modal__foot button').filter({hasText: 'Schließen'}).click();
    await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Requestdialog geschlossen',
    });

    await page.locator('.app-header').getByRole('button', {name: 'Loop', exact: true}).click();
    const loopWhite = page.locator('.lp-dialog');
    await loopWhite.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const loopBaseWhite = loopWhite.getByLabel('Basisname', {exact: true});
    const loopRenderWhite = loopWhite.getByTestId('loop-render');
    await loopBaseWhite.fill('');
    await waitFor(async () => await loopRenderWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Loop-Render mit leerem Basisnamen deaktiviert',
    });
    await invokeReactOnClick(loopRenderWhite, 'Loop-Render mit leerem Basisnamen');
    await loopWhite.locator('.inline-error').filter({
      hasText: 'Basisname erforderlich.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-loop-basename', 'ok');
    await loopBaseWhite.fill('whitebox-loop');
    await loopWhite.getByLabel('Start-Frame', {exact: true}).fill('0');
    await loopWhite.getByLabel('End-Frame (exklusiv)', {exact: true}).fill('1');
    await loopWhite.getByLabel('Crossfade-Frames für Render', {exact: true}).fill('1');
    await waitFor(async () => await loopRenderWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Loop-Render mit ungültigem Crossfade deaktiviert',
    });
    await invokeReactOnClick(loopRenderWhite, 'Loop-Render mit ungültigem Crossfade');
    await loopWhite.locator('.inline-error').filter({
      hasText: 'Crossfade-Länge muss',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-loop-crossfade', 'ok');
    const loopSourceName = (await page.locator('.source-row.is-active .source-row__name').innerText()).trim();
    const loopArtifactId = await page.evaluate(async ({name}) => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const found = (Array.isArray(res?.items) ? res.items : [])
        .find((item) => item.basename === name);
      return found ? found.artifact_id : null;
    }, {name: loopSourceName});
    assert.ok(loopArtifactId, 'Aktive Quelle für Loop-Vorschlag ohne Warnungen nicht gefunden');
    const loopProposalQuiet = await page.evaluate(async ({artifactId}) => {
      const res = await window.studio.call('loop.propose', {artifact_id: artifactId});
      return {...res, warnings: []};
    }, {artifactId: loopArtifactId});
    await ipcFault(app, {method: 'loop.propose', kind: 'response', value: loopProposalQuiet});
    await loopWhite.getByTestId('loop-propose').click();
    await loopWhite.locator('.lp-result').waitFor({state: 'visible', timeout: HEAVY_MS});
    await waitFor(async () => await loopWhite.locator('.lp-warn').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Loop-Vorschlag ohne Warnungen',
    });
    recordStep('whitebox-loop-no-warnings', 'ok');
    await page.locator('.lp-backdrop').click({position: {x: 5, y: 5}});
    await waitFor(async () => await page.locator('.lp-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Loopdialog geschlossen',
    });

    const rrWhite = page.locator('.rr-panel');
    const noMarksReject = rrWhite.locator('.rr-bulk__buttons button')
      .filter({hasText: 'Ablehnen (0)'}).first();
    await invokeReactOnClick(noMarksReject, 'RightRail Bulk ohne Markierung');
    await rrWhite.locator('.rr-bulk .inline-error').filter({
      hasText: 'Keine Variante markiert.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-rightrail-no-marks', 'ok');
    const bulkNoItemsRow = rrWhite.locator('.rr-row')
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    await bulkNoItemsRow.locator('.rr-row__mark input[type="checkbox"]').check();
    const bulkRejectWhite = rrWhite.locator('.rr-bulk__buttons button')
      .filter({hasText: 'Ablehnen ('}).first();
    await waitFor(async () => await bulkRejectWhite.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Bulkablehnung markiert',
    });
    await bulkRejectWhite.click();
    await rrWhite.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
    const clearMarksWhite = rrWhite.locator('.rr-bulk__mark-actions')
      .getByRole('button', {name: 'Leeren', exact: true});
    await waitFor(async () => await clearMarksWhite.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Leeren aktiv',
    });
    await invokeReactOnClick(clearMarksWhite, 'Leeren bei offener Bestätigung');
    await waitFor(async () => (await rrWhite.locator('.rr-bulk__head strong').innerText()).trim() === '0', {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Markierungen geleert',
    });
    const bulkConfirmNoItems = rrWhite.getByTestId('rr-bulk-confirm');
    await waitFor(async () => await bulkConfirmNoItems.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Bulk-Bestätigung ohne Markierung deaktiviert',
    });
    await invokeReactOnClick(bulkConfirmNoItems, 'Bulk-Bestätigung ohne markierte Varianten');
    await page.waitForTimeout(150);
    recordStep('whitebox-rightrail-apply-no-items', 'ok');
    await rrWhite.locator('.rr-confirm__foot button').filter({hasText: 'Abbrechen'}).click();
    await waitFor(async () => await rrWhite.locator('.rr-confirm').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Bulkbestaetigung (leer) geschlossen',
    });
    const warnRowWhite = rrWhite.locator('.rr-row')
      .filter({has: page.locator('.candidate-row__warn')})
      .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
    let acceptedViaBulkWhite = false;
    if (await warnRowWhite.count() > 0) {
      const warnBoxesWhite = await warnRowWhite.locator('.rr-warn-list input[type="checkbox"]').all();
      for (const cb of warnBoxesWhite) if (await cb.isChecked()) await cb.uncheck();
      await invokeReactOnClick(warnRowWhite.locator('.rr-action--ok').first(),
        'RightRail Einzelannahme mit offenen Warnungen');
      await page.locator('.toast--error').filter({
        hasText: 'Warnungen nicht bestätigt',
      }).first().waitFor({state: 'visible', timeout: INTERACTION_MS});
      recordStep('whitebox-rightrail-single-warning', 'ok');
      await warnRowWhite.locator('.rr-row__mark input[type="checkbox"]').check();
      const bulkAcceptWhite = rrWhite.locator('.rr-bulk__buttons button')
        .filter({hasText: 'Annehmen ('}).first();
      await waitFor(async () => await bulkAcceptWhite.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Whitebox-Bulkannahme markiert',
      });
      await bulkAcceptWhite.click();
      await rrWhite.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
      const bulkConfirmWhite = rrWhite.getByTestId('rr-bulk-confirm');
      await waitFor(async () => await bulkConfirmWhite.isDisabled(), {
        timeoutMs: INTERACTION_MS, label: 'Bulkannahme ohne Warnungsack deaktiviert',
      });
      await invokeReactOnClick(bulkConfirmWhite, 'Bulkannahme ohne Warnungsack');
      await rrWhite.locator('.rr-bulk .inline-error').filter({
        hasText: 'Alle Warnungen der ausgewählten Varianten müssen bestätigt werden.',
      }).waitFor({state: 'visible', timeout: INTERACTION_MS});
      recordStep('whitebox-rightrail-bulk-warning', 'ok');
      await rrWhite.locator('.rr-confirm__foot button').filter({hasText: 'Abbrechen'}).click();
      await waitFor(async () => await rrWhite.locator('.rr-confirm').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Whitebox-Bulkbestaetigung geschlossen',
      });
      for (const cb of await warnRowWhite.locator('.rr-warn-list input[type="checkbox"]').all()) {
        if (!(await cb.isChecked())) await cb.check();
      }
      await bulkAcceptWhite.click();
      await rrWhite.locator('.rr-confirm').waitFor({state: 'visible', timeout: INTERACTION_MS});
      const bulkConfirmAck = rrWhite.getByTestId('rr-bulk-confirm');
      await waitFor(async () => await bulkConfirmAck.isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Bulkannahme mit Warnungsack aktiv',
      });
      await bulkConfirmAck.click();
      await waitFor(async () => await rrWhite.locator('.rr-confirm').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Bulkannahme mit Warnungsack abgeschlossen',
      });
      await waitFor(async () => await page.getByTestId('export').isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Export nach Bulkannahme aktiv',
      });
      acceptedViaBulkWhite = true;
      recordStep('whitebox-rightrail-bulk-accept-warnings', 'ok');
    }

    if (!acceptedViaBulkWhite) {
      const whiteAcceptRow = rrWhite.locator('.rr-row')
        .filter({has: page.locator('.candidate-row:not(.is-rejected)')}).first();
      await whiteAcceptRow.locator('.candidate-row__name').click();
      await waitFor(async () => await page.locator('.candidate-row.is-active').count() === 1, {
        timeoutMs: INTERACTION_MS, label: 'Whitebox-Kandidat aktiv',
      });
      await acceptActiveCandidate('Whitebox-Kandidat akzeptierbar');
      await waitFor(async () => await page.getByTestId('export').isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Export nach Whitebox-Annahme aktiv',
      });
      recordStep('whitebox-accept-candidate', 'ok');
    }

    await page.getByTestId('export').click();
    const exportManagedWhite = page.locator('.modal');
    await exportManagedWhite.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportManagedWhite.locator('.seg__btn').filter({hasText: /^Verwaltet$/}).click();
    await pushGuardTarget();
    await exportManagedWhite.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportManagedWhite.locator('.field__path').first().innerText())
      .includes(basename(guardTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-verwaltetes Ziel gewählt',
    });
    const previewManagedWhite = exportManagedWhite.locator('button').filter({hasText: /^Vorschau$/});
    await waitFor(async () => await previewManagedWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Verwaltete Vorschau ohne Arbeitsverzeichnis deaktiviert',
    });
    await invokeReactOnClick(previewManagedWhite, 'Verwaltete Vorschau ohne Arbeitsverzeichnis');
    await exportManagedWhite.locator('.inline-error').filter({
      hasText: 'Arbeitsverzeichnis für verwaltetes Ziel fehlt.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-export-managed-no-work', 'ok');
    const inspectManagedWhite = exportManagedWhite.getByTestId('inspect-recovery');
    await waitFor(async () => await inspectManagedWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Statusprüfung ohne Arbeitsverzeichnis deaktiviert',
    });
    await invokeReactOnClick(inspectManagedWhite, 'Statusprüfung ohne Arbeitsverzeichnis');
    await page.waitForTimeout(150);
    recordStep('whitebox-export-inspect-no-work', 'ok');
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: guardWork});
    await exportManagedWhite.locator('button', {hasText: 'Arbeitsverzeichnis wählen'}).click();
    await waitFor(async () => (await exportManagedWhite.locator('.field__path').nth(1).innerText())
      .includes(basename(guardWork)), {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Arbeitsverzeichnis gewählt',
    });
    await waitFor(async () => await previewManagedWhite.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Verwaltete Vorschau mit Arbeitsverzeichnis aktiv',
    });
    await previewManagedWhite.click();
    await exportManagedWhite.locator('.preview-list').waitFor({
      state: 'visible', timeout: HEAVY_MS,
    });
    const managedAckWhite = exportManagedWhite.locator('label.check input').first();
    if (await managedAckWhite.count() && await managedAckWhite.isChecked()) {
      await managedAckWhite.uncheck();
    }
    const confirmManagedWhite = exportManagedWhite.getByTestId('confirm-export');
    await waitFor(async () => await confirmManagedWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Managed-Export ohne Ack deaktiviert',
    });
    await invokeReactOnClick(confirmManagedWhite, 'Managed-Export ohne Warnungsack');
    await exportManagedWhite.locator('.inline-error').filter({
      hasText: 'Bitte die Warnhinweise zum verwalteten Ziel bestätigen.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-export-managed-ack', 'ok');
    await exportManagedWhite.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Verwaltetdialog geschlossen',
    });

    await page.getByTestId('export').click();
    const exportZipWhite = page.locator('.modal');
    await exportZipWhite.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await exportZipWhite.locator('.seg__btn').filter({hasText: /^ZIP$/}).click();
    await pushGuardTarget();
    await exportZipWhite.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportZipWhite.locator('.field__path').first().innerText())
      .includes(basename(guardTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-ZIP-Ziel gewählt',
    });
    await exportZipWhite.locator('input[aria-label="ZIP-Dateiname"]').fill('a/b.zip');
    const previewZipWhite = exportZipWhite.locator('button').filter({hasText: /^Vorschau$/});
    await waitFor(async () => await previewZipWhite.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'ZIP-Vorschau bei ungültigem Namen deaktiviert',
    });
    await invokeReactOnClick(previewZipWhite, 'ZIP-Vorschau mit ungültigem Namen');
    await exportZipWhite.locator('.inline-error').filter({
      hasText: 'Ungültiger ZIP-Dateiname.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-export-zip-invalid', 'ok');
    await exportZipWhite.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-ZIPdialog geschlossen',
    });

    await page.getByTestId('export').click();
    const exportStartErrorWhite = page.locator('.modal');
    await exportStartErrorWhite.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await pushGuardTarget();
    await exportStartErrorWhite.locator('button', {hasText: 'Ziel wählen'}).click();
    await waitFor(async () => (await exportStartErrorWhite.locator('.field__path').first().innerText())
      .includes(basename(guardTarget)), {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Startfehler-Ziel gewählt',
    });
    const previewStartError = exportStartErrorWhite.locator('button').filter({hasText: /^Vorschau$/});
    await waitFor(async () => await previewStartError.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Vorschau für Export-Startfehler aktiv',
    });
    await previewStartError.click();
    await exportStartErrorWhite.locator('.preview-list').waitFor({
      state: 'visible', timeout: HEAVY_MS,
    });
    await ipcFault(app, {
      method: 'export.start', kind: 'error', code: 'E2E_EXPORT_START_FAIL',
    });
    await exportStartErrorWhite.getByTestId('confirm-export').click();
    await exportStartErrorWhite.locator('.inline-error').filter({
      hasText: 'E2E_EXPORT_START_FAIL',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-export-start-nonpending-error', 'ok');
    await exportStartErrorWhite.locator('button[aria-label="Export schließen"]').click();
    await waitFor(async () => await page.locator('.modal').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Startfehlerdialog geschlossen',
    });

    await page.getByTestId('revision-tools-trigger').click();
    const rvWhite = page.locator('.rv-dialog');
    await rvWhite.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rvWhite.getByLabel('Vorschlagziel').selectOption('new');
    const rvBaseWhite = rvWhite.getByLabel('Basisname');
    const longWhite = 'x'.repeat(200);
    await setNativeInputValue(rvBaseWhite, longWhite);
    await waitFor(async () => (await rvBaseWhite.inputValue()).length === 200, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Basisname gesetzt',
    });
    const rvCreateWhite = rvWhite.getByTestId('proposal-create');
    await waitFor(async () => await rvCreateWhite.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Proposal mit langem Basisnamen aktiv',
    });
    await rvCreateWhite.click();
    await rvWhite.locator('.inline-error').filter({
      hasText: 'Basisname zu lang.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-revision-long-base', 'ok');
    await rvBaseWhite.fill('whitebase');
    const rvPrefixWhite = rvWhite.getByLabel('Namenspräfix');
    await setNativeInputValue(rvPrefixWhite, longWhite);
    await waitFor(async () => (await rvPrefixWhite.inputValue()).length === 200, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Praefix gesetzt',
    });
    await rvCreateWhite.click();
    await rvWhite.locator('.inline-error').filter({
      hasText: 'Präfix zu lang.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-revision-long-prefix', 'ok');
    await rvWhite.locator('button[aria-label="Vorschlagsdialog schließen"]').click();
    await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Revisiondialog geschlossen',
    });

    await page.locator('.candidate-detail__actions')
      .getByRole('button', {name: 'Auswahl aufheben', exact: true}).click();
    await page.locator('.candidate-detail--empty').waitFor({
      state: 'visible', timeout: INTERACTION_MS,
    });
    await page.getByTestId('revision-tools-trigger').click();
    const rvNoCandidate = page.locator('.rv-dialog');
    await rvNoCandidate.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await rvNoCandidate.getByLabel('Vorschlagziel').selectOption('existing');
    const createNoCandidate = rvNoCandidate.getByTestId('proposal-create');
    await waitFor(async () => await createNoCandidate.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Proposal ohne Kandidat (existing) deaktiviert',
    });
    await invokeReactOnClick(createNoCandidate, 'Proposal existing ohne Kandidat');
    await rvNoCandidate.locator('.inline-error').filter({
      hasText: 'Für eine bestehende Variante zuerst rechts eine Variante wählen.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-revision-no-candidate', 'ok');
    await rvNoCandidate.locator('button[aria-label="Vorschlagsdialog schließen"]').click();
    await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Revisiondialog (ohne Kandidat) geschlossen',
    });

    await page.locator('.wave-actions').getByRole('button', {
      name: 'Auswahl aufheben', exact: true,
    }).click();
    await page.getByTestId('revision-tools-trigger').click();
    const rvNoSelection = page.locator('.rv-dialog');
    await rvNoSelection.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const saveNoSelection = rvNoSelection.getByTestId('draft-save');
    await waitFor(async () => await saveNoSelection.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Draft-Save ohne Auswahl deaktiviert',
    });
    await invokeReactOnClick(saveNoSelection, 'Draft-Save ohne Auswahl');
    await rvNoSelection.locator('.inline-error').filter({
      hasText: 'Kein Bereich gewählt – Start/Ende im Editor festlegen.',
    }).waitFor({state: 'visible', timeout: INTERACTION_MS});
    recordStep('whitebox-revision-save-no-selection', 'ok');
    const createNoSelection = rvNoSelection.getByTestId('proposal-create');
    await waitFor(async () => await createNoSelection.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Proposal ohne Auswahl deaktiviert',
    });
    await invokeReactOnClick(createNoSelection, 'Proposal ohne Auswahl');
    await page.waitForTimeout(200);
    recordStep('whitebox-revision-create-no-selection', 'ok');
    await rvNoSelection.locator('button[aria-label="Vorschlagsdialog schließen"]').click();
    await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Whitebox-Revisiondialog (ohne Auswahl) geschlossen',
    });
    const playSourceNoSelection = page.getByTestId('play');
    await playSourceNoSelection.click();
    await page.waitForTimeout(300);
    const stopNoSelection = page.getByLabel('Stopp');
    if (await stopNoSelection.isEnabled()) await stopNoSelection.click();
    recordStep('centerview-play-source-no-selection', 'ok');

    const wav44Path = join(runRoot, 'e2e-44100-noise.wav');
    const wav44Rate = 44100;
    const wav44Samples = wav44Rate;
    const wav44 = Buffer.alloc(44 + wav44Samples * 2);
    wav44.write('RIFF', 0);
    wav44.writeUInt32LE(36 + wav44Samples * 2, 4);
    wav44.write('WAVE', 8);
    wav44.write('fmt ', 12);
    wav44.writeUInt32LE(16, 16);
    wav44.writeUInt16LE(1, 20);
    wav44.writeUInt16LE(1, 22);
    wav44.writeUInt32LE(wav44Rate, 24);
    wav44.writeUInt32LE(wav44Rate * 2, 28);
    wav44.writeUInt16LE(2, 32);
    wav44.writeUInt16LE(16, 34);
    wav44.write('data', 36);
    wav44.writeUInt32LE(wav44Samples * 2, 40);
    let wav44Seed = 0x12345678;
    for (let i = 0; i < wav44Samples; i += 1) {
      wav44Seed = (Math.imul(wav44Seed, 1664525) + 1013904223) >>> 0;
      const sample = ((wav44Seed >>> 16) & 0xffff) - 32768;
      // -12 dBFS: volle 16-Bit-Aussteuerung wuerde beim 48-kHz-Resampling die
      // PCM-Grenze ueberschreiten und vom Produkt korrekt mit OVER_RANGE
      // abgelehnt; hier soll der Rate-/Crossfade-Pfad geprueft werden.
      wav44.writeInt16LE(Math.round(sample * 0.25), 44 + i * 2);
    }
    writeFileSync(wav44Path, wav44);
    const preflight44 = page.getByTestId('import-preflight');
    if (!(await preflight44.isChecked())) await preflight44.check();
    await app.evaluate((_electron, payload) => {
      globalThis.__e2eQueue.push({paths: [payload.path]});
    }, {path: wav44Path});
    await page.getByTestId('import-files').click();
    const import44Confirm = page.getByTestId('import-confirm');
    await import44Confirm.waitFor({state: 'visible', timeout: IMPORT_MS});
    await waitFor(async () => await import44Confirm.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: '44,1-kHz-Import bestätigbar',
    });
    await import44Confirm.click();
    const source44 = page.locator('.source-row').filter({hasText: 'e2e-44100-noise.wav'});
    await source44.waitFor({state: 'visible', timeout: IMPORT_MS});
    await source44.click();
    await waitFor(async () => (await page.locator('.source-row.is-active').innerText())
      .includes('e2e-44100-noise.wav'), {
      timeoutMs: INTERACTION_MS, label: '44,1-kHz-Quelle aktiv',
    });
    const importedRate44 = await page.evaluate(async (name) => {
      const res = await window.studio.call('tracks.list', {limit: 200, offset: 0});
      const found = (Array.isArray(res?.items) ? res.items : [])
        .find((track) => track.basename === name);
      return found ? found.rate : null;
    }, 'e2e-44100-noise.wav');
    assert.equal(importedRate44, 44100, '44,1-kHz-Quelle nicht mit 44100 Hz importiert');
    await page.locator('.app-header').getByRole('button', {name: 'Loop', exact: true}).click();
    const loop44 = page.locator('.lp-dialog');
    await loop44.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const crossfade44 = loop44.getByLabel('Crossfade-Frames für Render', {exact: true});
    await waitFor(async () => (await crossfade44.inputValue()) === '1103', {
      timeoutMs: INTERACTION_MS, label: 'Default-Crossfade bei 44,1 kHz',
    });
    await loop44.getByLabel('Namenspräfix', {exact: true}).fill('e2e44');
    recordStep('loop-44100-prefix', 'ok');
    const loop44Render = loop44.getByTestId('loop-render');
    await waitFor(async () => await loop44Render.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Loop-Render 44,1 kHz aktiv',
    });
    await loop44Render.click();
    await waitOrError(page, loop44.locator('.lp-success'), {
      timeoutMs: HEAVY_MS, label: 'Loop-Erfolg bei 44,1 kHz',
    });
    recordStep('loop-44100-render', 'ok');
    await loop44.getByRole('button', {name: 'Loop-Dialog schließen', exact: true}).click();
    await waitFor(async () => await page.locator('.lp-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: '44,1-kHz-Loopdialog geschlossen',
    });

    // Unmount-Race: zwei verzögerte proposal.list-Antworten (Erfolg/Fehler)
    // und zwei verzögerte candidates.list-Antworten (Store/RightRail) bleiben
    // bis nach dem Projekt-Schließen in Flug. Die Komponenten müssen die
    // Antworten nach dem Unmount verwerfen statt State zu aktualisieren.
    await ipcFault(app, {
      method: 'proposal.list', kind: 'response', delayMs: 6000,
      value: {candidate_id: 'race-candidate', proposals: [], state_version: 1},
    });
    await page.getByTestId('revision-tools-trigger').click();
    const rvRace = page.locator('.rv-dialog');
    await rvRace.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const rvRaceRefresh = rvRace.locator('.rv-headrow button').filter({hasText: 'Aktualisieren'});
    await waitFor(async () => await rvRaceRefresh.isDisabled(), {
      timeoutMs: INTERACTION_MS, label: 'Revision-Race: automatischer Listenabruf läuft',
    });
    await ipcFault(app, {
      method: 'proposal.list', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_PROPOSAL_FAIL',
    });
    await invokeReactOnClick(rvRaceRefresh, 'Revision-Refresh während laufendem Laden');
    recordStep('race-revision-requests-pending', 'ok');
    const rvRaceClose = rvRace.getByRole('button', {name: 'Vorschlagsdialog schließen', exact: true});
    await waitFor(async () => await rvRaceClose.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Revision-Race-Dialog schließbar',
    });
    await rvRaceClose.click();
    await waitFor(async () => await page.locator('.rv-dialog').count() === 0, {
      timeoutMs: INTERACTION_MS, label: 'Revision-Race-Dialog geschlossen',
    });

    await ipcFault(app, {
      method: 'candidates.list', kind: 'response', delayMs: 6000,
      value: {items: [], total: 0, counts: {total: 0, open: 0, accepted: 0, rejected: 0, deferred: 0}},
    });
    await ipcFault(app, {
      method: 'candidates.list', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_CANDIDATES_FAIL',
    });
    const rrRaceRefresh = page.getByRole('button', {name: 'Varianten aktualisieren', exact: true});
    await waitFor(async () => await rrRaceRefresh.isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'RightRail-Race-Refresh bereit',
    });
    await rrRaceRefresh.click();
    recordStep('race-rightrail-requests-pending', 'ok');

    const raceSourceOne = page.locator('.source-row:not(.is-active)').first();
    await waitFor(async () => await raceSourceOne.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Quellenwechsel-Race: erste Quelle vorhanden',
    });
    await ipcFault(app, {
      method: 'media.peaks', kind: 'response', delayMs: 6000,
      value: {min: [], max: [], frames: 1},
    });
    await invokeReactOnClick(raceSourceOne, 'Quellenwechsel für Peaks-Race (Erfolg)');
    const raceSourceTwo = page.locator('.source-row:not(.is-active)').first();
    await waitFor(async () => await raceSourceTwo.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Quellenwechsel-Race: zweite Quelle vorhanden',
    });
    await ipcFault(app, {
      method: 'media.peaks', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_PEAKS_FAIL',
    });
    await invokeReactOnClick(raceSourceTwo, 'Quellenwechsel für Peaks-Race (Fehler)');
    recordStep('race-peaks-requests-pending', 'ok');

    await page.getByTestId('batch-trigger').click();
    const batchExitDialog = page.locator('.bt-dialog');
    await batchExitDialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
    const batchExitTrack = batchExitDialog.locator(
      '.bt-list .bt-row:not(.bt-row--head) input[type="checkbox"]').first();
    await waitFor(async () => await batchExitTrack.count() > 0, {
      timeoutMs: INTERACTION_MS, label: 'Batch-Quelle für Projekt-Schließen geladen',
    });
    await batchExitTrack.check();
    await waitFor(async () => await batchExitDialog.getByTestId('batch-start').isEnabled(), {
      timeoutMs: INTERACTION_MS, label: 'Batch-Start für Projekt-Schließen aktiv',
    });
    const btTrackReload = batchExitDialog.getByRole('button', {name: 'Neu laden', exact: true});
    const btHistoryReload = batchExitDialog.getByRole('button', {name: 'Aktualisieren', exact: true});
    await ipcFault(app, {
      method: 'tracks.list', kind: 'response', delayMs: 6000,
      value: {items: [], total: 0},
    });
    await btTrackReload.click();
    await ipcFault(app, {
      method: 'tracks.list', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_TRACKS_FAIL',
    });
    await invokeReactOnClick(btTrackReload, 'Batch-Quellen-Reload während laufendem Laden');
    await ipcFault(app, {
      method: 'batch.list', kind: 'response', delayMs: 6000,
      value: {batches: [], total: 0},
    });
    await btHistoryReload.click();
    await ipcFault(app, {
      method: 'batch.list', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_BATCHES_FAIL',
    });
    await btHistoryReload.click();
    recordStep('race-batch-list-requests-pending', 'ok');
    await ipcFault(app, {
      method: 'batch.create', kind: 'response',
      value: {batch_id: 'e2e-exit-batch', state: 'draft'},
    });
    await ipcFault(app, {
      method: 'batch.start', kind: 'response',
      value: {batch_id: 'e2e-exit-batch', state: 'running'},
    });
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true,
      value: {
        batch_id: 'e2e-exit-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await batchExitDialog.getByTestId('batch-start').click();
    await batchExitDialog.locator('.bt-status .bt-state').filter({
      hasText: 'Läuft',
    }).first().waitFor({state: 'visible', timeout: HEAVY_MS});
    await page.waitForTimeout(1000);
    await clearIpcFaults(app);
    await ipcFault(app, {
      method: 'batch.status', kind: 'response', persistent: true, delayMs: 6000,
      value: {
        batch_id: 'e2e-exit-batch', state: 'running', total: 1, succeeded: 0, failed: 0,
        items: [],
      },
    });
    await page.waitForTimeout(1400);
    await ipcFault(app, {
      method: 'editor.get_draft', kind: 'response', delayMs: 6000,
      value: {draft: null},
    });
    await invokeReactOnClick(page.getByTestId('revision-tools-trigger'), 'Revision-Race öffnen');
    const rvUnmountRace = page.locator('.rv-dialog');
    await rvUnmountRace.waitFor({state: 'visible', timeout: INTERACTION_MS});
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-reset'), 'Revision-Race: Reset ohne geladenen Draft');
    await ipcFault(app, {
      method: 'editor.get_draft', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_DRAFT_FAIL',
    });
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-load'), 'Revision-Race: zweiter Draft-Load');
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-load'), 'Revision-Race: dritter Draft-Load');
    await ipcFault(app, {
      method: 'editor.save_draft', kind: 'response', delayMs: 6000,
      value: {
        draft_id: 'e2e-race-draft', assignment_id: 'e2e-race-assignment',
        track_id: 'e2e-race-track', start_frame: 0, end_frame_exclusive: 10,
        state_version: 1, candidate_id: null, base_revision_id: null, loop: null,
      },
    });
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-save'), 'Revision-Race: erster Save');
    await ipcFault(app, {
      method: 'editor.save_draft', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_SAVE_FAIL',
    });
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-save'), 'Revision-Race: zweiter Save');
    await page.waitForTimeout(250);
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-save'), 'Revision-Race: realer Save für Draft');
    await rvUnmountRace.locator('.rv-meta').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await ipcFault(app, {
      method: 'editor.reset', kind: 'response', delayMs: 6000,
      value: {deleted: true, draft_id: 'e2e-race-draft'},
    });
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-reset'), 'Revision-Race: erster Reset');
    await ipcFault(app, {
      method: 'editor.reset', kind: 'error', delayMs: 6000,
      code: 'E2E_RACE_RESET_FAIL',
    });
    await invokeReactOnClick(rvUnmountRace.getByTestId('draft-reset'), 'Revision-Race: zweiter Reset');
    recordStep('race-revision-draft-requests-pending', 'ok');
    const rvRaceCloseBusy = rvUnmountRace.getByRole('button', {name: 'Vorschlagsdialog schließen', exact: true});
    await invokeReactOnClick(rvRaceCloseBusy, 'Revision-Race: Schließen während busy');
    await invokeReactOnClick(page.getByRole('button', {
      name: 'Projekt schließen', exact: true,
    }), 'Projekt schließen bei aktivem Batch-Poll-Timer');
    await page.locator('.splash').waitFor({state: 'visible', timeout: HEAVY_MS});
    recordStep('batch-unmount-on-project-close', 'ok');
    await clearIpcFaults(app);
    await page.waitForTimeout(7000);
    recordStep('race-unmount-responses-settled', 'ok');

    const fatal = pageErrors.filter((e) => !/NotAllowedError|play\(\) request|interrupted by a call/i.test(e.message));
    assert.deepEqual(fatal, [], 'Renderer-Fehler: ' + JSON.stringify(fatal));
    log('screenshots', {dir: dirs.shots});
    log('pageerrors', {dir: dirs.logs, list: pageErrors});
  } catch (e) {
    failure = e;
    // Sofortiger Screenshot + begrenzter Seitentext + pageErrors fuer ehrliche Fehlerdiagnose.
    if (page) {
      try {
        failureShot = join(dirs.shots, '99-failure.png');
        await page.screenshot({path: failureShot, fullPage: true, timeout: 10000, animations: 'disabled'});
      } catch (shotErr) {
        log('failure-shot-fehler', {message: String(shotErr?.message || shotErr)});
      }
      try {
        const bodyText = await page.evaluate(() => (document.body && document.body.innerText) || '');
        const bounded = bodyText.slice(0, 1300);
        log('failure-body', {length: bodyText.length, text: bounded});
        writeFileSync(join(dirs.logs, 'failure-body.txt'), bounded);
      } catch (bodyErr) {
        log('failure-body-fehler', {message: String(bodyErr?.message || bodyErr)});
      }
      log('failure-pageerrors', {list: pageErrors});
    }
    log('failure-steps', {steps: stepOutcomes});
    if (pageErrors.length > 0) {
      log('renderer-errors-waehrend-fehlers', {count: pageErrors.length, list: pageErrors});
    }
    throw e;
  } finally {
    try { writeFileSync(join(dirs.logs, 'pageerrors.json'), JSON.stringify(pageErrors, null, 2)); } catch { /* ignore */ }
    try { writeFileSync(join(dirs.logs, 'steps.json'), JSON.stringify(stepOutcomes, null, 2)); } catch { /* ignore */ }
    if (collectCoverage && page) {
      try {
        const istanbul = await page.evaluate(() => globalThis.__coverage__ || null);
        if (istanbul) {
          writeFileSync(join(dirs.logs, 'istanbul-coverage.json'), JSON.stringify(istanbul));
          log('istanbul-coverage-written', {files: Object.keys(istanbul).length, dir: dirs.logs});
        }
      } catch (istanbulErr) {
        log('istanbul-coverage-error', {message: String(istanbulErr?.message || istanbulErr)});
      }
    }
    if (collectCoverage && coverageStarted && page) {
      try {
        const coverage = await page.coverage.stopJSCoverage();
        writeFileSync(join(dirs.logs, 'v8-coverage.json'), JSON.stringify(coverage));
        log('coverage-written', {entries: coverage.length, dir: dirs.logs});
      } catch (coverageErr) {
        log('coverage-error', {message: String(coverageErr?.message || coverageErr)});
      }
    }
    if (app) {
      try { await app.close(); } catch (err) {
        log('close-fallback', {message: String(err?.message || err)});
        try { app.process()?.kill('SIGKILL'); } catch { /* ignore */ }
      }
    }
    log('artefakte', {runRoot, shots: dirs.shots, logs: dirs.logs, failure: failure ? String(failure.message || failure) : null, failureShot, steps: stepOutcomes.length, pageErrorCount: pageErrors.length});
  }
});
