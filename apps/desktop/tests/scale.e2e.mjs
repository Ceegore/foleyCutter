// Skalen-E2E (Opt-in): echter Renderer ueber gepinnte Electron-Instanz, echter Controller.
// Aktiv nur mit FOLEY_LOAD_ID=/^load-[a-f0-9]{12}$/ und einem synthetischen Testprojekt
// unter repo/.local/<id>/project (metrics.json ok=true, count 500 oder 100, passende run_id).
// Keine anderen Nutzerdaten. Dialoge werden ausschliesslich im Testmain ersetzt (Ordnerpicker).
// Keine stillen Mocks. Laufzeitartefakte bleiben unter REPO/.local.

import {test} from 'node:test';
import assert from 'node:assert/strict';
import {existsSync, mkdirSync, readFileSync, statSync, writeFileSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '..', '..', '..');
const LOAD_ID = process.env.FOLEY_LOAD_ID || '';
const LOAD_RE = /^load-[a-f0-9]{12}$/;
const INSTALLED_ROOT = process.env.FOLEY_E2E_INSTALLED ? resolve(process.env.FOLEY_E2E_INSTALLED) : null;
const QUALIFIED = LOAD_RE.test(LOAD_ID);

function log(step, extra) {
  let tail = '';
  try { tail = extra === undefined ? '' : ' ' + JSON.stringify(extra); } catch { tail = ''; }
  process.stderr.write(`[scale ${new Date().toISOString()}] ${step}${tail}\n`);
}
function waitFor(fn, {timeoutMs = 10000, intervalMs = 100, label = 'wait'} = {}) {
  return new Promise((res, rej) => {
    const t0 = Date.now();
    let inFlight = false;
    const tick = () => {
      if (inFlight) { setTimeout(tick, intervalMs); return; }
      inFlight = true;
      Promise.resolve().then(() => fn()).then((v) => {
        inFlight = false;
        if (v) { res(v); return; }
        if (Date.now() - t0 > timeoutMs) { rej(new Error(`${label} Zeitueberschreitung (${timeoutMs} ms)`)); return; }
        setTimeout(tick, intervalMs);
      }).catch((e) => { inFlight = false; rej(e); });
    };
    tick();
  });
}
function percentile(values, p) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.ceil((p / 100) * sorted.length) - 1));
  return Number(sorted[idx].toFixed(2));
}

function readMetrics(projectDir) {
  const cfgPath = join(dirname(projectDir), 'metrics.json');
  assert.equal(existsSync(cfgPath), true, `metrics.json fehlt: ${cfgPath}`);
  let raw;
  try { raw = JSON.parse(readFileSync(cfgPath, 'utf8')); } catch (e) {
    throw new Error(`metrics.json unlesbar: ${String(e?.message || e)}`);
  }
  assert.equal(STATUS_OK(raw), true, 'metrics.json ist nicht als ok markiert');
  const count = Number(raw.count);
  assert.ok(count === 500 || count === 100, `metrics.json count unerwartet: ${raw.count}`);
  assert.equal(String(raw.run_id || ''), LOAD_ID, `metrics.json run_id passt nicht zu FOLEY_LOAD_ID: ${raw.run_id}`);
  return {count, runId: raw.run_id};
}
function STATUS_OK(raw) {
  return raw && raw.ok === true;
}

