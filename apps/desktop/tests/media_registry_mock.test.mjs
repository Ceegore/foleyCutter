import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import * as realFs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {join} from 'node:path';
import {tmpdir} from 'node:os';

const realOpen = realFs.open;
let openMode = 'zero';
let openCalls = 0;
const zeroHandle = (path) => ({
  async stat() {return realFs.lstat(path, {bigint: true});},
  async read() {return {bytesRead: 0};},
  async close() {},
});

mock.module('node:fs/promises', {
  namedExports: {
    ...realFs,
    async open(path, flags) {
      openCalls++;
      if (openMode === 'stream' && openCalls > 1) {
        return {
          async stat() {return realFs.lstat(path, {bigint: true});},
          createReadStream() {throw new Error('stream');},
          async close() {throw new Error('close');},
        };
      }
      return openMode === 'zero' ? zeroHandle(path) : realOpen(path, flags);
    },
  },
});
const {createMediaRegistry} = await import('../main/lib/media_registry.mjs');

test('read returning zero bytes fails registration', async () => {
  const root = await realFs.realpath(
    await realFs.mkdtemp(join(tmpdir(), 'foley-media-zero-')));
  try {
    openMode = 'zero';openCalls = 0;
    const path = join(root, 'clip.wav');
    const data = Buffer.from('0123456789');
    await realFs.writeFile(path, data);
    const hash = createHash('sha256').update(data).digest('hex');
    const registry = await createMediaRegistry({root});
    await assert.rejects(() => registry.register({path, sha256: hash}), /MEDIA_CHANGED/);
  } finally {
    await realFs.rm(root, {recursive: true, force: true});
  }
});

test('stream creation failure closes the handle and returns 404', async () => {
  const root = await realFs.realpath(
    await realFs.mkdtemp(join(tmpdir(), 'foley-media-stream-')));
  try {
    openMode = 'stream';openCalls = 0;
    const path = join(root, 'clip.wav');
    const data = Buffer.from('0123456789');
    await realFs.writeFile(path, data);
    const hash = createHash('sha256').update(data).digest('hex');
    const registry = await createMediaRegistry({root});
    const {url} = await registry.register({path, sha256: hash});
    assert.equal((await registry.handle(new Request(url))).status, 404);
  } finally {
    await realFs.rm(root, {recursive: true, force: true});
  }
});
