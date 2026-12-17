// Local JSONL peer for RpcClient tests. It is a test fixture, not a product controller.
import readline from 'node:readline';

const methods = new Set(['echo', 'delay', 'crash', 'malformed', 'oversized', 'unknown']);
const rl = readline.createInterface({input: process.stdin, crlfDelay: Infinity});

function send(response) {
  const data = Buffer.from(JSON.stringify(response) + '\n', 'utf8');
  // Fragment across two synchronous writes, including multi-byte characters.
  // Keeping them in one tick prevents responses to concurrent requests from
  // interleaving at the byte level.
  process.stdout.write(data.subarray(0, 17));
  process.stdout.write(data.subarray(17));
}

function reply(id, result) {
  send({v: 1, type: 'response', id, result});
}

function error(id, code = 'UNKNOWN_METHOD') {
  send({v: 1, type: 'response', id, error: {
    code, message: 'synthetic peer error', retryable: false, details: {},
  }});
}

rl.on('line', line => {
  let req;
  try {
    req = JSON.parse(line);
  } catch {
    process.stdout.write('{"v":1,"v":1}\n');
    return;
  }
  const method = req?.method;
  if (!methods.has(method)) {
    error(req?.id);
    return;
  }
  if (method === 'crash') {
    process.exit(7);
  }
  if (method === 'malformed') {
    process.stdout.write('{"v":1,"v":1}\n');
    return;
  }
  if (method === 'oversized') {
    process.stdout.write('x'.repeat(4096));
    return;
  }
  if (method === 'delay') {
    setTimeout(() => reply(req.id, req.params), 150);
    return;
  }
  if (method === 'unknown') {
    error(req.id);
    return;
  }
  reply(req.id, req.params);
});

rl.on('close', () => process.exit(0));
