// Sprache: Startwahl, gespeicherte Einstellung, Umschalten im Main-Prozess und Fehlertexte.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createBridge} from '../main/bridge.mjs';
import {extractRequests} from '../main/lib/request_ast.mjs';
import {mainLang, mainText, setMainLang, startLanguage} from '../main/lib/main_text.mjs';
import {createUiMemory} from '../main/lib/ui_memory.mjs';
import {setLang} from '../renderer/i18n/index.ts';
import {codeOf, describeError, describeExportReason, describeImportWarning, describeWarning} from '../renderer/state/errors.ts';
import {rememberLang, startLang} from '../renderer/state/prefs.ts';

test('start language: environment, then stored choice, then operating system', () => {
  const german = {preferred: ['de-DE', 'en-US'], locale: 'de'};
  assert.equal(startLanguage({env: 'en', stored: 'de', ...german}), 'en');
  assert.equal(startLanguage({env: 'de', stored: 'en', preferred: ['en-US']}), 'de');
  assert.equal(startLanguage({stored: 'en', ...german}), 'en');
  assert.equal(startLanguage({stored: 'de', preferred: ['en-US']}), 'de');
  for (const tag of ['de', 'de-DE', 'de-AT', 'DE-ch', 'de_LU']) assert.equal(startLanguage({preferred: [tag]}), 'de');
  assert.equal(startLanguage({preferred: ['en-US', 'de-DE'], locale: 'de'}), 'en');
  assert.equal(startLanguage({preferred: [], locale: 'de-DE'}), 'de');
  assert.equal(startLanguage({locale: 'fr'}), 'en');
});

test('start language: unusable values are skipped and end in English', () => {
  assert.equal(startLanguage(), 'en');
  for (const bad of ['', 'DE', 'fr', 'de-DE', null, 1, {}]) {
    assert.equal(startLanguage({env: bad, stored: 'de'}), 'de');
    assert.equal(startLanguage({env: bad, stored: bad, preferred: ['de']}), 'de');
    assert.equal(startLanguage({env: bad, stored: bad, preferred: ['en']}), 'en');
  }
  for (const bad of [[null], [1], ['den'], ['nds-DE'], [{}], 'de', null]) assert.equal(startLanguage({preferred: bad}), 'en');
});

test('ui memory keeps the language next to its other entries', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'studio-lang-'));
  try {
    const file = join(dir, 'ui.json');
    const memory = createUiMemory(file);
    assert.equal(memory.lang(), null);
    memory.setLang('fr');
    assert.equal(memory.lang(), null);
    memory.setLang('de');
    memory.setDir('import', dir);
    const again = createUiMemory(file);
    assert.equal(again.lang(), 'de');
    assert.equal(again.dir('import'), dir);
    for (const bad of ['fr', 1, null, ['de']]) {
      await writeFile(file, JSON.stringify({dirs: {import: dir}, lang: bad}));
      assert.equal(createUiMemory(file).lang(), null);
      assert.equal(createUiMemory(file).dir('import'), dir);
    }
    await writeFile(file, '{kaputt');
    assert.equal(createUiMemory(file).lang(), null);
  } finally {
    await rm(dir, {recursive: true, force: true});
  }
});

function bridgeWith(call, extra = {}) {
  const calls = [];
  const titles = [];
  const bridge = createBridge({
    client: {call: async (...args) => {calls.push(args); return call(...args);}},
    compiled: {}, registry: {}, validateParams() {}, validateResult() {},
    dialogs: {show: async (_kind, opts) => {titles.push(opts.title); return {canceled: true, filePaths: []};}},
    ...extra,
  });
  return {bridge, calls, titles};
}

test('ui.language stores, switches the main texts and forwards to the engine', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'studio-lang-'));
  try {
    setMainLang('en');
    const file = join(dir, 'ui.json');
    const {bridge, calls, titles} = bridgeWith(async (_m, p) => ({lang: p.lang}), {memory: createUiMemory(file)});
    // Ohne offenes Projekt.
    assert.deepEqual(await bridge.dispatch({method: 'ui.language', params: {lang: 'de'}}), {lang: 'de', engine: true});
    assert.equal(calls[0][0], 'ui.language');
    assert.deepEqual(calls[0][1], {lang: 'de'});
    assert.equal(JSON.parse(await readFile(file, 'utf8')).lang, 'de');
    const kinds = ['create', 'open', 'files', 'folder', 'target'];
    for (const kind of kinds) await bridge.dispatch({method: 'os.choose', kind});
    assert.deepEqual(titles.splice(0), ['Neues Projektverzeichnis wählen', 'Projektverzeichnis öffnen',
      'Quellen auswählen', 'Ordner auswählen', 'Ziel wählen']);
    await bridge.dispatch({method: 'ui.language', params: {lang: 'en'}});
    for (const kind of kinds) await bridge.dispatch({method: 'os.choose', kind});
    assert.equal(titles[1], 'Open project folder');
    assert.equal(titles.some((title) => /[äöü]/.test(title)), false);
    assert.equal(createUiMemory(file).lang(), 'en');
  } finally {
    await rm(dir, {recursive: true, force: true});
  }
});

