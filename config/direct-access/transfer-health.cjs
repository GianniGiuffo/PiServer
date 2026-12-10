const http = require('node:http');
const DHT = require('hyperdht');

const checkTimeoutMs = 1800;
const cacheMs = 10000;

async function checkPairDrop() {
  const response = await fetch('http://pairdrop:3000/config', {
    redirect: 'error',
    signal: AbortSignal.timeout(checkTimeoutMs),
  });
  await response.body?.cancel();
  return response.status === 200;
}

async function checkAlterSend() {
  // An empty port range makes HyperDHT ask the OS for an available port.
  const dht = new DHT({ port: [0, 0], bootstrap: [], nodes: [], ephemeral: true });
  let timer;
  const timeout = new Promise((resolve) => {
    timer = setTimeout(resolve, checkTimeoutMs, false);
  });
  try {
    const ping = dht
      .ping({ host: process.env.ALTERSEND_RELAY_IPV4, port: 49737 }, { retry: false })
      .then((reply) => reply.error === 0);
    return await Promise.race([ping, timeout]);
  } finally {
    clearTimeout(timer);
    await dht.destroy();
  }
}

function cachedStatus(check) {
  let nextCheck = 0;
  let result;
  return () => {
    const now = Date.now();
    if (now >= nextCheck) {
      nextCheck = now + cacheMs;
      result = check().then((healthy) => healthy ? 200 : 503, () => 503);
    }
    return result;
  };
}

const checks = new Map([
  ['pairdrop', cachedStatus(checkPairDrop)],
  ['altersend', cachedStatus(checkAlterSend)],
]);

http.createServer(async (request, response) => {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    response.writeHead(405, { Allow: 'GET, HEAD' }).end();
    return;
  }

  const route = /^\/(pairdrop|altersend)\/health$/.exec(request.url);
  if (!route) {
    response.writeHead(404).end();
    return;
  }

  const code = await checks.get(route[1])();
  response.writeHead(code, {
    'Cache-Control': 'no-store',
  }).end();
}).listen(8080, '0.0.0.0');
