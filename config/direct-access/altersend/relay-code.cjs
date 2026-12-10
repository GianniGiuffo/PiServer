const http = require('node:http');
const { readFile } = require('node:fs/promises');

const headers = {
  'Content-Type': 'text/html; charset=utf-8',
  'Cache-Control': 'no-store',
  'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
  'Referrer-Policy': 'no-referrer',
};

function page(code) {
  return `<!doctype html>
<html lang="it">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Codice relay AlterSend</title>
<style>
  :root { color-scheme: light dark; font-family: system-ui, sans-serif; }
  main { max-width: 35rem; margin: 3rem auto; padding: 0 1rem; }
  input { box-sizing: border-box; width: 100%; padding: .65rem; font: 1rem monospace; }
  button { margin: .75rem 0; padding: .6rem 1rem; font: inherit; }
</style>
<main>
  <h1>Codice relay AlterSend</h1>
  <p>Nell’app apri Impostazioni → Connessione → Relay self-hosted e incolla il codice.</p>
  <input id="code" aria-label="Codice relay" value="${code}" readonly>
  <button type="button" id="copy">Copia codice</button>
  <span id="feedback" aria-live="polite"></span>
  <p><a href="/">Torna alla Homepage</a> · <a href="https://altersend.com/download">Scarica AlterSend</a></p>
</main>
<script>
  const field = document.getElementById('code');
  document.getElementById('copy').addEventListener('click', async () => {
    const feedback = document.getElementById('feedback');
    try {
      await navigator.clipboard.writeText(field.value);
      feedback.textContent = 'Copiato';
    } catch {
      field.focus();
      field.select();
      feedback.textContent = 'Copia il codice selezionato';
    }
  });
</script>
</html>`;
}

http.createServer(async (request, response) => {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    response.writeHead(405, { Allow: 'GET, HEAD' }).end();
    return;
  }
  if (!['/', '/altersend-code', '/altersend-code/'].includes(request.url)) {
    response.writeHead(404).end();
    return;
  }
  let code;
  try {
    code = (await readFile('/run/altersend-code/relay-code', 'utf8')).trim();
  } catch {
    code = '';
  }
  if (!/^relay:[a-f0-9]{64}@(\d{1,3}\.){3}\d{1,3}$/.test(code)) {
    response.writeHead(503, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' })
      .end('Codice relay temporaneamente indisponibile.');
    return;
  }
  response.writeHead(200, headers).end(request.method === 'HEAD' ? undefined : page(code));
}).listen(8080, '0.0.0.0');
