import {test, mock} from 'node:test';
import assert from 'node:assert/strict';

let exitResolve;
const exited = new Promise((resolve) => {exitResolve = resolve;});
let startupResolve;
const startup = new Promise((resolve) => {startupResolve = resolve;});
const appEvents = new Map();
const rpcClients = [];
let exitCode = null;

const app = {
  on(event, fn) {
    if (!appEvents.has(event)) appEvents.set(event, []);
    appEvents.get(event).push(fn);
  },
  async whenReady() {},
  exit(code) {exitCode = code;exitResolve(code);},
};
class FakeWebContents {
  constructor() {
    this.mainFrame = {url: 'app://studio/index.html'};
  }
  setWindowOpenHandler() {}
  on() {}
  stop() {}
  reload() {}
}
class FakeBrowserWindow {
  constructor() {
    this.webContents = new FakeWebContents();
  }
  once() {}
  show() {}
  async loadURL() {startupResolve();}
}
const session = {
  fromPartition() {
    return {
      setPermissionRequestHandler() {},
      setPermissionCheckHandler() {},
      setDevicePermissionHandler() {},
      setSpellCheckerEnabled() {},
      protocol: {handle() {}},
      webRequest: {onBeforeRequest() {}},
    };
  },
};
const ipcMain = {
  handle() {},
  removeHandler() {},
};
class FakeRpcClient {
  constructor() {
    this.shutdownError = false;
    this.closeError = false;
    rpcClients.push(this);
  }
  async call(method) {
    if (method === 'hello') {
      return {protocol_version: 1, epoch: 'e', build: 'b', features: []};
    }
    if (method === 'shutdown' && this.shutdownError) throw new Error('shutdown failed');
    return {};
  }
  async close() {
    if (this.closeError) throw new Error('close failed');
  }
}
mock.module('electron', {
  namedExports: {
    app,
    BrowserWindow: FakeBrowserWindow,
    dialog: {showOpenDialog: async () => ({canceled: true, filePaths: []})},
    ipcMain,
    protocol: {registerSchemesAsPrivileged() {}},
    session,
  },
});
mock.module('../main/lib/rpc_client.mjs', {namedExports: {RpcClient: FakeRpcClient}});
mock.module('../../../scripts/local-tools.mjs', {
  namedExports: {loadTools: () => new Map([['python', 'python']])},
});
await import('../main/index.mjs');

test('shutdown failures exit 1 and late before-quit stays a no-op', async () => {
  await startup;
  const client = rpcClients[0];
  client.shutdownError = true;
  client.closeError = true;
  appEvents.get('window-all-closed')[0]();
  assert.equal(await exited, 1);
  assert.equal(exitCode, 1);
  let prevented = false;
  appEvents.get('before-quit')[0]({preventDefault() {prevented = true;}});
  assert.equal(prevented, false);
});
