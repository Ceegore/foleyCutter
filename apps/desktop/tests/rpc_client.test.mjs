// RpcClient transport tests. Ported from the Starter Kit reference suite and
// adapted to the product's Node fixture instead of examples.rpc_client_fixture.
import test from 'node:test';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
import {RpcClient, strictParse} from '../main/lib/rpc_client.mjs';

const repo = resolve(fileURLToPath(new URL('../../..', import.meta.url)));
const fixture = fileURLToPath(new URL('./rpc_fixture.mjs', import.meta.url));
const client = opts => new RpcClient({
  executable: process.execPath,
  args: [fixture],
  cwd: repo,
  methods: ['echo', 'delay', 'crash', 'malformed', 'oversized', 'unknown'],
  ...opts,
});
const code = (name, uncertain) => e => e.code === name
  && (uncertain === undefined || e.uncertain === uncertain);

test('strict JSON: nested duplicates, unsafe numbers, surrogate, invalid syntax', () => {
  for (const s of [
    '{"a":{"b":1,"\\u0062":2}}', '1e999', '9007199254740992', '"\\ud800"',
    '[1,]', 'true false', '['.repeat(65) + '0' + ']'.repeat(65),
  ]) assert.throws(() => strictParse(s), code('INVALID_JSON'));
  assert.deepEqual(strictParse('{"a":["😀",2,false,null,1.25]}'),
    {a: ['😀', 2, false, null, 1.25]});
});

test('persistent correlated requests and remote errors', async () => {
  const c = client();
  try {
    const [a, b] = await Promise.all([
      c.call('echo', {v: 'Tür 😀'}), c.call('echo', {v: 2})]);
    assert.deepEqual(a, {v: 'Tür 😀'});
    assert.deepEqual(b, {v: 2});
    await assert.rejects(c.call('unknown'), e => e.remote && e.code === 'UNKNOWN_METHOD' && e.message === 'UNKNOWN_METHOD' && typeof e.text === 'string' && typeof e.details === 'object');
    assert.deepEqual(await c.call('echo', {ok: true}), {ok: true});
  } finally {
    assert.equal((await c.close()).code, 0);
  }
});

test('timeout uncertain, late reply ignored, no retry', async () => {
  const c = client();
  try {
    await assert.rejects(c.call('delay', {original: true}, 10), code('TIMEOUT', true));
    assert.deepEqual(await c.call('echo', {next: true}), {next: true});
  } finally {
    await c.close();
  }
});

test('bounded pending and invalid request before write', async () => {
  const c = client({maxPending: 1});
  try {
    const p = c.call('delay');
    await assert.rejects(c.call('echo'), code('BACKPRESSURE', false));
    await p;
    for (const x of [NaN, Infinity, undefined, 9007199254740992, new Date()])
      await assert.rejects(c.call('echo', {x}), code('INVALID_PARAMS', false));
    await assert.rejects(c.call('not-allowed'), code('BAD_REQUEST', false));
  } finally {
    await c.close();
  }
});

test('crash rejects all pending and prevents further calls', async () => {
  const c = client();
  try {
    const results = await Promise.allSettled([c.call('crash'), c.call('echo')]);
    assert.ok(results.every(x => x.status === 'rejected' && x.reason.uncertain));
    await assert.rejects(c.call('echo'), code('CONTROLLER_UNAVAILABLE', false));
  } finally {
    await c.close();
  }
});

for (const method of ['malformed', 'oversized']) {
  test(`${method} frame fails session`, async () => {
    const c = client({maxLine: 1024});
    try {
      await assert.rejects(c.call(method), code('PROTOCOL_ERROR', true));
      await assert.rejects(c.call('echo'), code('CONTROLLER_UNAVAILABLE', false));
    } finally {
      await c.close();
    }
  });
}

test('shutdown timeout kills an unresponsive child', async () => {
  const c = new RpcClient({
    executable: process.execPath,
    args: ['-e', 'setInterval(()=>{},1000)'],
    cwd: repo,
    methods: ['echo'],
  });
  const result = await c.close(20);
  assert.ok(result);
});

test('invalid configuration and request values are rejected locally', async () => {
  for (const opts of [
    {executable: 'node'}, {cwd: 'relative'}, {args: [1]}, {methods: 'echo'},
    {maxPending: 0}, {maxPending: 65}, {maxLine: 127}, {maxLine: 1024 * 1024 + 1},
  ]) assert.throws(() => new RpcClient({
    executable: process.execPath, args: [fixture], cwd: repo, methods: ['echo'], ...opts,
  }), code('BAD_CONFIG', false));
  const c = client();
  try {
    await assert.rejects(c.call('echo', {}, 0), code('BAD_REQUEST', false));
    await assert.rejects(c.call('echo', {}, 15 * 60 * 1000 + 1), code('BAD_REQUEST', false));
    await assert.rejects(c.call('echo', []), code('BAD_REQUEST', false));
    await assert.rejects(c.close(0), code('BAD_GRACE', false));
    await assert.rejects(c.close(30001), code('BAD_GRACE', false));
  } finally {
    await c.close();
  }
});
