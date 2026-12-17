import {test, mock} from 'node:test';
import assert from 'node:assert/strict';

let exitResolve;
const exited = new Promise((resolve) => {exitResolve = resolve;});
const app = {on() {}, async whenReady() {}, exit(code) {exitResolve(code);}};
mock.module('electron', {
  namedExports: {
    app,
    BrowserWindow: class {},
    dialog: {},
    ipcMain: {removeHandler() {}},
    protocol: {registerSchemesAsPrivileged() {}},
    session: {},
  },
});
mock.module('../../../scripts/local-tools.mjs', {
  namedExports: {loadTools: () => new Map([['python', 'python']])},
});
mock.module('../main/lib/rpc_client.mjs', {
  namedExports: {
    RpcClient: class {
      async call(method) {
        if (method === 'hello') {
          return {protocol_version: 2, epoch: 'e', build: 'b', features: []};
        }
        return {};
      }
      async close() {}
    },
  },
});
await import('../main/index.mjs');

test('startup rejects a protocol version mismatch', async () => {
  assert.equal(await exited, 1);
});
