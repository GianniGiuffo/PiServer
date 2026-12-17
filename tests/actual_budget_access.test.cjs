const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { eventFor, metadata, record, prune } = require('../config/actual-budget/access.cjs');

const gateway = '172.18.0.1';
function message(ip = '100.80.1.2', peer = gateway, agent = 'Chrome/132.0 Edg/135.1 (Windows)') {
  return {
    request: {
      originalUrl: '/account/login?token=private', method: 'POST',
      headers: {
        'x-forwarded-for': ip, 'x-forwarded-proto': 'https',
        'user-agent': agent + ' private', 'x-actual-token': 'private', cookie: 'private',
      },
      body: { password: 'private' },
    },
    response: { statusCode: 200 },
    socket: { remoteAddress: '::ffff:' + peer },
  };
}

test('distinguish sign-in from cached validation and skip unrelated endpoints', () => {
  assert.equal(eventFor('POST', '/account/login', 200), 'login');
  assert.equal(eventFor('POST', '/account/login/', 400), 'rejected');
  assert.equal(eventFor('POST', '/account/login', 429), 'rate_limited');
  assert.equal(eventFor('GET', '/account/validate', 304), 'session_validated');
  assert.equal(eventFor('GET', '/account/validate', 200), 'session_validated');
  assert.equal(eventFor('GET', '/account/validate', 401), undefined);
  assert.equal(eventFor('POST', '/sync/sync', 200), undefined);
  assert.equal(eventFor('GET', '/health', 200), undefined);
});

test('accept a single Tailscale address from the Docker gateway only', () => {
  const entry = metadata(message(), gateway);
  assert.equal(entry.ip, '100.80.1.2');
  assert.equal(entry.os, 'Windows');
  assert.equal(entry.browser, 'Edge 135');
  assert.equal(metadata(message('fd7a:115c:a1e0::abcd'), gateway).source, 'tailnet');
  assert.equal(metadata(message('100.80.1.2', '172.18.0.5'), gateway).ip, '172.18.0.5');
  for (const spoofed of ['100.80.1.2, 100.100.0.1', '1.1.1.1', '100.63.1.2', 'untrusted']) {
    assert.equal(metadata(message(spoofed), gateway).ip, gateway);
  }
  assert.equal(metadata(message(undefined, gateway, 'iPhone Version/18.0 Safari/604'), gateway).browser, 'Safari 18');
  assert.equal(metadata(message(undefined, gateway, 'Android Firefox/145.0'), gateway).browser, 'Firefox 145');
});

test('store only whitelisted fields, prune daily files after 30 UTC days', async t => {
  const dir = await fs.mkdtemp(join(tmpdir(), 'actual-test-'));
  t.after(() => fs.rm(dir, { recursive: true, force: true }));
  const entry = metadata(message(), gateway);
  entry.time = '2026-12-01T22:00:00Z';
  await record(entry, dir, async () => 'test-device');
  const raw = await fs.readFile(join(dir, '2026-12-01.jsonl'), 'utf8');
  assert(!raw.includes('private'));
  assert.equal(JSON.parse(raw).device, 'test-device');
  await fs.writeFile(join(dir, 'notes'), '');
  await prune(dir, Date.parse('2026-12-30T12:00:00Z'));
  assert.equal((await fs.readdir(dir)).length, 2);
  await prune(dir, Date.parse('2026-12-31T00:00:00Z'));
  assert.deepEqual(await fs.readdir(dir), ['notes']);
});
