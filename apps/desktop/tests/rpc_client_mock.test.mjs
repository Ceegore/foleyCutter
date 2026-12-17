import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';

class FakeStream extends EventEmitter {
  constructor() {
    super();
    this.chunks = [];
    this.writableNeedDrain = false;
    this.writeError = null;
    this.throwOnWrite = false;
  }
  write(line, encoding, callback) {
    if (this.throwOnWrite) throw new Error('write-throw');
    this.chunks.push(line);
    if (callback) callback(this.writeError);
    return true;
  }
  end() {this.ended = true;}
  resume() {}
}

class FakeChild extends EventEmitter {
  constructor() {
    super();
    this.stdin = new FakeStream();
    this.stdout = new FakeStream();
    this.stderr = new FakeStream();
    this.killed = false;
  }
  kill() {this.killed = true; return true;}
}

let currentChild;
mock.module('node:child_process', {
  namedExports: {spawn: () => (currentChild = new FakeChild())},
});
const {RpcClient, strictParse} = await import('../main/lib/rpc_client.mjs');

const makeClient = (options = {}) => new RpcClient({
  executable: process.execPath,
  args: ['fixture'],
  cwd: process.cwd(),
  methods: ['echo', 'delay'],
  ...options,
});
const line = (value) => Buffer.from(JSON.stringify(value) + '\n');
const request = () => JSON.parse(currentChild.stdin.chunks.at(-1));
const code = (name, uncertain) => (e) => e.code === name
  && (uncertain === undefined || e.uncertain === uncertain);

test('mock child succeeds and rejects invalid JSON/params locally', async () => {
  for (const text of ['"unterminated', '{a:1}', '{"a":1 "b":2}', '[1,2', 'true x',
                      '{"a" 1}', '{"a":1,}', '{"a":1', '[]', '{}', '[1,2]']) {
    if (text === '[]' || text === '{}' || text === '[1,2]') {
      assert.deepEqual(strictParse(text), JSON.parse(text));
    } else {
      assert.throws(() => strictParse(text), code('INVALID_JSON'));
    }
  }
  const c = makeClient();
  const pending = c.call('echo', {a: [1, {b: null}]});
  const line1 = request();
  currentChild.stdout.emit('data', line({v: 1, type: 'response', id: line1.id, result: {ok: 1}}));
  assert.deepEqual(await pending, {ok: 1});
  let deep = 1;
  for (let i = 0; i < 70; i++) deep = {deep};
  await assert.rejects(() => c.call('echo', deep), code('INVALID_PARAMS', false));
});

test('mock child stream errors reject pending requests', async () => {
  for (const [event, target, expected] of [
    ['child', null, 'CONTROLLER_ERROR'],
    ['stdin', 'stdin', 'STDIN_ERROR'],
    ['stdout', 'stdout', 'STDOUT_ERROR'],
    ['stderr', 'stderr', 'STDERR_ERROR'],
  ]) {
    const c = makeClient();
    const p = c.call('echo', {});
    const child = currentChild;
    if (event === 'child') child.emit('error', new Error('spawn'));
    else child[target].emit('error', new Error(event));
    await assert.rejects(p, code(expected, true));
    // Data after the failed session is ignored.
    child.stdout.emit('data', Buffer.from('{"late":true}\n'));
  }
});

test('mock child stdout endings and malformed envelopes fail the session', async () => {
  let c = makeClient();
  let p = c.call('echo', {});
  currentChild.stdout.emit('data', Buffer.from('{"v":1'));
  currentChild.stdout.emit('end');
  await assert.rejects(p, code('TRUNCATED_FRAME', true));

  c = makeClient();
  p = c.call('echo', {});
  currentChild.stdout.emit('end');
  await assert.rejects(p, code('STDOUT_CLOSED', true));

  for (const payload of [
    {v: 2, type: 'response', id: 'x', result: {}},
    {v: 1, type: 'response', id: 'x', error: {code: 1}},
    {v: 1, type: 'response', id: 'not-pending', result: {}},
  ]) {
    c = makeClient();
    p = c.call('echo', {});
    currentChild.stdout.emit('data', line(payload));
    await assert.rejects(p, code('PROTOCOL_ERROR', true));
  }
});

test('mock child handles timeouts, expired replies and reconnect limit', async () => {
  const c = makeClient();
  const first = c.call('echo', {}, 5);
  const firstId = request().id;
  await assert.rejects(first, code('TIMEOUT', true));
  currentChild.stdout.emit('data', line({v: 1, type: 'response', id: firstId, result: {}}));
  const ok = c.call('echo', {});
  currentChild.stdout.emit('data', line({v: 1, type: 'response', id: request().id, result: {ok: 2}}));
  assert.deepEqual(await ok, {ok: 2});
  for (let wave = 0; wave < 16; wave++) {
    const results = await Promise.allSettled(
      Array.from({length: 16}, () => c.call('echo', {}, 1)));
    for (const result of results) {
      assert.equal(result.status, 'rejected');
      assert.equal(result.reason.code, 'TIMEOUT');
    }
  }
  await assert.rejects(() => c.call('echo', {}), code('RECONNECT_REQUIRED', false));
});

test('mock child request frame/write failures and shutdown confirmation', async () => {
  const small = makeClient({maxLine: 256});
  await assert.rejects(() => small.call('echo', {x: 'a'.repeat(500)}), code('FRAME_LIMIT', false));

  let c = makeClient();
  currentChild.stdin.writeError = new Error('write');
  await assert.rejects(() => c.call('echo', {}), code('STDIN_ERROR', true));

  c = makeClient();
  const p = c.call('echo', {});
  currentChild.stdin.throwOnWrite = true;
  await assert.rejects(() => c.call('echo', {}), code('STDIN_ERROR', true));
  await assert.rejects(p, code('STDIN_ERROR', true));

  const closing = makeClient();
  await assert.rejects(() => closing.close(2), code('SHUTDOWN_UNCONFIRMED', true));
  assert.equal(currentChild.killed, true);
  await assert.rejects(() => closing.call('echo', {}), code('CONTROLLER_UNAVAILABLE', false));
});
