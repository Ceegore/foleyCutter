// Gemeinsames Werkzeug der App-Tests: startet die echte Electron-App mit echter
// Engine, ersetzt nur den Dateidialog und protokolliert jeden Schritt.
import assert from 'node:assert/strict';
import {existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join, resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {randomUUID} from 'node:crypto';

export const REPO = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
// Payload-Root einer installierten App; Artefakte bleiben trotzdem unter REPO/.local.
const APP_ROOT = process.env.FOLEY_E2E_INSTALLED ? resolve(process.env.FOLEY_E2E_INSTALLED) : REPO;
// Die installierte Anwendung pruefen: FOLEY_E2E_EXE nennt deren "Foley Sound Studio.exe".
// Sie bringt Python mit und sucht FFmpeg selbst; die Werkzeuge des Tests (ffprobe
// zum Nachmessen) kommen weiter aus diesem Checkout.
const INSTALLED_EXE = process.env.FOLEY_E2E_EXE ? resolve(process.env.FOLEY_E2E_EXE) : null;

/**
 * Das Hauptfenster der App. Die installierte Anwendung zeigt beim ersten Start
 * kurz ein Hinweisfenster, waehrend FFmpeg geprueft wird; `firstWindow` lieferte dann das.
 */
export async function mainWindow(app, timeoutMs = 240000) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    for (const w of app.windows()) {
      let url = '';
      try { url = w.url(); } catch { /* Fenster schliesst gerade */ }
      if (url.startsWith('app://')) return w;
    }
    if (Date.now() > deadline) throw new Error(`firstWindow: Hauptfenster nicht erschienen in ${timeoutMs / 1000} s`);
    await new Promise((done) => setTimeout(done, 150));
  }
}
const FULL_SCALE = 2 ** 23;

export const UI_MS = 30000;
export const ENGINE_MS = 300000;
// Beginn und Ende einer Wiedergabe. Ist der Rechner ausgelastet, braucht schon
// das Laden eines kurzen Clips im Medienelement ein Vielfaches der UI-Frist.
export const PLAY_MS = 120000;

// ---- Sprache -------------------------------------------------------------

const LOCALES = join(REPO, 'apps', 'desktop', 'renderer', 'i18n', 'locales');
const dictionaries = new Map();

/**
 * Texte der Oberflaeche in einer Sprache, direkt aus den Woerterbuechern der
 * App: `text('review.accept')`. Fuer Knoepfe und Beschriftungen, die ein Test
 * anklickt. Was die App aus Zahlen zusammensetzt, steht dagegen woertlich im
 * Test.
 */
export function texts(lang) {
  if (!dictionaries.has(lang)) {
    const all = {};
    for (const file of readdirSync(join(LOCALES, lang)).filter((f) => f.endsWith('.json'))) {
      const table = JSON.parse(readFileSync(join(LOCALES, lang, file), 'utf8'));
      for (const [key, value] of Object.entries(table)) all[`${file.slice(0, -5)}.${key}`] = value;
    }
    dictionaries.set(lang, all);
  }
  const all = dictionaries.get(lang);
  return (key, vars = {}) => {
    assert.ok(key in all, `Text ${key} fehlt (${lang})`);
    return all[key].replace(/\{(\w+)\}/g, (match, name) => (name in vars ? String(vars[name]) : match));
  };
}

// ---- Audio ---------------------------------------------------------------

/** Gleichverteiltes Rauschen in [-1, 1), je Startwert immer dasselbe. */
export function noise(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 2147483648 - 1;
  };
}

export const db = (value) => 10 ** (value / 20);

/** Raumrauschen mit abklingenden Schlaegen an den genannten Samples (24 Bit). */
export function hits({rate, seconds, onsets, room = db(-62), peak = db(-8), decay = 0.042, seed = 1}) {
  const rnd = noise(seed);
  const x = new Float64Array(seconds * rate);
  for (let i = 0; i < x.length; i += 1) x[i] = rnd() * room * Math.sqrt(3);
  for (const onset of onsets) {
    for (let i = 0; i < rate / 4; i += 1) x[onset + i] += rnd() * peak * Math.exp(-i / rate / decay);
  }
  return Int32Array.from(x, (v) => Math.max(-FULL_SCALE, Math.min(FULL_SCALE - 1, Math.round(v * FULL_SCALE))));
}

export function pcm24(samples) {
  const data = Buffer.alloc(samples.length * 3);
  samples.forEach((v, i) => data.writeIntLE(v, i * 3, 3));
  return data;
}

