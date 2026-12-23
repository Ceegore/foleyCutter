// QA Plan 2: Blackspot-Systempruefung ausserhalb der Coverage-getriebenen Plan-1-Suite.
// Echte Electron-App, echte Projektdateien, echter Neustart; keine Coverage-Instrumentierung.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync} from 'node:fs';
import {join, resolve, dirname, basename} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '..', '..', '..');
const INTERACTION_MS = 15000;
// Start bis zum ersten Fenster: wie im Journey-Harness, ueber der Wartezeit der App.
const START_MS = 240000;
const IMPORT_MS = 30000;
const HEAVY_MS = 60000;

function log(step, extra) {
  let tail = '';
  try { tail = extra === undefined ? '' : ' ' + JSON.stringify(extra); } catch { tail = ''; }
  process.stderr.write(`[plan2 ${new Date().toISOString()}] ${step}${tail}\n`);
}
function toolPath(name) {
  const raw = JSON.parse(readFileSync(join(REPO, '.local', 'tools.json'), 'utf8'));
  const hit = raw[name] || (raw.tools && raw.tools[name]);
  const p = (hit && (hit.path || hit.exe)) || '';
  if (typeof p !== 'string' || !p) throw new Error(`tools.json: ${name}.path fehlt`);
  return resolve(REPO, p);
}
function ffmpegFixture(ffmpeg, target) {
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
function listFiles(dir) {
  if (!existsSync(dir)) return [];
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
function copyDir(src, dst) {
  mkdirSync(dst, {recursive: true});
  for (const e of readdirSync(src, {withFileTypes: true})) {
    const s = join(src, e.name);
    const d = join(dst, e.name);
    if (e.isDirectory()) copyDir(s, d);
    else if (e.isFile()) copyFileSync(s, d);
  }
}
function waitFor(fn, {timeoutMs = INTERACTION_MS, intervalMs = 100, label = 'wait'} = {}) {
  return new Promise((res, rej) => {
    const t0 = Date.now();
    let inFlight = false;
    const tick = async () => {
      if (inFlight) return;
      inFlight = true;
      try {
        const v = await fn();
        if (v) { res(v); return; }
        if (Date.now() - t0 > timeoutMs) { rej(new Error(`${label} Zeitueberschreitung (${timeoutMs} ms)`)); return; }
        setTimeout(() => { inFlight = false; tick(); }, intervalMs);
      } catch (err) {
        inFlight = false;
        if (Date.now() - t0 > timeoutMs) { rej(err); return; }
        setTimeout(tick, intervalMs);
      }
    };
    tick();
  });
}
async function installQueue(app) {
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
  }, {queue: []});
}
async function pushQueue(app, entry) {
  await app.evaluate((_electron, e) => { globalThis.__e2eQueue.push(e); }, entry);
}
async function launchApp({userData, tmpDir, pageErrors}) {
  const {_electron: electron} = await import('playwright-core');
  const electronExe = resolve(REPO, 'node_modules', 'electron', 'dist', 'electron.exe');
  assert.equal(existsSync(electronExe), true, `Electron fehlt: ${electronExe}`);
  const env = {...process.env, FOLEY_E2E: '1', FOLEY_E2E_NO_TELEMETRY: '1', FOLEY_LANG: 'de', TEMP: tmpDir, TMP: tmpDir};
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.FOLEY_E2E_COVERAGE;
  delete env.FOLEY_RENDERER_ISTANBUL;
  const app = await electron.launch({
    executablePath: electronExe, cwd: REPO,
    args: ['.', `--user-data-dir=${userData}`, '--disable-gpu',
      // Wiedergabe gegen eine Uhr statt gegen das Standardgeraet (siehe journey.e2e.mjs).
      '--disable-audio-output'],
    env, timeout: 60000,
  });
  // Das Fenster erscheint erst nach dem "hello" der Engine; die App wartet darauf bis zu
  // drei Minuten (main/index.mjs). Schlaegt der Start fehl, muss die App hier beendet
  // werden: der Aufrufer hat sie noch nicht in der Hand, und ein offenes Electron haelt
  // den Testlauf sonst endlos am Leben.
  try {
    await installQueue(app);
    const page = await app.firstWindow({timeout: START_MS});
    page.on('pageerror', (err) => pageErrors.push(String(err?.message || err)));
    await page.locator('.splash').waitFor({state: 'visible', timeout: INTERACTION_MS});
    await waitFor(async () => await page.getByTestId('project-create').isEnabled(), {
      timeoutMs: START_MS, label: 'Splash verbunden',
    });
    return {app, page};
  } catch (err) {
    try { await app.close(); } catch { try { app.process()?.kill(); } catch { /* schon beendet */ } }
    throw err;
  }
}
async function createProject(page, app, dir) {
  await pushQueue(app, {paths: [dir]});
  await page.getByTestId('project-create').click();
  await page.getByTestId('import-files').waitFor({state: 'visible', timeout: IMPORT_MS});
  await waitFor(async () => await page.getByTestId('import-files').isEnabled(), {
    timeoutMs: IMPORT_MS, label: 'Importansicht nach Projektanlage',
  });
}
async function importDirect(page, app, file, expectedName) {
  const preflight = page.getByTestId('import-preflight');
  if (await preflight.isChecked()) await preflight.uncheck();
  await pushQueue(app, {paths: [file]});
  await page.getByTestId('import-files').click();
  await waitFor(async () => {
    const rows = await page.locator('.source-row').allInnerTexts();
    return rows.some((t) => t.includes(expectedName));
  }, {timeoutMs: IMPORT_MS, label: `Import ${expectedName}`});
  await waitFor(async () => await page.getByTestId('import-files').isEnabled(), {
    timeoutMs: IMPORT_MS, label: 'Import abgeschlossen',
  });
}
async function renderCandidate(page) {
  await waitFor(async () => await page.getByTestId('render').isEnabled(), {
    timeoutMs: HEAVY_MS, label: 'Render auswaehlbar',
  });
  await page.getByTestId('render').click();
  await page.locator('.candidate-row').first().waitFor({state: 'visible', timeout: HEAVY_MS});
  await waitFor(async () => await page.locator('.candidate-row').count() >= 1, {
    timeoutMs: HEAVY_MS, label: 'Kandidatenzeile nach Render',
  });
}
async function closeProject(page) {
  const btn = page.locator('.app-header').getByRole('button', {name: 'Projekt schließen', exact: true});
  await waitFor(async () => await btn.isEnabled(), {timeoutMs: HEAVY_MS, label: 'Projekt schließen aktiv'});
  await btn.click();
  await page.locator('.splash').waitFor({state: 'visible', timeout: IMPORT_MS});
}
async function auditA11y(page, label) {
  return page.evaluate((scopeLabel) => {
    const visible = (el) => {
      const r = el.getBoundingClientRect();
      const st = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none';
    };
    const labelOf = (el) => {
      const aria = el.getAttribute('aria-label');
      if (aria && aria.trim()) return aria.trim();
      if (el.id) {
        const forLabel = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (forLabel && forLabel.textContent.trim()) return forLabel.textContent.trim();
      }
      const wrap = el.closest('label');
      if (wrap && wrap.textContent.trim()) return wrap.textContent.trim();
      const title = el.getAttribute('title');
      if (title && title.trim()) return title.trim();
      const text = el.tagName === 'BUTTON' || el.getAttribute('role') === 'button' ? el.textContent : '';
      if (text && text.trim()) return text.trim();
      const placeholder = el.getAttribute('placeholder');
      if (placeholder && placeholder.trim()) return placeholder.trim();
      return '';
    };
    const interactive = [...document.querySelectorAll('button, input:not([type="hidden"]), select, textarea, a[href], [role="button"]')]
      .filter(visible);
    const missing = interactive.filter((el) => !labelOf(el)).map((el) => ({
      tag: el.tagName,
      type: el.getAttribute('type') || '',
      cls: String(el.className || '').slice(0, 100),
      text: (el.textContent || '').trim().slice(0, 80),
    }));
    const dialogs = [...document.querySelectorAll('[role="dialog"]')].filter(visible).map((d) => ({
      modal: d.getAttribute('aria-modal'),
      labelled: !!(d.getAttribute('aria-labelledby') || d.getAttribute('aria-label')),
      cls: String(d.className || '').slice(0, 80),
    }));
    return {scopeLabel, missing, dialogs, activeTag: document.activeElement ? document.activeElement.tagName : null};
  }, label);
}
async function assertA11y(page, label) {
  const a = await auditA11y(page, label);
  assert.deepEqual(a.missing, [], `${label}: interaktive Elemente ohne zugaenglichen Namen: ${JSON.stringify(a.missing)}`);
  for (const d of a.dialogs) {
    assert.equal(d.modal, 'true', `${label}: Dialog ohne aria-modal=true: ${d.cls}`);
    assert.equal(d.labelled, true, `${label}: Dialog ohne aria-label/labelledby: ${d.cls}`);
  }
  return a;
}

