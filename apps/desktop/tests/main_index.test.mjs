import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtemp, writeFile, realpath, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const UUID = '00000000-0000-4000-8000-000000000001';
let mediaInfo = null;

const appEvents = new Map();
const protocolSchemes = [];
const protocolHandlers = new Map();
let webRequestHandler = null;
let ipcHandler = null;
let ipcRemoved = 0;
let exitCodes = [];
let startupResolve;
const startup = new Promise((resolve) => {startupResolve = resolve;});
const windows = [];
const sessions = [];
const rpcClients = [];
const dialogCalls = [];

delete process.env.FOLEY_LANG;
const app = {
  getPreferredSystemLanguages: () => ['de-AT', 'en-US'],
  on(event, fn) {
    if (!appEvents.has(event)) appEvents.set(event, []);
    appEvents.get(event).push(fn);
  },
  async whenReady() {},
  exit(code) {exitCodes.push(code);},
};

const dialogs = {
  async showOpenDialog(...args) {dialogCalls.push(['open', ...args]); return {canceled: true, filePaths: []};},
  async showSaveDialog(...args) {dialogCalls.push(['save', ...args]); return {canceled: true, filePath: ''};},
  async showMessageBox(...args) {dialogCalls.push(['message', ...args]); return {response: 0, checkboxChecked: false};},
};

class FakeWebContents {
  constructor() {
    this.handlers = new Map();
    this.mainFrame = {url: 'app://studio/index.html'};
    this.openHandler = null;
    this.stops = 0;
    this.reloads = 0;
  }
  setWindowOpenHandler(fn) {this.openHandler = fn;}
  on(event, fn) {
    if (!this.handlers.has(event)) this.handlers.set(event, []);
    this.handlers.get(event).push(fn);
  }
  stop() {this.stops++;}
  reload() {this.reloads++;}
}

class FakeBrowserWindow {
  constructor(options) {
    this.options = options;
    this.webContents = new FakeWebContents();
    this.shown = 0;
    this.loaded = null;
    this.onceHandlers = new Map();
    windows.push(this);
  }
  once(event, fn) {
    if (!this.onceHandlers.has(event)) this.onceHandlers.set(event, []);
    this.onceHandlers.get(event).push(fn);
  }
  show() {this.shown++;}
  reload() {this.reloads = (this.reloads || 0) + 1;}
  async loadURL(url) {this.loaded = url; startupResolve(this);}
}

const protocol = {
  registerSchemesAsPrivileged(schemes) {protocolSchemes.push(schemes);},
};

const session = {
  fromPartition(partition) {
    const s = {
      partition,
      permissionRequest: null,
      permissionCheck: null,
      devicePermission: null,
      spellCheck: null,
      protocol: {
        handle(scheme, fn) {protocolHandlers.set(scheme, fn);},
      },
      webRequest: {
        onBeforeRequest(fn) {webRequestHandler = fn;},
      },
      setPermissionRequestHandler(fn) {s.permissionRequest = fn;},
      setPermissionCheckHandler(fn) {s.permissionCheck = fn;},
      setDevicePermissionHandler(fn) {s.devicePermission = fn;},
      setSpellCheckerEnabled(v) {s.spellCheck = v;},
    };
    sessions.push(s);
    return s;
  },
};

const ipcMain = {
  handle(channel, fn) {ipcHandler = {channel, fn};},
  removeHandler(channel) {if (ipcHandler?.channel === channel) ipcRemoved++;},
};

class FakeRpcClient {
  constructor(options) {
    this.options = options;
    this.calls = [];
    this.closeCode = null;
    rpcClients.push(this);
  }
  async call(method, params, timeout) {
    this.calls.push({method, params, timeout});
    if (method === 'hello') {
      return {protocol_version: 1, epoch: 'e-main', build: 'test', features: []};
    }
    if (method === 'shutdown') return {ok: true};
    if (method === 'project.close') {
      throw Object.assign(new Error('PROJECT_LOCKED'), {code: 'PROJECT_LOCKED',
        text: 'Das Projekt\n ist gesperrt. (PROJECT_LOCKED)', details: {by: 'x'}});
    }
    if (method === 'project.create') {
      return {project_id: UUID, name: 'demo', epoch: 'e-1', schema_version: 1};
    }
    if (method === 'media.info' && mediaInfo) {
      return {artifact_id: mediaInfo.artifact_id, path: mediaInfo.path,
        sha256: mediaInfo.sha256};
    }
    return {};
  }
  async close(grace) {this.closeCode = grace; return {code: 0};}
}

mock.module('electron', {
  namedExports: {
    app,
    BrowserWindow: FakeBrowserWindow,
    dialog: dialogs,
    ipcMain,
    protocol,
    session,
  },
});
mock.module('../main/lib/rpc_client.mjs', {namedExports: {RpcClient: FakeRpcClient}});
mock.module('../../../scripts/local-tools.mjs', {
  namedExports: {loadTools: () => new Map([['python', 'C:\\fake\\python.exe']])},
});