test('ui.language switches even when the engine fails, and refuses other values', async () => {
  for (const [name, call] of [
    ['timeout', async () => {throw Object.assign(new Error('TIMEOUT'), {code: 'TIMEOUT'});}],
    ['gone', async () => {throw Object.assign(new Error('x'), {code: 'CONTROLLER_UNAVAILABLE'});}],
    ['odd answer', async () => ({})],
    ['no answer', async () => undefined],
  ]) {
    setMainLang('en');
    const {bridge} = bridgeWith(call);
    assert.deepEqual(await bridge.dispatch({method: 'ui.language', params: {lang: 'de'}}), {lang: 'de', engine: false}, name);
    assert.equal(mainLang(), 'de', name);
    // Kein Einfrieren: der Dialog geht weiterhin auf.
    assert.equal(await bridge.dispatch({method: 'os.choose', kind: 'open'}), null, name);
  }
  setMainLang('en');
  const {bridge, calls} = bridgeWith(async () => ({}));
  for (const params of [undefined, {}, {lang: 'fr'}, {lang: ['de']}, 'de', []]) {
    await assert.rejects(() => bridge.dispatch({method: 'ui.language', params}), (e) => e.code === 'BAD_PARAMS');
  }
  assert.equal(calls.length, 0);
  assert.equal(mainLang(), 'en');
});

test('unknown column without a header is named in the current language', () => {
  const cell = (value) => ({type: 'tableCell', children: value ? [{type: 'text', value}] : []});
  const row = (...cells) => ({type: 'tableRow', children: cells.map(cell)});
  const tree = {type: 'root', children: [{type: 'table', children: [row('id', ''), row('a', 'x')]}]};
  const detail = () => extractRequests(tree).issues.find((i) => i.code === 'UNKNOWN_COLUMN').detail;
  setMainLang('de');
  assert.equal(detail(), 'Spalte 2');
  setMainLang('en');
  assert.equal(detail(), 'Column 2');
  assert.equal(mainText('column'), 'Column {n}');
});

test('error texts follow the language, codes and engine text stay', () => {
  const read = () => [describeError(new Error('CLIP_TOO_LONG')), describeError('NEW_CODE:x'), describeError({}),
    describeWarning('QUIET_REVIEW'), describeImportWarning('AUDIO_STARTS_LATE'),
    describeExportReason('retired'), describeExportReason('artifact_x'), describeExportReason('review_x')];
  setLang('de');
  const german = read();
  assert.deepEqual(german, ['Der Schnitt ist länger als 5 Minuten.', 'Unerwarteter Fehler (NEW_CODE:x)', 'Unbekannter Fehler',
    'Sehr leise', 'Der Ton beginnt später als das Bild', 'Die Variante wurde entfernt.',
    'Die Audiodatei ist nicht verfügbar.', 'Die Variante ist nicht angenommen.']);
  setLang('en');
  const english = read();
  assert.equal(english[0], 'The cut is longer than 5 minutes.');
  english.forEach((text, i) => assert.notEqual(text, german[i]));
  assert.equal(describeError('NEW_CODE: text of the engine'), 'text of the engine');
  assert.equal(describeWarning('NEW_WARNING'), 'NEW_WARNING');
  assert.equal(codeOf('CLIP_TOO_LONG'), 'CLIP_TOO_LONG');
});

test('first paint uses the language of this session, then the one from main', () => {
  const store = new Map();
  const before = Object.getOwnPropertyDescriptor(globalThis, 'sessionStorage');
  const install = (value) => Object.defineProperty(globalThis, 'sessionStorage', {configurable: true, value});
  try {
    install({getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v)});
    assert.equal(startLang('de'), 'de');
    assert.equal(startLang('fr'), 'en');
    assert.equal(startLang(undefined), 'en');
    rememberLang('en');
    assert.equal(startLang('de'), 'en');
    install({getItem() {throw new Error('no');}, setItem() {throw new Error('no');}});
    rememberLang('de');
    assert.equal(startLang('de'), 'de');
  } finally {
    if (before) Object.defineProperty(globalThis, 'sessionStorage', before);
    else delete globalThis.sessionStorage;
  }
});