test('plan2: Blackspot-Systempruefung (B1-B11)', {timeout: 1500000}, async () => {
  const stamp = new Date().toISOString().replace(/[:.]/g, '-') + '-' + randomUUID().slice(0, 8);
  const runRoot = join(REPO, '.local', `plan2-${stamp}`);
  const dirs = {
    run: runRoot,
    userData: join(runRoot, 'userdata'),
    tmp: join(runRoot, 'tmp'),
    input: join(runRoot, 'input'),
    shots: join(runRoot, 'shots'),
    persist: join(runRoot, 'Projekt Prüfung 音'),
    referenz: join(runRoot, 'Projekt Prüfung 音 — Referenz und Blackspot mit sehr langem Projektnamen 2026'),
    missing: join(runRoot, 'nicht-vorhandenes-projekt'),
    corrupt: join(runRoot, 'Projekt Defekt'),
    lockUserData: join(runRoot, 'userdata-lock'),
  };
  for (const p of Object.values(dirs)) {
    if (p === dirs.corrupt) continue;
    mkdirSync(p, {recursive: true});
  }
  const fixture = join(dirs.input, 'foley-plan2.mkv');
  const refFixture = join(dirs.input, 'Geräusch Prüfung — sehr langer Referenzdateiname für den Import 2026.mkv');
  ffmpegFixture(toolPath('ffmpeg'), fixture);
  copyFileSync(fixture, refFixture);

  const steps = [];
  const pageErrors = [];
  const apps = [];
  let currentPage = null;
  let failure = null;
  let failureShot = null;
  const step = async (name, fn) => {
    try {
      await fn();
      steps.push({name, outcome: 'ok', at: new Date().toISOString()});
      log('step-ok', {name});
    } catch (err) {
      steps.push({name, outcome: 'fail', error: String(err?.stack || err), at: new Date().toISOString()});
      log('step-fail', {name, error: String(err?.message || err)});
      throw err;
    }
  };
  const patchMedia = async (page) => {
    await page.evaluate(() => {
      const proto = HTMLMediaElement.prototype;
      const orig = proto.play;
      globalThis.__plan2PlayCalls = 0;
      globalThis.__plan2Audio = null;
      proto.play = function patched(...a) {
        globalThis.__plan2PlayCalls += 1;
        if (!globalThis.__plan2Audio) globalThis.__plan2Audio = this;
        return orig.apply(this, a);
      };
    });
  };

  log('run', {root: runRoot});

  try {
    // ---------- App 1: B1/B2 + Persistenz-Projekt anlegen ----------
    let {app, page} = await launchApp({userData: dirs.userData, tmpDir: dirs.tmp, pageErrors});
    apps.push(app);
    currentPage = page;
    await patchMedia(page);

    await step('B1BridgeMissing', async () => {
      const before = app.windows().length;
      const extraErrors = [];
      await app.evaluate(async ({BrowserWindow, session}) => {
        const ses = session.fromPartition('persist:studio');
        const w = new BrowserWindow({width: 900, height: 600, show: false, backgroundColor: '#111315', webPreferences: {
          session: ses, sandbox: true, contextIsolation: true, nodeIntegration: false, webSecurity: true, spellcheck: false,
        }});
        await w.loadURL('app://studio/index.html');
        w.showInactive();
      });
      let extra = null;
      await waitFor(() => {
        extra = app.windows().find((p) => p !== page) || null;
        return extra;
      }, {timeoutMs: INTERACTION_MS, label: 'Bridge-missing-Fenster'});
      extra.on('pageerror', (err) => extraErrors.push(String(err?.message || err)));
      await extra.locator('.boot-error').waitFor({state: 'visible', timeout: INTERACTION_MS});
      const txt = await extra.locator('.boot-error').innerText();
      // Ohne Bruecke kennt das Fenster die gewaehlte Sprache nicht und zeigt die Vorgabe Englisch.
      assert.match(txt, /desktop bridge is not available/i, 'Boot-Fehlertext der fehlenden Bruecke');
      await extra.close();
      await waitFor(() => app.windows().length === before, {timeoutMs: INTERACTION_MS, label: 'Bridge-missing-Fenster geschlossen'});
      assert.deepEqual(extraErrors, [], 'Bridge-missing-Fenster ohne uncaught PageError');
      assert.equal(await page.locator('.splash').isVisible(), true, 'Hauptfenster nach B1 weiter sichtbar');
    });

    await step('B2IpcBoundary', async () => {
      const r = await page.evaluate(async () => {
        const out = {};
        const tryCall = async (name, method, params) => {
          try {
            await window.studio.call(method, params);
            out[name] = {ok: true};
          } catch (e) {
            out[name] = {ok: false, isError: e instanceof Error, message: String(e?.message || e), code: String(e?.code || '')};
          }
        };
        out.studioFrozen = Object.isFrozen(window.studio);
        const desc = Object.getOwnPropertyDescriptor(window, 'studio');
        out.studioDescriptor = desc ? {writable: desc.writable, configurable: desc.configurable} : null;
        out.requireType = typeof window.require;
        out.processType = typeof window.process;
        await tryCall('unknown', 'does.not.exist', {});
        await tryCall('badLimit', 'candidates.list', {limit: 0, offset: 0});
        await tryCall('negativeOffset', 'candidates.list', {limit: 1, offset: -1});
        await tryCall('openMissing', 'project.open', {});
        await tryCall('peaksBad', 'media.peaks', {assignment_id: 'x', start_frame: -1, end_frame_exclusive: 2, bins: 0});
        return out;
      });
      assert.equal(r.studioFrozen, true, 'window.studio ist frozen');
      assert.equal(r.studioDescriptor && r.studioDescriptor.writable, false, 'window.studio nicht ueberschreibbar');
      assert.equal(r.studioDescriptor && r.studioDescriptor.configurable, false, 'window.studio nicht konfigurierbar');
      for (const k of ['unknown', 'badLimit', 'negativeOffset', 'openMissing', 'peaksBad']) {
        assert.equal(r[k].ok, false, `${k}: ungueltiger IPC-Aufruf muss ablehnen`);
        assert.equal(r[k].isError, true, `${k}: Ablehnung muss ein Error sein`);
        assert.ok(r[k].message.length > 0, `${k}: Fehlermeldung nicht leer`);
      }
      assert.equal(r.requireType, 'undefined', 'Renderer ohne Node-require');
      assert.equal(r.processType, 'undefined', 'Renderer ohne Node-process');
      assert.equal(await page.locator('.splash').isVisible(), true, 'Splash nach IPC-Fehlern weiter sichtbar');
      assert.equal(await page.getByTestId('project-create').isEnabled(), true, 'App nach IPC-Fehlern bedienbar');
    });

    let persistName = '';
    let persistCandidateName = '';
    await step('B3PersistenzAnlegen', async () => {
      await createProject(page, app, dirs.persist);
      await importDirect(page, app, fixture, basename(fixture));
      await renderCandidate(page);
      persistName = (await page.locator('.app-header__sub').innerText()).trim();
      persistCandidateName = (await page.locator('.candidate-row__name').first().innerText()).trim();
      assert.ok(persistName && persistName !== '—', 'Projektname sichtbar');
      assert.ok(persistCandidateName.length > 0, 'Kandidatenname nach Render sichtbar');
    });
    await app.close();
    apps.pop();

    // ---------- App 2: B3 Neustart + B4-B10 ----------
    let launched = await launchApp({userData: dirs.userData, tmpDir: dirs.tmp, pageErrors});
    app = launched.app; page = launched.page;
    apps.push(app);
    currentPage = page;
    await patchMedia(page);

    await step('B7SplashA11y', async () => {
      await assertA11y(page, 'Splash');
      await page.getByTestId('project-create').focus();
      await page.keyboard.press('Tab');
      const afterTab = await page.evaluate(() => ({
        tag: document.activeElement ? document.activeElement.tagName : null,
        id: document.activeElement ? (document.activeElement.getAttribute('data-testid') || '') : '',
      }));
      assert.ok(afterTab.tag && !(afterTab.tag === 'BUTTON' && afterTab.id === 'project-create'), 'Tab bewegt den Fokus');
    });

    await step('B3NeustartPersistenz', async () => {
      await pushQueue(app, {paths: [dirs.persist]});
      await page.getByTestId('project-open').click();
      await page.locator('.app-header').waitFor({state: 'visible', timeout: IMPORT_MS});
      await waitFor(async () => {
        const shown = (await page.locator('.app-header__sub').innerText()).trim();
        return shown === persistName;
      }, {timeoutMs: IMPORT_MS, label: 'Projektname nach Neustart'});
      await page.locator('.source-row').filter({hasText: basename(fixture)}).first()
        .waitFor({state: 'visible', timeout: IMPORT_MS});
      await page.locator('.candidate-row').first().waitFor({state: 'visible', timeout: HEAVY_MS});
      const cand = (await page.locator('.candidate-row__name').first().innerText()).trim();
      assert.equal(cand, persistCandidateName, 'Kandidatenname nach Neustart erhalten');
      await assertA11y(page, 'Projektansicht');
    });
    await closeProject(page);

    await step('B4ReferenzImport', async () => {
      await createProject(page, app, dirs.referenz);
      const copyMode = page.getByTestId('import-copy-mode');
      await copyMode.check();
      // Die Vorschau-Einstellung gilt projektuebergreifend; importDirect hat sie ausgeschaltet.
      await page.getByTestId('import-preflight').check();
      await pushQueue(app, {paths: [refFixture]});
      await page.getByTestId('import-files').click();
      await page.locator('.import-preview').waitFor({state: 'visible', timeout: IMPORT_MS});
      await waitFor(async () => await page.getByTestId('import-confirm').isEnabled(), {
        timeoutMs: IMPORT_MS, label: 'Referenz-Vorschau bestaetigbar',
      });
      const confirmText = (await page.getByTestId('import-confirm').innerText()).trim();
      assert.match(confirmText, /^Referenzieren \(\d+\)$/, 'Bestaetigungstext im Referenzmodus');
      await page.getByTestId('import-confirm').click();
      await page.locator('.source-row').filter({hasText: basename(refFixture)}).first()
        .waitFor({state: 'visible', timeout: IMPORT_MS});
      await waitFor(async () => await page.getByTestId('import-files').isEnabled(), {
        timeoutMs: IMPORT_MS, label: 'Referenzimport abgeschlossen',
      });
      const db = new DatabaseSync(join(dirs.referenz, 'project.sqlite3'), {readOnly: true});
      let row;
      try {
        row = db.prepare('SELECT mode, status, original_basename FROM source LIMIT 1').get();
      } finally { db.close(); }
      assert.equal(row?.mode, 'reference', `DB mode=reference, ist ${JSON.stringify(row)}`);
      assert.equal(row?.status, 'referenced', 'DB status=referenced');
      assert.equal(row?.original_basename, basename(refFixture), 'DB original_basename');
      const copied = listFiles(join(dirs.referenz, 'sources'));
      assert.equal(copied.some((p) => basename(p) === basename(refFixture)), false,
        'Referenzquelle darf nicht in Projekt-Sources kopiert werden');
      assert.equal(existsSync(refFixture), true, 'Referenz-Original bleibt am externen Ort');
      await renderCandidate(page);
    });

    await step('B8SecurityCsp', async () => {
      const html = readFileSync(join(REPO, 'apps', 'desktop', 'dist', 'index.html'), 'utf8');
      assert.match(html, /Content-Security-Policy/i, 'CSP-Meta im Produktionsindex');
      assert.match(html, /default-src 'none'/, 'CSP default-src none');
      assert.match(html, /script-src 'self'/, 'CSP script-src self');
      assert.doesNotMatch(html, /<script(?![^>]*\bsrc=)[^>]*>/i, 'Kein Inline-Script im Produktionsindex');
      assert.doesNotMatch(html, /https?:\/\//i, 'Keine Remote-URL im Produktionsindex');
      const meta = await page.evaluate(() => {
        const m = document.querySelector('meta[http-equiv="Content-Security-Policy"]');
        return m ? m.getAttribute('content') : null;
      });
      assert.ok(meta && /default-src 'none'/.test(meta) && /script-src 'self'/.test(meta), 'Laufende CSP-Meta');
      const csp = await page.evaluate(async () => {
        window.__plan2Inline = 0;
        const s = document.createElement('script');
        s.textContent = 'window.__plan2Inline = 1;';
        document.head.appendChild(s);
        await new Promise((r) => setTimeout(r, 120));
        s.remove();
        return {
          inline: window.__plan2Inline,
          frozen: Object.isFrozen(window.studio),
          requireType: typeof window.require,
          processType: typeof window.process,
        };
      });
      assert.equal(csp.inline, 0, 'Inline-Script wird durch CSP blockiert');
      assert.equal(csp.frozen, true, 'window.studio frozen');
      assert.equal(csp.requireType, 'undefined', 'kein Node-require');
      assert.equal(csp.processType, 'undefined', 'kein Node-process');
    });

    await step('B6ExtremeEingaben', async () => {
      await page.getByRole('button', {name: 'Aufträge', exact: true}).click();
      await page.locator('.rq-modal').waitFor({state: 'visible', timeout: INTERACTION_MS});
      const huge = 'x'.repeat(4 * 1024 * 1024 + 1);
      await page.locator('.rq-modal textarea.rq-text').fill(huge);
      await page.locator('.rq-modal .rq-section').first()
        .getByRole('button', {name: 'Vorschau', exact: true}).click();
      await page.locator('.rq-modal .inline-error[data-code="TEXT_TOO_LARGE"]')
        .waitFor({state: 'visible', timeout: IMPORT_MS});
      await page.locator('.rq-modal .modal__foot button').filter({hasText: 'Schließen'}).click();
      await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Auftragsdialog nach Riesen-Eingabe geschlossen',
      });
      // Unmoegliche Zeiten werden abgelehnt und lassen den Bereich stehen.
      for (const [id, value] of [['range-start', '-5'], ['range-start', '99999'], ['range-end', '99999'], ['range-end', 'abc']]) {
        const input = page.getByTestId(id);
        const before = await input.inputValue();
        await input.fill(value);
        await input.press('Enter');
        await page.locator('.field__error').waitFor({state: 'visible', timeout: INTERACTION_MS});
        assert.equal(await input.getAttribute('aria-invalid'), 'true', `${id}=${value} angenommen`);
        await input.press('Escape');
        assert.equal(await input.inputValue(), before, `${id}: Bereich nach ${value} veraendert`);
      }
    });

    await step('B10MediaOhneAudio', async () => {
      await page.locator('.candidate-row').first().click();
      await page.locator('.candidate-detail').waitFor({state: 'visible', timeout: INTERACTION_MS});
      await page.getByRole('button', {name: 'Variante hören', exact: true}).click();
      await waitFor(async () => (await page.evaluate(() => globalThis.__plan2PlayCalls || 0)) > 0, {
        timeoutMs: INTERACTION_MS, label: 'Varianten-Wiedergabe gestartet',
      });
      await page.evaluate(() => {
        const a = globalThis.__plan2Audio;
        if (a) a.dispatchEvent(new Event('error'));
      });
      await page.waitForTimeout(250);
      await page.getByRole('button', {name: 'Stopp', exact: true}).click();
      const before = await page.evaluate(() => globalThis.__plan2PlayCalls || 0);
      await page.getByTestId('play').click();
      await waitFor(async () => (await page.evaluate(() => globalThis.__plan2PlayCalls || 0)) > before, {
        timeoutMs: INTERACTION_MS, label: 'Quellen-Wiedergabe gestartet',
      });
      await page.evaluate(() => {
        const a = globalThis.__plan2Audio;
        if (a) a.dispatchEvent(new Event('ended'));
      });
      await page.waitForTimeout(200);
      await page.getByRole('button', {name: 'Stopp', exact: true}).click();
      assert.equal(await page.locator('.inline-error').count(), 0, 'Kein haengender Fehler nach Media-Events');
    });

    await step('B9DialogStress', async () => {
      const accept = page.getByTestId('accept');
      await accept.waitFor({state: 'visible', timeout: INTERACTION_MS});
      for (let attempt = 0; attempt < 10; attempt += 1) {
        const boxes = await page.locator('input[data-testid^="ack-"]').all();
        for (const box of boxes) if (!(await box.isChecked())) await box.check();
        if (await accept.isEnabled()) break;
        await page.waitForTimeout(150);
      }
      await waitFor(async () => await accept.isEnabled(), {timeoutMs: INTERACTION_MS, label: 'Kandidat akzeptierbar'});
      await accept.click();
      await page.waitForTimeout(300);
      const cycles = async (name, trigger, dialogSel, closeMode) => {
        for (let i = 0; i < 3; i += 1) {
          await trigger.click();
          const dialog = page.locator(dialogSel).last();
          await dialog.waitFor({state: 'visible', timeout: INTERACTION_MS});
          await page.waitForTimeout(350);
          if (i === 0) await assertA11y(page, name);
          if (closeMode === 'button') {
            await dialog.locator('.modal__foot button').filter({hasText: 'Schließen'}).click();
          } else {
            await page.keyboard.press('Escape');
          }
          await waitFor(async () => await page.locator(dialogSel).count() === 0, {
            timeoutMs: INTERACTION_MS, label: `${name} geschlossen (Zyklus ${i + 1})`,
          });
          if (i === 0) {
            const focus = await page.evaluate(() => ({
              tag: document.activeElement ? document.activeElement.tagName : null,
              insideDialog: !!(document.activeElement
                && document.activeElement.closest('[role="dialog"], .modal-backdrop, .lp-backdrop, .rv-backdrop, .bt-backdrop')),
            }));
            assert.ok(focus.tag && !focus.insideDialog,
              `${name}: Fokus nach Schliessen nicht in einem Dialog/Backdrop (${JSON.stringify(focus)})`);
          }
        }
      };
      await cycles('Batch-Dialog', page.getByTestId('batch-trigger'), '.bt-dialog', 'escape');
      await cycles('Loop-Dialog', page.locator('.app-header').getByRole('button', {name: 'Loop', exact: true}), '.lp-dialog', 'escape');
      await cycles('Auftrags-Dialog', page.getByRole('button', {name: 'Aufträge', exact: true}), '.rq-modal', 'escape');
      await cycles('Revisions-Dialog', page.getByTestId('revision-tools-trigger'), '.rv-dialog', 'escape');
      await waitFor(async () => await page.getByTestId('export').isEnabled(), {
        timeoutMs: INTERACTION_MS, label: 'Export nach Akzeptanz aktiv',
      });
      await cycles('Export-Dialog', page.getByTestId('export'), '.modal', 'button');
      const doubleOpened = await page.evaluate(() => {
        const btn = [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Aufträge');
        if (!btn) return false;
        btn.click();
        btn.click();
        return true;
      });
      assert.equal(doubleOpened, true, 'Auftraege-Trigger fuer Doppelaktivierung gefunden');
      await page.locator('.rq-modal').waitFor({state: 'visible', timeout: INTERACTION_MS});
      await page.waitForTimeout(300);
      assert.equal(await page.locator('.rq-modal').count(), 1, 'Doppelaktivierung erzeugt genau einen Dialog');
      await page.keyboard.press('Escape');
      await waitFor(async () => await page.locator('.rq-modal').count() === 0, {
        timeoutMs: INTERACTION_MS, label: 'Auftragsdialog nach Doppelaktivierung geschlossen',
      });
    });

    await step('B11ProjektLockKonkurrenz', async () => {
      const lockLaunch = await launchApp({userData: dirs.lockUserData, tmpDir: dirs.tmp, pageErrors});
      try {
        await pushQueue(lockLaunch.app, {paths: [dirs.referenz]});
        await lockLaunch.page.getByTestId('project-open').click();
        await lockLaunch.page.locator('.splash .inline-error').waitFor({state: 'visible', timeout: IMPORT_MS});
        const lockErr = (await lockLaunch.page.locator('.splash .inline-error').innerText()).trim();
        log('lock-error-text', {text: lockErr});
        assert.ok(lockErr.length > 0, 'Lock-Konflikt liefert eine Fehlermeldung');
        assert.equal(await lockLaunch.page.locator('.splash').isVisible(), true,
          'Zweite Instanz bleibt bei Lock-Konflikt auf dem Splash');
        assert.equal(await lockLaunch.page.getByTestId('project-open').isEnabled(), true,
          'Zweite Instanz bleibt nach Lock-Konflikt bedienbar');
      } finally {
        try { await lockLaunch.app.close(); } catch { /* ignore */ }
      }
      assert.equal(await page.locator('.app-header').isVisible(), true,
        'Erste Instanz bleibt nach Lock-Konflikt weiter geoeffnet');
      await page.locator('.source-row').filter({hasText: basename(refFixture)}).first()
        .waitFor({state: 'visible', timeout: INTERACTION_MS});
    });

    await closeProject(page);
    await step('B5FehlerhafteProjektquelle', async () => {
      copyDir(dirs.referenz, dirs.corrupt);
      writeFileSync(join(dirs.corrupt, 'project.json'), '{ kaputtes json');
      await pushQueue(app, {paths: [dirs.missing]});
      await page.getByTestId('project-open').click();
      await page.locator('.splash .inline-error').waitFor({state: 'visible', timeout: IMPORT_MS});
      assert.equal(await page.locator('.splash').isVisible(), true, 'Splash bleibt bei fehlendem Projekt');
      await pushQueue(app, {paths: [dirs.corrupt]});
      await page.getByTestId('project-open').click();
      await page.locator('.splash .inline-error').waitFor({state: 'visible', timeout: IMPORT_MS});
      await page.waitForTimeout(250);
      assert.equal(await page.locator('.splash').isVisible(), true, 'Splash bleibt bei defektem Projekt');
      await pushQueue(app, {paths: [dirs.referenz]});
      await page.getByTestId('project-open').click();
      await page.locator('.app-header').waitFor({state: 'visible', timeout: IMPORT_MS});
      await page.locator('.source-row').filter({hasText: basename(refFixture)}).first()
        .waitFor({state: 'visible', timeout: IMPORT_MS});
      assert.equal(await page.locator('.splash').count(), 0, 'Gueltiges Projekt oeffnet nach Fehlversuchen');
    });

    await step('Abschluss', async () => {
      assert.equal(await page.locator('.app-header').isVisible(), true, 'App nach allen Blackspots funktionsfaehig');
    });
  } catch (err) {
    failure = String(err?.stack || err);
    try {
      if (currentPage) {
        failureShot = join(dirs.shots, 'failure.png');
        await currentPage.screenshot({path: failureShot, fullPage: true, timeout: 5000});
      }
    } catch { /* screenshot optional */ }
  } finally {
    for (const app of [...apps].reverse()) {
      try { await app.close(); } catch { /* already closed */ }
    }
    log('artefakte', {runRoot, steps, failure, failureShot, pageErrors, shots: dirs.shots, logs: dirs.run});
    if (failure) throw new Error(failure);
  }
  assert.deepEqual(pageErrors, [], `Unerwartete PageErrors: ${JSON.stringify(pageErrors)}`);
});