export function writeWav24(path, data, {channels = 1, rate = 48000} = {}) {
  const head = Buffer.alloc(44);
  head.write('RIFF', 0);
  head.writeUInt32LE(36 + data.length, 4);
  head.write('WAVEfmt ', 8);
  head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20);
  head.writeUInt16LE(channels, 22);
  head.writeUInt32LE(rate, 24);
  head.writeUInt32LE(rate * 3 * channels, 28);
  head.writeUInt16LE(3 * channels, 32);
  head.writeUInt16LE(24, 34);
  head.write('data', 36);
  head.writeUInt32LE(data.length, 40);
  writeFileSync(path, Buffer.concat([head, data]));
}

/** Samples verschachtelt, dazu Rate, Kanaele und Bittiefe (nur PCM). */
export function readWav(path) {
  const b = readFileSync(path);
  assert.equal(b.toString('latin1', 0, 4) + b.toString('latin1', 8, 12), 'RIFFWAVE', `${path}: kein WAV`);
  let format = null;
  for (let at = 12; at + 8 <= b.length;) {
    const id = b.toString('latin1', at, at + 4);
    const size = b.readUInt32LE(at + 4);
    const body = at + 8;
    if (id === 'fmt ') {
      format = {channels: b.readUInt16LE(body + 2), rate: b.readUInt32LE(body + 4), bits: b.readUInt16LE(body + 14)};
    } else if (id === 'data') {
      const bytes = format.bits / 8;
      return {...format, samples: Int32Array.from({length: size / bytes}, (_, i) => b.readIntLE(body + i * bytes, bytes))};
    }
    at = body + size + (size & 1);
  }
  throw new Error(`${path}: kein data-Block`);
}

// ---- Dateien und Werkzeuge -----------------------------------------------

export function listFiles(dir) {
  return readdirSync(dir, {recursive: true, withFileTypes: true})
    .filter((e) => e.isFile())
    .map((e) => join(e.parentPath, e.name));
}

export function toolPath(name) {
  const tools = JSON.parse(readFileSync(join(APP_ROOT, '.local', 'tools.json'), 'utf8'));
  const path = (tools[name] ?? tools.tools?.[name])?.path;
  assert.ok(path, `tools.json: ${name}.path fehlt`);
  return resolve(APP_ROOT, path);
}

export async function until(label, probe, timeoutMs = UI_MS) {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const hit = await probe();
    if (hit) return hit;
    if (Date.now() > deadline) throw new Error(`${label}: nicht eingetreten in ${timeoutMs / 1000} s`);
    await new Promise((done) => setTimeout(done, 100));
  }
}

/** Framezahl aus dem Tooltip einer Zeitangabe ("1.234 Frames", "1,234 frames"). */
export const framesOf = (title) =>
  Number(/([\d.,]+) frames?/i.exec(title ?? '')?.[1].replace(/[.,]/g, '') ?? NaN);

// ---- Lauf ----------------------------------------------------------------

/**
 * Ein Testlauf mit eigenem Ordner; `t.page` ist nach `launch` das Fenster.
 * `lang` legt die Sprache der App fest ('de' oder 'en'). Mit `null` waehlt die
 * App selbst: gespeicherte Wahl, sonst die Sprache des Betriebssystems.
 */
