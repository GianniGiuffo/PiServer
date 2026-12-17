// Preload in Actual's Node server. Never inspect a request or response body.
'use strict';
const { channel } = require('node:diagnostics_channel');
const { Resolver } = require('node:dns/promises');
const fs = require('node:fs');
const { appendFile, mkdir, readdir, readFile, unlink } = fs.promises;
const { BlockList, isIP } = require('node:net');
const { join } = require('node:path');

const directory = '/data/login-audit';
const day = 86400_000;
const tailnet = new BlockList();
tailnet.addSubnet('100.64.0.0', 10);
tailnet.addSubnet('fd7a:115c:a1e0::', 48, 'ipv6');

function gateway() {
  // Docker forwards host loopback traffic from the bridge gateway.
  const routes = fs.readFileSync('/proc/net/route', 'utf8').trim().split('\n');
  const route = routes.map(line => line.split(/\s+/)).find(row => row[1] === '00000000');
  return route && [...Buffer.from(route[2], 'hex')].reverse().join('.');
}

function classify(ua) {
  const browsers = [
    ['Edge', /Edg(?:e|A|iOS)?\/(\d{1,4})/i],
    ['Opera', /(?:OPR|Opera)\/(\d{1,4})/i],
    ['Samsung Internet', /SamsungBrowser\/(\d{1,4})/i],
    ['Firefox', /(?:Firefox|FxiOS)\/(\d{1,4})/i],
    ['Chrome', /(?:Chrome|CriOS)\/(\d{1,4})/i],
    ['Safari', /Version\/(\d{1,4})[^]*Safari\//i],
    ['curl', /curl\/(\d{1,4})/i],
  ];
  let browser = 'Sconosciuto';
  for (const [name, pattern] of browsers) {
    const m = pattern.exec(ua);
    if (m) {
      browser = name + ' ' + m[1];
      break;
    }
  }
  const os = ['iPhone', 'iPad', 'Android', 'Windows', 'CrOS', 'Macintosh', 'Linux']
    .find(label => ua.includes(label)) || 'Sconosciuto';
  return { os: os === 'Macintosh' ? 'macOS' : os, browser };
}

function eventFor(method, url, status) {
  const path = url.split('?', 1)[0].toLowerCase().replace(/\/$/, '');
  if (method === 'GET' && path === '/account/validate' && [200, 304].includes(status)) {
    return 'session_validated';
  }
  if (method !== 'POST' || !['/account/login', '/account/bootstrap'].includes(path)) return;
  if (status === 200) return path === '/account/login' ? 'login' : 'setup';
  if (status === 429) return 'rate_limited';
  if (status >= 400 && status < 500) return 'rejected';
  return 'error';
}

function metadata({ request, response, socket }, bridge) {
  const status = response.statusCode;
  const event = eventFor(request.method, request.originalUrl || request.url, status);
  if (!event) return;
  const peer = (socket.remoteAddress || '').replace(/^::ffff:/, '');
  const forwarded = request.headers['x-forwarded-for'] || '';
  // Only trust Serve's single, overwritten Tailnet address, never another container.
  const family = isIP(forwarded);
  const served = peer === bridge && request.headers['x-forwarded-proto'] === 'https' &&
    family && tailnet.check(forwarded, family === 6 ? 'ipv6' : 'ipv4');
  const ip = served ? forwarded : isIP(peer) ? peer : null;
  const ua = (request.headers['user-agent'] || '').slice(0, 1024);
  return { time: new Date().toISOString(), event, status, ip, source: served ? 'tailnet' : 'direct',
    ...classify(ua) };
}

async function deviceName(ip) {
  const dns = new Resolver({ timeout: 1500, tries: 1 });
  dns.setServers(['100.100.100.100']);
  try {
    const [host] = await dns.reverse(ip);
    const name = host.split('.')[0];
    return /^[a-z0-9][a-z0-9-]{0,62}$/i.test(name) ? name : null;
  } catch {
    return null;
  }
}

async function record(entry, dir = directory, lookup = deviceName) {
  entry.device = entry.source === 'tailnet' ? await lookup(entry.ip) : null;
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const file = join(dir, entry.time.slice(0, 10) + '.jsonl');
  await appendFile(file, JSON.stringify(entry) + '\n', { mode: 0o600 });
}

async function files(dir) {
  return (await readdir(dir)).filter(name => /^\d{4}-\d\d-\d\d\.jsonl$/.test(name)).sort();
}

async function prune(dir = directory, now = Date.now()) {
  await mkdir(dir, { recursive: true, mode: 0o700 });
  const oldest = new Date(now - 29 * day).toISOString().slice(0, 10);
  for (const file of await files(dir)) {
    if (file.slice(0, 10) < oldest) await unlink(join(dir, file));
  }
}

function warning() {
  console.error('Actual access audit: storage or collection failed');
}

function install() {
  const bridge = gateway();
  const cleanup = () => prune().catch(warning);
  cleanup();
  setInterval(cleanup, 3600_000).unref();
  channel('http.server.response.finish').subscribe(message => {
    // diagnostics_channel subscribers must never throw into the HTTP server.
    try {
      const entry = metadata(message, bridge);
      if (entry) record(entry).catch(warning);
    } catch {
      warning();
    }
  });
}

async function report() {
  const format = new Intl.DateTimeFormat('it-IT', {
    dateStyle: 'short', timeStyle: 'medium', timeZone: 'Europe/Rome',
  });
  const labels = { login: 'Accesso', setup: 'Configurazione', rejected: 'Respinto',
    rate_limited: 'Limitato', error: 'Errore', session_validated: 'Convalida' };
  const rows = [];
  for (const file of (await files(directory)).reverse()) {
    const text = await readFile(join(directory, file), 'utf8');
    for (const line of text.trim().split('\n')) {
      if (!line) continue;
      const row = JSON.parse(line);
      if (row.event !== 'session_validated' || process.argv.includes('--all')) rows.push(row);
    }
    if (rows.length >= 50) break;
  }
  rows.sort((a, b) => b.time.localeCompare(a.time));
  console.log('Ora italiana | Evento | IP | Dispositivo | Sistema | Browser');
  for (const row of rows.slice(0, 50)) {
    console.log([format.format(new Date(row.time)), labels[row.event], row.ip || '-',
      row.device || '-', row.os, row.browser].join(' | '));
  }
}

if (require.main === module) {
  report().catch(() => { warning(); process.exitCode = 1; });
} else if (process.argv[1] === '/app/app.js') {
  try { install(); } catch { warning(); }
}
module.exports = { eventFor, metadata, record, prune };

