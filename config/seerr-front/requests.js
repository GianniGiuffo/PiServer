// Seerr 3.5.2 RequestList keys its wrappers by request ID. Never associate by
// display order or title. If the key changes, leave the original card alone.
(() => {
  'use strict';
  const base = '/seerr-bridge/requests';
  const labels = {
    choice: 'Scegli il risultato', waiting: 'In attesa della scelta del richiedente',
    review: 'Verifica il titolo', matching: 'Ricerca in corso', decided: 'Conferma ricevuta',
    fallback_prepare: 'Ricerca alternativa', fallback_command_intent: 'Ricerca alternativa',
    running: 'In coda', monitoring: 'Monitorato · nuova ricerca alle 03:00',
    needs_attention: 'Interrotto · serve una verifica', stopped: 'Monitoraggio interrotto',
    done: 'Disponibile su Jellyfin', indexing: 'In indicizzazione', future: 'In attesa di uscita',
    deferred: 'Verifica rimandata · servizio non disponibile', queued: 'In coda',
    approved: 'In coda', pending: 'In coda', downloading: 'In download',
    paused: 'In pausa', scheduled: 'Programmato', completed: 'In indicizzazione',
    available: 'Disponibile', failed: 'Download fallito', cancelled: 'Annullato', denied: 'Rifiutato'
  };
  const causes = {mismatch: 'Associazione da verificare', account: 'Account da verificare', tracks: 'Verificare le tracce',
    cancelled: 'Download annullato', source: 'Ricerca non disponibile'};
  function node(tag, value, cls) {
    const n = document.createElement(tag);
    if (value != null) n.textContent = value;
    if (cls) n.className = cls;
    return n;
  }
  let lastFilter;
  function showRequests() {
    const filter = document.querySelector('select#filter');
    if (!filter) { lastFilter = null; return; }
    if (filter === lastFilter) return;
    lastFilter = filter;
    if (filter.value === 'pending' && !new URLSearchParams(location.search).has('filter')) {
      filter.value = 'all';
      filter.dispatchEvent(new Event('change', {bubbles:true}));
    }
  }
  function cards() {
    const items = new Map();
    if (!/^\/(?:(?:users\/\d+|profile)\/)?requests\/?$/.test(location.pathname)) {
      lastFilter = null;
      for (const card of document.querySelectorAll('[data-testid="request-card"]')) {
        const key = Object.keys(card).find(k => k.startsWith('__reactFiber$'));
        for (let fiber = card[key]; fiber; fiber = fiber.return) {
          const id = fiber.memoizedProps?.request?.id;
          const el = card.querySelector('[data-testid="request-card-title"]');
          if (Number.isInteger(id) && el) { items.set(String(id), el); break; }
        }
      }
      return items;
    }
    showRequests();
    for (const el of document.querySelectorAll('div.py-2')) {
      const key = Object.keys(el).find(k => k.startsWith('__reactFiber$'));
      const id = /^request-list-(\d+)$/.exec(el[key]?.key)?.[1];
      if (id) items.set(id, el);
    }
    return items;
  }
  function render(el, id, row) {
    if (el.dataset.testid === 'request-card-title') {
      const badge = el.querySelector(':scope > .seerr-transfer');
      if (!row || row.state !== 'running') return badge?.remove();
      const entry = row.progress.find(p => p.state === 'downloading') || row.progress[0];
      const label = (labels[entry?.state] || labels.running) +
        (entry?.pct != null ? ' · ' + entry.pct + '%' : '');
      if (badge?.textContent === label) return;
      const next = node('span', label, 'seerr-transfer text-indigo-300 text-xs font-semibold');
      if (badge) badge.replaceWith(next); else el.append(next);
      return;
    }
    const prior = el.querySelector(':scope > .seerr-result');
    const serial = JSON.stringify(row);
    if (!row) return prior?.remove();
    if (prior?.version === serial || prior?.busy) return;
    const box = node('section', null, 'seerr-result');
    box.version = serial;
    const root = box.attachShadow({mode: 'open'});
    root.append(node('style', `
      :host{display:block;color:#e5e7eb;font-size:14px;line-height:1.55}
      section{margin:4px 1px 0;padding:12px 16px;border:1px solid #374151;border-radius:12px;background:#1f2937}
      strong{font-size:14px;display:block;color:#c7d2fe}
      small{display:block;color:#cbd5e1;font-size:13px;margin:4px 0;overflow-wrap:anywhere}
      button{color:white;background:#374151;border:1px solid #4b5563;font:inherit;
        border-radius:7px;cursor:pointer;padding:7px 12px;margin:6px 6px 0 0;text-align:left;overflow-wrap:anywhere}
      button:hover,button:focus-visible{background:#4338ca;border-color:#a5b4fc}
      button:disabled{opacity:.6;cursor:wait}button.primary{background:#4f46e5}
      progress{accent-color:#818cf8;max-width:100%;width:240px;height:10px;display:block}
      details{margin-top:5px}summary{cursor:pointer;color:#c7d2fe}
    `));
    const panel = node('section');
    root.append(panel);
    const active = row.progress.filter(p => p.state === 'downloading');
    const single = row.progress.length === 1 ? row.progress[0] : null;
    const status = row.state === 'running' ? (active.length ? 'downloading' : single?.state || 'queued') : row.state;
    const pct = row.state === 'running' ? single?.pct : row.state === 'queued' ? row.percent : null;
    const head = labels[status] || 'Verifica in corso';
    panel.append(node('strong', head + (pct != null ? ' · ' + pct + '%' : '')));
    if (pct != null) {
      const bar = node('progress');
      bar.max = 100;
      bar.value = pct;
      bar.setAttribute('aria-label', head);
      panel.append(bar);
    }
    if (row.parts.length) panel.append(node('small', row.parts.map(([s, n, total]) =>
      'Stagione ' + s + ' · ' + n + '/' + total + ' disponibili').join('   /   ')));
    if (row.parts.length && row.progress.length && row.state !== 'done') {
      const more = node('details');
      more.open = !!prior?.shadowRoot?.querySelector('details[open]');
      more.append(node('summary', 'Dettagli episodi'));
      for (const p of row.progress) more.append(node('small',
        'S' + p.season + ' E' + p.episode + ' · ' + (labels[p.state] || 'In verifica') +
        (p.pct != null ? ' · ' + p.pct + '%' : '')));
      panel.append(more);
    }
    if (row.details) {
      const d = row.details;
      const info = [d.account, d.match, causes[d.reason],
        d.arr === 'unreachable' ? 'Servizio alternativo non disponibile' : null].filter(Boolean);
      if (info.length && row.state !== 'done') panel.append(node('small', info.join(' · ')));
    }
    const message = node('small');
    message.setAttribute('role', 'status');
    function button(label, action, index) {
      if (!row.actions.includes(action)) return;
      const b = node('button', label, action === 'select' ? 'primary' : '');
      b.type = 'button';
      b.onclick = async () => {
        if (box.busy) return;
        if (action === 'stop' && !confirm('Interrompere il monitoraggio di questa richiesta?')) return;
        box.busy = true;
        root.querySelectorAll('button').forEach(x => x.disabled = true);
        try {
          const resp = await fetch(base + '/' + id, {method:'POST',
            headers:{'Content-Type':'application/json','X-Seerr-Choice':'1'},
            body:JSON.stringify({action, index, nonce:row.nonce})});
          message.textContent = resp.ok ? 'Scelta ricevuta' : 'Richiesta cambiata. Aggiorna la pagina.';
          if (resp.ok && ['select','alternative'].includes(action)) {
            const url = new URL(location.href);
            url.searchParams.set('filter','all');
            url.searchParams.delete('page');
            location.assign(url.href);
          }
          if (!resp.ok) box.version = null;
        } catch { message.textContent = 'Servizio non raggiungibile'; box.version = null; }
        box.busy = false;
        setTimeout(refresh, 1200);
      };
      panel.append(b);
      return b;
    }
    if (['choice', 'review'].includes(row.state)) {
      panel.append(node('small', row.options?.length
        ? row.options.length + ' risultati · Seleziona un titolo per avviare il download. Per i contenuti mancanti verrà usata la ricerca alternativa.'
        : 'Nessun risultato verificabile. Puoi riprovare o autorizzare la ricerca alternativa.'));
      row.options?.forEach((item, index) => {
        const title = item.name + (item.year ? ' (' + item.year + ')' : '') +
          (item.available?.length ? ' · ' + item.available.map(n => 'S' + n).join(', ') : '');
        const b = button(title, 'select', index);
        if (!b) return;
        b.style.display = 'flow-root';
        if (item.cover) {
          const img = node('img'); img.src = item.cover; img.alt = ''; img.loading = 'lazy';
          img.style.cssText = 'float:left;width:60px;height:90px;object-fit:cover;margin:0 12px 0 0;border-radius:4px';
          b.prepend(img);
        }
        const meta = [...(item.genres || []), item.duration && item.duration + ' min'].filter(Boolean).join(' · ');
        if (meta) b.append(node('small', meta));
        if (item.plot) b.append(node('small', item.plot));
      });
      panel.append(node('div'));
    }
    button('Cerca alternativa', 'alternative');
    button('Riprova', 'retry');
    button(row.state === 'choice' ? 'Annulla richiesta' : 'Ferma monitoraggio', 'stop');
    panel.append(message);
    if (prior) prior.replaceWith(box);
    else el.append(box);
  }
  let pending = false;
  async function refresh() {
    if (pending || document.hidden) return;
    const items = cards();
    if (!items.size) return;
    pending = true;
    try {
      const response = await fetch(base + '?ids=' + [...items.keys()].join(','), {cache:'no-store'});
      const rows = response.ok ? await response.json() : {};
      for (const [id, el] of items) if (el.isConnected) render(el, id, rows[id]);
    } catch { for (const el of items.values()) el.querySelector('.seerr-result')?.remove(); }
    finally { pending = false; }
  }
  let timer;
  new MutationObserver(list => {
    if (!location.pathname.includes('/requests') && !document.querySelector('[data-testid="request-card"]')) return;
    if (!list.some(m => [...m.addedNodes].some(n => n.nodeType === 1 && !n.classList.contains('seerr-result')))) return;
    clearTimeout(timer);
    timer = setTimeout(refresh, 300);
  }).observe(document.body, {subtree:true, childList:true});
  document.addEventListener('visibilitychange', refresh);
  setInterval(refresh, 8000);
  refresh();
})();