const uncaughtBefore = new Set(process.listeners('uncaughtException'));
const rejectionBefore = new Set(process.listeners('unhandledRejection'));
await import('../main/index.mjs');
const mainCrashHandlers = process.listeners('uncaughtException').filter(
  (fn) => !uncaughtBefore.has(fn) && /MAIN_CRASH/.test(Function.prototype.toString.call(fn)));
const mainRejectionHandlers = process.listeners('unhandledRejection').filter(
  (fn) => !rejectionBefore.has(fn) && /MAIN_REJECTION/.test(Function.prototype.toString.call(fn)));
const win = await startup;
const contents = win.webContents;
const ses = sessions[0];
const rpc = rpcClients[0];

test('main starts one trusted window and registers all handlers', async () => {
  assert.equal(windows.length, 1);
  assert.equal(win.loaded, 'app://studio/index.html');
  // Deutsches System: Fenster, Engine und native Dialoge starten deutsch.
  assert.deepEqual(win.options.webPreferences.additionalArguments, ['--foley-lang=de']);
  assert.equal(rpc.options.env.FOLEY_LANG, 'de');
  for (const [key, value] of Object.entries({sandbox: true, contextIsolation: true, nodeIntegration: false, webSecurity: true})) {
    assert.equal(win.options.webPreferences[key], value);
  }
  assert.equal(win.shown, 0);
  win.onceHandlers.get('ready-to-show')[0]();
  assert.equal(win.shown, 1);
  assert.equal(win.webContents.openHandler().action, 'deny');
  assert.deepEqual(protocolSchemes[0].map((x) => x.scheme), ['app', 'foley']);
  const foley = protocolSchemes[0][1].privileges;
  assert.equal(foley.supportFetchAPI, true);
  assert.equal(foley.corsEnabled, true);
  assert.equal(foley.bypassCSP, undefined);
  assert.equal(protocolHandlers.get('app') instanceof Function, true);
  assert.equal(protocolHandlers.get('foley') instanceof Function, true);
  assert.equal(typeof webRequestHandler, 'function');
  assert.equal(ses.spellCheck, false);
  assert.equal(ses.permissionRequest(null, null, () => {}), undefined);
  assert.equal(ses.permissionCheck(), false);
  assert.equal(ses.devicePermission(), false);
  assert.equal(ses.permissionRequest, ses.permissionRequest);
  assert.equal(ipcHandler.channel, 'studio:call');

  const appResponse = await protocolHandlers.get('app')(
    new Request('app://studio/index.html'));
  assert.equal(appResponse.status, 200);
  assert.match(appResponse.headers.get('Content-Type'), /text\/html/);
  assert.equal(appResponse.headers.get('X-Content-Type-Options'), 'nosniff');
  const csp = appResponse.headers.get('Content-Security-Policy').split('; ');
  assert.ok(csp.includes('connect-src foley:'));
  assert.ok(csp.includes("default-src 'none'"));
  assert.ok(!/https?:|ws:|\*/.test(csp.join(' ')));
  assert.equal((await protocolHandlers.get('app')(
    new Request('app://studio/index.html', {method: 'POST'}))).status, 405);
  assert.equal((await protocolHandlers.get('app')(
    new Request('app://other/index.html'))).status, 404);
  assert.equal((await protocolHandlers.get('app')(
    new Request('app://studio/not-allowed.js'))).status, 404);
  assert.equal((await protocolHandlers.get('foley')(
    new Request('foley://other/asset/' + 'a'.repeat(64)))).status, 404);
  assert.equal((await protocolHandlers.get('foley')(
    new Request('foley://media/asset/' + 'a'.repeat(64)))).status, 404);
  assert.equal((await protocolHandlers.get('app')(
    {method: 'GET', url: 'not-a-url'})).status, 404);
  assert.equal((await protocolHandlers.get('app')(
    new Request('app://studio/assets/missing-abcdefgh.js'))).status, 404);

  const requestCalls = [];
  webRequestHandler({url: 'app://studio/index.html'}, (v) => requestCalls.push(v));
  webRequestHandler({url: 'https://example.com/x'}, (v) => requestCalls.push(v));
  assert.deepEqual(requestCalls, [{cancel: false}, {cancel: true}]);

  let prevented = false;
  appEvents.get('web-contents-created')[0]({}, {
    on(event, fn) {if (event === 'will-attach-webview') fn({preventDefault: () => {prevented = true;}});},
  });
  assert.equal(prevented, true);

  const untrusted = await ipcHandler.fn(
    {sender: {}, senderFrame: contents.mainFrame}, {method: 'hello'});
  assert.deepEqual(untrusted, {ok: false, code: 'UNTRUSTED_SENDER'});
  contents.mainFrame.url = 'app://other';
  const badOrigin = await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame}, {method: 'hello'});
  assert.deepEqual(badOrigin, {ok: false, code: 'UNTRUSTED_ORIGIN'});
  contents.mainFrame.url = 'app://studio/index.html';
  const chosen = await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame},
    {method: 'os.choose', kind: 'create'});
  assert.deepEqual(chosen, {ok: true, value: null});
  assert.ok(dialogCalls.some((call) => call[0] === 'open' && call[1] === win));
  assert.equal(dialogCalls.at(-1)[2].title, 'Neues Projektverzeichnis wählen');
  assert.deepEqual(await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame},
    {method: 'ui.language', params: {lang: 'en'}}),
  {ok: true, value: {lang: 'en', engine: false}});
  const hello = await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame},
    {method: 'hello', params: {protocol_version: 1}});
  assert.equal(hello.ok, true);
  assert.equal(hello.value.protocol_version, 1);
  assert.deepEqual(await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame},
    {method: 'project.close', params: {}}),
  {ok: false, code: 'PROJECT_LOCKED', message: 'Das Projekt ist gesperrt.', details: {by: 'x'}});
  const denied = await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame},
    {method: 'os.execute'});
  assert.deepEqual(denied, {ok: false, code: 'UNKNOWN_METHOD'});
  const throwingPayload = Object.defineProperty({}, 'method', {
    get() {throw new Error('boom');},
  });
  const internal = await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame}, throwingPayload);
  assert.deepEqual(internal, {ok: false, code: 'INTERNAL_ERROR'});

  const projectRoot = await realpath(await mkdtemp(join(tmpdir(), 'foley-main-')));
  try {
    dialogs.showOpenDialog = async () => ({canceled: false, filePaths: [projectRoot]});
    const selected = await ipcHandler.fn(
      {sender: contents, senderFrame: contents.mainFrame}, {method: 'os.choose', kind: 'create'});
    assert.equal(selected.ok, true);
    const created = await ipcHandler.fn(
      {sender: contents, senderFrame: contents.mainFrame},
      {method: 'project.create', params: {path_token: selected.value.token}});
    assert.equal(created.ok, true);
    const mediaPath = join(projectRoot, 'art-1.wav');
    const payload = Buffer.from('RIFF....WAVE');
    await writeFile(mediaPath, payload);
    mediaInfo = {artifact_id: UUID, path: await realpath(mediaPath),
      sha256: createHash('sha256').update(payload).digest('hex')};
    const media = await ipcHandler.fn(
      {sender: contents, senderFrame: contents.mainFrame},
      {method: 'media.url', artifact_id: UUID});
    assert.equal(media.ok, true);
    assert.match(media.value.url, /^foley:\/\/media\/asset\/[a-f0-9]{64}$/);
    const served = await protocolHandlers.get('foley')(new Request(media.value.url));
    assert.equal(served.status, 200);
    assert.equal(served.headers.get('Access-Control-Allow-Origin'), 'app://studio');
    assert.equal(await served.text(), payload.toString());
  } finally {
    await rm(projectRoot, {recursive: true, force: true});
  }

  contents.handlers.get('will-navigate')[0]({preventDefault() {this.prevented = true;}});
  contents.handlers.get('will-redirect')[0]({preventDefault() {}});
  contents.handlers.get('did-start-navigation')[0]({}, 'app://studio/index.html', false, true);
  contents.handlers.get('did-start-navigation')[0]({}, 'app://studio/index.html', false, false);
  contents.handlers.get('did-start-navigation')[0]({}, 'app://studio/index.html', true, true);
  contents.handlers.get('unresponsive')[0]();
  const stop = contents.stop;
  contents.stop = () => {throw new Error('stop');};
  contents.handlers.get('unresponsive')[0]();
  contents.stop = stop;
  contents.handlers.get('render-process-gone')[0]();
  assert.equal(win.reloads, 1);

  let quitPrevented = false;
  appEvents.get('before-quit')[0]({preventDefault() {quitPrevented = true;}});
  assert.equal(quitPrevented, true);
  await new Promise((resolve) => setImmediate(resolve));
  appEvents.get('window-all-closed')[0]();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(exitCodes.at(-1), 0);
  assert.equal(ipcRemoved, 1);
  assert.equal(rpc.closeCode, 3000);
  assert.ok(rpc.calls.some((call) => call.method === 'shutdown'));
  contents.handlers.get('render-process-gone')[0]();
  assert.ok(mainCrashHandlers.length >= 1);
  assert.ok(mainRejectionHandlers.length >= 1);
  for (const handler of mainCrashHandlers) handler(new Error('crash'));
  for (const handler of mainRejectionHandlers) handler(new Error('rejection'), Promise.resolve());
  const afterFatal = await ipcHandler.fn(
    {sender: contents, senderFrame: contents.mainFrame},
    {method: 'hello', params: {protocol_version: 1}});
  assert.deepEqual(afterFatal, {ok: false, code: 'MAIN_CRASH'});
});
