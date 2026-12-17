import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, realpath, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

let mode = 'unified';
const chain = {
  use() {return this;},
  parse() {
    if (mode === 'unified') throw new Error('parser');
    return {};
  },
};
mock.module('unified', {namedExports: {unified: () => chain}});
mock.module('../main/lib/request_ast.mjs', {
  namedExports: {
    extractRequests() {
      if (mode === 'weird') throw new Error('not-a-code');
      throw new Error('KNOWN_CODE');
    },
  },
});
const {createBridge, createProjectTokenStore} = await import('../main/bridge.mjs');

test('markdown parser and extractor exceptions map to bridge codes', async () => {
  const root = await realpath(await mkdtemp(join(tmpdir(), 'foley-parse-')));
  try {
    const bridge = createBridge({
      client: {
        async call(method) {
          if (method === 'project.create') return {project_id: 'p-1', name: 'demo'};
          return {};
        },
      },
      tokens: createProjectTokenStore(),
      compiled: {'project.create': {}, 'request.parse': {}},
      validateParams() {},
      validateResult() {},
      dialogs: {async show() {return {canceled: false, filePaths: [root]};}},
      registry: {register() {}, handle() {}, revoke() {}, clear() {}},
    });
    const choice = await bridge.dispatch({method: 'os.choose', kind: 'create'});
    await bridge.dispatch({method: 'project.create', params: {path_token: choice.token}});
    mode = 'unified';
    await assert.rejects(() => bridge.dispatch({method: 'request.parse',
      params: {markdown: 'text'}}), (e) => e.code === 'MARKDOWN_PARSE');
    mode = 'weird';
    await assert.rejects(() => bridge.dispatch({method: 'request.parse',
      params: {markdown: 'text'}}), (e) => e.code === 'MARKDOWN_PARSE');
  } finally {
    await rm(root, {recursive: true, force: true});
  }
});
