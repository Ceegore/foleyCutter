import {test, mock} from 'node:test';
import assert from 'node:assert/strict';
import * as realFs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {join} from 'node:path';
import {tmpdir} from 'node:os';

const fakeHandle = (path) => ({
  async stat() {return realFs.lstat(path, {bigint: true});},
  async read() {return {bytesRead: 0};},
  async close() {},
});

mock.module('node:fs/promises', {
  namedExports: {...realFs, open: async (path) => fakeHandle(path)},
});
const {createMediaRegistry} = await import('../main/lib/media_registry.mjs');

test('read returning zero bytes fails registration', async () => {
  const root = await realFs.realpath(
    await realFs.mkdtemp(join(tmpdir(), 'foley-media-zero-')));
  try {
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