test('skala: 500/100 Quellen, Stapelmarkierung, Latenzen', {timeout: 420000, skip: !QUALIFIED}, async () => {
  const projectDir = join(REPO, '.local', LOAD_ID, 'project');
  assert.equal(existsSync(projectDir) && statSync(projectDir).isDirectory(), true, `Testprojekt fehlt: ${projectDir}`);
  const metrics = readMetrics(projectDir);
  const expectedCount = metrics.count;
  const lastExpected = `${String(expectedCount - 1).padStart(3, '0')}.mkv`;

  const electronExe = INSTALLED_ROOT
    ? resolve(INSTALLED_ROOT, 'node_modules', 'electron', 'dist', 'electron.exe')
    : resolve(REPO, 'node_modules', 'electron', 'dist', 'electron.exe');
  const appCwd = INSTALLED_ROOT || REPO;
  assert.equal(existsSync(electronExe), true, `Electron fehlt: ${electronExe}`);
  assert.equal(
    existsSync(INSTALLED_ROOT
      ? resolve(INSTALLED_ROOT, 'apps', 'desktop', 'main', 'index.mjs')
      : join(REPO, 'apps', 'desktop', 'main', 'index.mjs')),
    true,
    'Main fehlt',
  );

  const stamp = new Date().toISOString().replace(/[:.]/g, '-') + '-' + randomUUID().slice(0, 8);
  const runRoot = join(REPO, '.local', `scale-${LOAD_ID}-${stamp}`);
  const dirs = {
    run: runRoot,
    userData: join(runRoot, 'userdata'),
    shots: join(runRoot, 'shots'),
    logs: join(runRoot, 'logs'),
  };
  for (const p of Object.values(dirs)) mkdirSync(p, {recursive: true});
  const report = {
    load_id: LOAD_ID,
    count: expectedCount,
    qualified: QUALIFIED,
    metrics_ok: true,
    timings: {},
    results: {},
    errors: [],
    run_root: runRoot,
    started_at: new Date().toISOString(),
  };
  const pageErrors = [];
  let app = null;
  let page = null;
  let failure = null;
  let failureShot = null;

  try {
    const {_electron: electron} = await import('playwright-core');
    app = await electron.launch({
      executablePath: electronExe,
      cwd: appCwd,
      // Wiedergabe gegen eine Uhr statt gegen das Standardgeraet (siehe e2e_harness.mjs).
      args: ['.', `--user-data-dir=${dirs.userData}`, '--disable-gpu', '--disable-audio-output'],
      env: {...process.env, FOLEY_E2E: '1', FOLEY_E2E_RUN_DIR: runRoot, FOLEY_E2E_NO_TELEMETRY: '1', FOLEY_LANG: 'de'},
      timeout: 60000,
    });
    // Nur der Ordnerpicker wird im Testmain ersetzt und liefert das synthetische Projekt.
    await app.evaluate(({dialog}, payload) => {
      const original = dialog.showOpenDialog.bind(dialog);
      const queue = [payload.projectDir];
      dialog.showOpenDialog = async (...args) => {
        const next = queue.shift();
        if (!next) return original(...args);
        return {canceled: false, filePaths: [next]};
      };
      globalThis.__e2eQueue = queue;
    }, {projectDir});

    page = await app.firstWindow({timeout: 240000});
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

    // Echte Wiedergabe erfassen: Referenz auf das HTMLMediaElement (new Audio()).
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

    await page.getByTestId('project-open').waitFor({state: 'visible', timeout: 30000});
    const reopenT0 = Date.now();
    await page.getByTestId('project-open').click();
    await waitFor(async () => await page.locator('.source-row').count() >= expectedCount, {timeoutMs: 60000, label: 'Quellen sichtbar'});
    report.timings.reopen_ms = Date.now() - reopenT0;
    await page.locator('.source-row').first().click();
    await page.locator('.wavehost').first().waitFor({state: 'visible', timeout: 60000});
    await waitFor(async () => await page.getByTestId('play').isEnabled(), {timeoutMs: 30000, label: 'Quelle ausgewaehlt'});
    report.results.reopened = true;

    // Exakte Quellzeilen inkl. 000.mkv und letzter Datei nach Pagination (Quelle-Liste).
    const sourceNames = await page.evaluate(() => {
      const names = [];
      for (const row of document.querySelectorAll('.source-list .source-row .source-row__name')) {
        if (row.textContent) names.push(row.textContent.trim());
      }
      return names;
    });
    assert.equal(sourceNames.length, expectedCount, `Quellenzeilen: ${sourceNames.length} (erwartet ${expectedCount})`);
    assert.ok(sourceNames.includes('000.mkv'), '000.mkv fehlt in Quelle-Liste');
    assert.ok(sourceNames.includes(lastExpected), `letzte Quelle fehlt: ${lastExpected}`);
    const uniqueNames = new Set(sourceNames);
    assert.equal(uniqueNames.size, expectedCount, `Quellennamen nicht eindeutig: ${uniqueNames.size}`);
    report.results.source_rows = sourceNames.length;

    // Wellenform-/Wiedergabe-Vorlauf: echte erste Wiedergabe mit Metadaten und Fortschritt.
    const previewStart = Date.now();
    await page.evaluate(() => { globalThis.__e2ePlayCalls = 0; });
    await page.getByTestId('play').click();
    assert.ok(await waitFor(() => page.evaluate(() => globalThis.__e2ePlayCalls), {timeoutMs: 15000, label: 'Wiedergabeaufruf (erste Wiedergabe)'}), 'Erste Wiedergabe: kein play()-Aufruf');
    await waitFor(() => page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      return !!el && Number(el.readyState) >= 1 && Number.isFinite(Number(el.duration)) && Number(el.duration) > 0;
    }), {timeoutMs: 30000, label: 'Audio-Metadaten (HAVE_METADATA)'});
    await waitFor(() => page.evaluate(() => {
      const el = globalThis.__e2eAudio;
      if (!el) return false;
      return (Number(el.currentTime) || 0) > 0.02 && !el.ended;
    }), {timeoutMs: 20000, intervalMs: 25, label: 'Fortschritt erste Wiedergabe'});
    report.timings.first_media_preview_ms = Date.now() - previewStart;
    await page.screenshot({path: join(dirs.shots, '01-editor.png'), fullPage: true});

    // Stapel-Panel öffnen, ALLE 500 auswählen, letzte Seite erreichbar — kein Stapelstart.
    await page.getByTestId('batch-trigger').waitFor({state: 'visible', timeout: 15000});
    await page.getByTestId('batch-trigger').click();
    await page.locator('.bt-dialog').waitFor({state: 'visible', timeout: 15000});
    await waitFor(async () => await page.locator('.bt-tracks .bt-row').count() > 0, {timeoutMs: 30000, label: 'Stapel-Schienen geladen'});

    const selectAllBtn = page.getByRole('button', {name: 'Alle auswählen', exact: true});
    await waitFor(async () => await selectAllBtn.isEnabled(), {timeoutMs: 15000, label: 'Alle auswählen aktiv'});
    const selectAllT0 = Date.now();
    await selectAllBtn.click();
    const selectedCount = await waitFor(() => page.evaluate(() => {
      const res = {};
      const head = document.querySelector('.bt-tracks__head');
      if (head) {
        const m = /\b\d+\s*ausgewählt\b/.exec(head.textContent || '');
        res.text = head.textContent || '';
      }
      const checked = document.querySelectorAll('.bt-tracks .bt-row input[type="checkbox"]');
      let n = 0;
      for (const cb of checked) if (cb.checked) n += 1;
      return {checked: n, text: res.text || ''};
    }).then((v) => {
      // Ausgewählt-Text zaehlt ueber alle Seiten, nicht nur die aktuelle.
      const m = /(\d+)\s+ausgewählt/.exec(v.text || '');
      const total = m ? Number(m[1]) : v.checked;
      return total >= 1 ? total : false;
    }), {timeoutMs: 30000, intervalMs: 100, label: 'Alle auswählen abgeschlossen'});
    const selectAllMs = Date.now() - selectAllT0;
    assert.equal(Number(selectedCount), expectedCount, `Auswahl: ${selectedCount} (erwartet ${expectedCount})`);
    report.timings.select_all_ms = selectAllMs;
    report.results.selected_all = Number(selectedCount);

    // Latenz-Messung: 20 echte UI-Interaktionen über die Stapel-Pagination.
    // Jede Messung klickt Zurück/Weiter und wartet auf die DOM-Aktualisierung der sichtbaren Zeilen.
    const pageCount = await page.evaluate(() => {
      const t = document.querySelector('.bt-pager__label');
      const m = t && /Seite\s+(\d+)\s+von\s+(\d+)/.exec(t.textContent || '');
      return m ? {cur: Number(m[1]), total: Number(m[2])} : {cur: 1, total: 1};
    });
    assert.ok(pageCount.total >= 2, `Stapel-Pagination hat nur ${pageCount.total} Seite(n)`);
    const batchDialog = page.locator('.bt-dialog');
    const backBtn = batchDialog.getByRole('button', {name: 'Vorherige Seite', exact: true});
    const nextBtn = batchDialog.getByRole('button', {name: 'Nächste Seite', exact: true});

    const readVisibleSignature = () => page.evaluate(() => {
      const rows = document.querySelectorAll('.bt-tracks .bt-row');
      const sig = [];
      for (const r of rows) {
        const name = r.querySelector('.bt-row__name');
        if (name && name.textContent) sig.push(name.textContent.trim());
      }
      const labelEl = document.querySelector('.bt-pager__label');
      return {sig: sig.join('|'), label: (labelEl && labelEl.textContent || '').trim()};
    });

    const latencies = [];
    let cursorPage = 1;
    for (let i = 0; i < 20; i += 1) {
      const goForward = cursorPage < pageCount.total;
      const btn = goForward ? nextBtn : backBtn;
      const before = await readVisibleSignature();
      await waitFor(async () => await btn.isEnabled(), {timeoutMs: 10000, label: 'Pager-Schaltfläche aktiv'});
      const t0 = Date.now();
      await btn.click();
      const after = await waitFor(async () => {
        const v = await readVisibleSignature();
        const changed = v.sig !== before.sig || v.label !== before.label;
        return changed ? v : false;
      }, {timeoutMs: 15000, intervalMs: 25, label: 'DOM-Aktualisierung nach Seitenwechsel'});
      const dt = Date.now() - t0;
      latencies.push(dt);
      cursorPage = Number((/Seite\s+(\d+)/.exec(after.label) || [0, cursorPage])[1]) || cursorPage;
      log('page-latency', {iter: i + 1, ms: dt, page: cursorPage});
    }
    report.timings.pagination_ms_all = latencies;
    report.timings.pagination_p50_ms = percentile(latencies, 50);
    report.timings.pagination_p95_ms = percentile(latencies, 95);
    assert.ok(report.timings.pagination_p50_ms !== null && report.timings.pagination_p95_ms !== null);

    // Letzte Seite erreichbar: schrittweise bis Seite N springen und letzte Zeile prüfen.
    while (cursorPage < pageCount.total) {
      const before = await readVisibleSignature();
      await nextBtn.click();
      const after = await waitFor(async () => {
        const v = await readVisibleSignature();
        return (v.sig !== before.sig || v.label !== before.label) ? v : false;
      }, {timeoutMs: 15000, intervalMs: 25, label: 'Weiter zur letzten Seite'});
      const n = Number((/Seite\s+(\d+)/.exec(after.label) || [0, cursorPage])[1]);
      if (!n || n <= cursorPage) break;
      cursorPage = n;
    }
    assert.equal(cursorPage, pageCount.total, `Letzte Seite nicht erreicht: ${cursorPage}/${pageCount.total}`);
    const lastPageNames = await page.evaluate(() => {
      const names = [];
      for (const r of document.querySelectorAll('.bt-tracks .bt-row .bt-row__name')) {
        if (r.textContent) names.push(r.textContent.trim());
      }
      return names;
    });
    assert.ok(lastPageNames.includes(lastExpected), `Letzte Datei fehlt auf letzter Seite: ${lastExpected}`);
    report.results.last_page = pageCount.total;
    report.results.last_page_has_last = true;

    // Screenshot mit offenem Stapel-Panel, dann ueber die Schliessen-Schaltflaeche
    // schliessen. Erst danach ist die Wiedergabesteuerung wieder klickbar.
    await page.screenshot({path: join(dirs.shots, '02-batch.png'), fullPage: true});
    await page.getByRole('button', {name: 'Stapel schließen', exact: true}).click();
    await waitFor(async () => await page.locator('.bt-dialog').count() === 0, {timeoutMs: 15000, label: 'Stapel-Panel geschlossen'});

    // Cached-Play-Latenz: nach Schliessen des Modals, echte Stopp-Schaltflaeche.
    const cachedPlayLats = [];
    for (let i = 0; i < 5; i += 1) {
      await page.getByRole('button', {name: 'Stopp', exact: true}).click();
      await page.evaluate(() => {
        globalThis.__e2ePlayCalls = 0;
        globalThis.__e2eAudio = null;
      });
      const t0 = Date.now();
      await page.getByTestId('play').click();
      await waitFor(() => page.evaluate(() => globalThis.__e2ePlayCalls > 0), {timeoutMs: 15000, intervalMs: 25, label: 'Wiedergabeaufruf (cached)'});
      await waitFor(() => page.evaluate(() => {
        const el = globalThis.__e2eAudio;
        if (!el) return false;
        return (Number(el.currentTime) || 0) > 0.02 && !el.ended;
      }), {timeoutMs: 15000, intervalMs: 25, label: 'Wiedergabefortschritt (cached)'});
      cachedPlayLats.push(Date.now() - t0);
    }
    report.timings.cached_play_ms_all = cachedPlayLats;
    report.timings.cached_play_p50_ms = percentile(cachedPlayLats, 50);
    report.timings.cached_play_p95_ms = percentile(cachedPlayLats, 95);

    report.results.batch_started = false;

    // Sauberes Schliessen über das Fenster.
    const closeT0 = Date.now();
    const closePromise = app.waitForEvent('close', {timeout: 20000}).catch(() => null);
    await page.evaluate(() => window.close()).catch(() => {});
    await closePromise;
    if (app) {
      try { await app.close(); } catch { try { app.process()?.kill('SIGKILL'); } catch { /* ignore */ } }
    }
    app = null;
    report.timings.close_ms = Date.now() - closeT0;

    const fatal = pageErrors.filter((e) => !/NotAllowedError|play\(\) request|interrupted by a call/i.test(e.message));
    report.errors = fatal;
    assert.deepEqual(fatal, [], 'Renderer-Fehler: ' + JSON.stringify(fatal));
  } catch (e) {
    failure = e;
    report.errors.push({message: String(e?.message || e)});
    if (page) {
      try {
        failureShot = join(dirs.shots, '99-failure.png');
        await page.screenshot({path: failureShot, fullPage: true});
      } catch (shotErr) {
        log('failure-shot-fehler', {message: String(shotErr?.message || shotErr)});
      }
      try {
        const bodyText = await page.evaluate(() => (document.body && document.body.innerText) || '');
        writeFileSync(join(dirs.logs, 'failure-body.txt'), bodyText.slice(0, 1300));
      } catch { /* ignore */ }
    }
    throw e;
  } finally {
    report.finished_at = new Date().toISOString();
    report.failure = failure ? String(failure.message || failure) : null;
    report.failure_shot = failureShot;
    report.page_errors = pageErrors.length;
    try { writeFileSync(join(dirs.logs, 'report.json'), JSON.stringify(report, null, 2)); } catch { /* ignore */ }
    try { writeFileSync(join(dirs.logs, 'pageerrors.json'), JSON.stringify(pageErrors, null, 2)); } catch { /* ignore */ }
    if (app) {
      try { await app.close(); } catch { try { app.process()?.kill('SIGKILL'); } catch { /* ignore */ } }
    }
    log('summary', {runRoot, count: expectedCount, p50: report.timings.pagination_p50_ms, p95: report.timings.pagination_p95_ms, failure: report.failure});
  }
});