export function createRun(name, {lang = 'de'} = {}) {
  const text = texts(lang ?? 'de');
  const stamp = `${new Date().toISOString().replace(/[:.]/g, '-')}-${randomUUID().slice(0, 8)}`;
  const base = process.env.FOLEY_E2E_RUN_BASE ? resolve(process.env.FOLEY_E2E_RUN_BASE) : join(REPO, '.local');
  const root = join(base, `${name}-${stamp}`);
  const dirs = Object.fromEntries(['userdata', 'project', 'input', 'export', 'shots', 'logs']
    .map((dir) => [dir, join(root, dir)]));
  for (const dir of Object.values(dirs)) mkdirSync(dir, {recursive: true});
  process.stderr.write(`[${name}] ${root}\n`);

  const steps = [];
  const rendererErrors = [];
  let app = null;
  let page = null;

  const saveLogs = () => {
    writeFileSync(join(dirs.logs, 'steps.json'), JSON.stringify(steps, null, 2));
    writeFileSync(join(dirs.logs, 'renderer-errors.json'), JSON.stringify(rendererErrors, null, 2));
  };

  const position = () =>
    page.locator('.editor-strip__tc', {hasText: text('editor.position')}).locator('code').innerText();

  const t = {
    dirs,
    lang,
    text,
    rendererErrors,
    get app() { return app; },
    get page() { return page; },

    async launch() {
      const electronExe = INSTALLED_EXE ?? join(APP_ROOT, 'node_modules', 'electron', 'dist', 'electron.exe');
      assert.ok(existsSync(electronExe), `Electron fehlt: ${electronExe}`);
      const {_electron: electron} = await import('playwright-core');
      const env = {...process.env, FOLEY_E2E: '1', FOLEY_E2E_RUN_DIR: root, FOLEY_E2E_NO_TELEMETRY: '1'};
      delete env.ELECTRON_RUN_AS_NODE;
      if (lang) env.FOLEY_LANG = lang;
      else delete env.FOLEY_LANG;
      app = await electron.launch({
        executablePath: electronExe,
        cwd: INSTALLED_EXE ? dirname(INSTALLED_EXE) : APP_ROOT,
        args: [...(INSTALLED_EXE ? [] : ['.']), `--user-data-dir=${dirs.userdata}`, '--disable-gpu',
          // Ein verdecktes Fenster zeichnet sonst nicht mehr; der Test braucht Bilder.
          '--disable-backgrounding-occluded-windows', '--disable-features=CalculateNativeWinOcclusion',
          // Die Wiedergabe laeuft gegen eine Uhr statt gegen das Standardgeraet: ein
          // ausgeschaltetes Funk-Headset haelt sonst jede Wiedergabe an.
          // FOLEY_E2E_AUDIO=1 benutzt das echte Geraet.
          ...(process.env.FOLEY_E2E_AUDIO === '1' ? [] : ['--disable-audio-output'])],
        env,
        timeout: 120000,
      });
      // Laenger als die Frist der App fuer die erste Antwort der Engine (180 s).
      await app.evaluate(({dialog}) => {
        globalThis.__dialogs = [];
        dialog.showOpenDialog = async () => {
          if (!globalThis.__dialogs.length) throw new Error('Unerwarteter Dateidialog');
          const filePaths = globalThis.__dialogs.shift();
          return {canceled: filePaths === null, filePaths: filePaths ?? []};
        };
      });
      page = await mainWindow(app, INSTALLED_EXE ? 600000 : 240000);
      page.setDefaultTimeout(UI_MS);
      // Erst mit dem Fenster ist der Kanal angemeldet.
      await app.evaluate(({ipcMain}) => {
        // Antworten einzelner Methoden einmalig durch einen Fehler ersetzen.
        globalThis.__faults = new Map();
        const original = ipcMain._invokeHandlers.get('studio:call');
        ipcMain.removeHandler('studio:call');
        ipcMain.handle('studio:call', async (event, payload) => {
          const fault = globalThis.__faults.get(payload?.method);
          if (!fault) return original(event, payload);
          globalThis.__faults.delete(payload.method);
          return fault;
        });
      });
      page.on('pageerror', (e) => rendererErrors.push(`pageerror: ${e?.message ?? e}`));
      page.on('console', (m) => {
        if (m.type() === 'error') rendererErrors.push(`console.error: ${m.text()}`);
      });
      await page.evaluate(() => {
        const play = HTMLMediaElement.prototype.play;
        globalThis.__plays = [];
        globalThis.__times = [];
        const watched = new WeakSet();
        HTMLMediaElement.prototype.play = function observed(...args) {
          if (!watched.has(this)) {
            watched.add(this);
            for (const type of ['timeupdate', 'pause', 'ended']) {
              this.addEventListener(type, () => globalThis.__times.push(this.currentTime));
            }
          }
          globalThis.__plays.push(this);
          return play.apply(this, args);
        };
      });
      await page.getByTestId('project-create').and(page.locator(':enabled')).waitFor({timeout: 240000});
    },

    async close() {
      saveLogs();
      const running = app;
      app = null;
      page = null;
      await running?.close();
    },

    /** Der naechste Dateidialog liefert diese Pfade; `null` heisst abgebrochen. */
    answerDialog: (paths) => app.evaluate((_electron, p) => { globalThis.__dialogs.push(p); }, paths),
    /** Die naechste Anfrage dieser Methode scheitert so, wie die Engine es meldet. */
    failNext: (method, code, message) => app.evaluate((_electron, [m, f]) => {
      globalThis.__faults.set(m, f);
    }, [method, {ok: false, code, ...(message ? {message} : {})}]),
    /** Die naechste Anfrage dieser Methode bekommt diese Antwort. */
    answerNext: (method, value) => app.evaluate((_electron, [m, f]) => {
      globalThis.__faults.set(m, f);
    }, [method, {ok: true, value}]),

    async step(label, action) {
      const number = String(steps.length + 1).padStart(2, '0');
      const started = Date.now();
      const entry = {step: `${number} ${label}`, outcome: 'ok'};
      steps.push(entry);
      try {
        const facts = await action();
        if (facts) entry.facts = facts;
      } catch (err) {
        entry.outcome = String(err?.message ?? err);
        const body = await page?.locator('body').innerText().catch(() => '');
        writeFileSync(join(dirs.logs, 'failure-body.txt'), (body ?? '').slice(0, 20000));
        throw new Error(`Schritt ${number} "${label}": ${entry.outcome}`, {cause: err});
      } finally {
        entry.seconds = (Date.now() - started) / 1000;
        const file = `${number}${entry.outcome === 'ok' ? '' : '-FEHLER'}.png`;
        await page?.screenshot({path: join(dirs.shots, file), animations: 'disabled', timeout: 15000})
          .catch(() => undefined);
        saveLogs();
        process.stderr.write(`[${name}] ${entry.step}: ${entry.outcome} (${entry.seconds} s)\n`);
      }
    },

    /** Bild fuer die Dokumentation, zusaetzlich zu den Schrittbildern. */
    shot: (label) => page.screenshot({path: join(dirs.shots, `doc-${label}.png`), animations: 'disabled', timeout: 90000})
      .catch(() => undefined),

    // ---- Was der Nutzer sieht ----

    dialog: () => page.getByRole('dialog'),
    enabled: (locator) => locator.and(page.locator(':enabled')),
    header: (label) => page.locator('.app-header').getByRole('button', {name: label, exact: true}),

    async rows() {
      return (await page.locator('.rr-row').evaluateAll((all) => all.map((row) => ({
        id: row.dataset.candidateId,
        name: row.querySelector('.candidate-row__name').textContent.trim(),
        length: row.querySelector('.candidate-row__time').title,
        start: row.querySelector('.candidate-row__frames').title,
        thumb: row.querySelector('.clip-thumb path').getAttribute('d') ?? '',
        warnings: row.querySelectorAll('.rr-warn-list input').length,
        decision: /dot--(\w+)/.exec(row.querySelector('.dot').className)[1],
        active: row.querySelector('.candidate-row').classList.contains('is-active'),
      })))).map((r) => ({...r, start: framesOf(r.start), length: framesOf(r.length)}));
    },
    async row(clip) {
      const hit = (await t.rows()).find((r) => r.name === clip);
      assert.ok(hit, `${clip} fehlt in der Liste`);
      return hit;
    },
    active: async () => (await t.rows()).find((r) => r.active)?.name ?? null,
    async pick(clip) {
      await page.locator('.candidate-row', {hasText: clip}).click();
      await until(`${clip} gewählt`, async () => (await t.active()) === clip);
    },
    decided: (clip, decision) =>
      until(`${clip} ist ${decision}`, async () => (await t.row(clip)).decision === decision),
    range: async () => ({
      start: framesOf(await page.getByTestId('range-start').getAttribute('title')),
      end: framesOf(await page.getByTestId('range-end').getAttribute('title')),
    }),
    async setRange(start, end) {
      for (const [id, value] of [['range-start', start], ['range-end', end]]) {
        await page.getByTestId(id).fill(value);
        await page.getByTestId(id).press('Enter');
      }
      await page.getByTestId('range-end').blur();
    },
    silent: () => until('Wiedergabe endet', async () => (await position()) === '—', PLAY_MS),

    /**
     * Bedienung ausfuehren und bis zum Ende mitschreiben, was wirklich laeuft:
     * `times` sind Zeiten des Medienelements, `frames` die angezeigte Position.
     */
    async listen(action) {
      await page.evaluate((label) => {
        globalThis.__plays.length = 0;
        globalThis.__times.length = 0;
        const frames = globalThis.__frames = new Set();
        const code = [...document.querySelectorAll('.editor-strip__tc')]
          .find((n) => n.textContent.includes(label)).querySelector('code');
        const tick = () => {
          const el = globalThis.__plays.at(-1);
          if (el && !el.paused) globalThis.__times.push(el.currentTime);
          if (el && code.title) frames.add(code.title);
          globalThis.__listening = requestAnimationFrame(tick);
        };
        tick();
      }, text('editor.position'));
      await action();
      await until('Wiedergabe beginnt', () => page.evaluate(() => globalThis.__plays.length > 0), PLAY_MS);
      let quiet = 0;
      await until('Wiedergabe endet', async () => {
        const stopped = await page.evaluate(() => globalThis.__plays.at(-1).paused);
        quiet = stopped && (await position()) === '—' ? quiet + 1 : 0;
        return quiet >= 5; // zwischen zwei Clips einer Sequenz ist es nur kurz still
      }, PLAY_MS);
      const {plays, times, frames} = await page.evaluate(() => {
        cancelAnimationFrame(globalThis.__listening);
        return {plays: globalThis.__plays.length, times: globalThis.__times, frames: [...globalThis.__frames]};
      });
      return {plays, times, frames: frames.map(framesOf)};
    },
  };
  return t;
}
