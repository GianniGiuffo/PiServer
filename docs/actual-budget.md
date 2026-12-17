# Actual Budget sul mini PC

Actual Budget gira nello stack `core`. La Homepage del mini PC lo mostra in
**Finanze**, sotto **Automazione e controllo**. Si apre nella Tailnet su
`https://TAILSCALE_FQDN:8471/`. Tailscale Serve termina HTTPS e inoltra a
`127.0.0.1:5006`. Homepage controlla lo stato attraverso una rete Docker
dedicata. L'app conserva bilanci e database in `${DATA_DIR}/actual-budget`
sull'SSD.

## Installazione

In `/opt/raspberry-server/.env` aggiungere `ACTUAL_BUDGET_IMAGE` con il valore
di `.env.example`. Da `/opt/raspberry-server` avviare il container.

```bash
docker compose config --quiet
docker compose pull actual-budget
docker compose up -d --wait actual-budget
docker compose exec -T --user 0 actual-budget chmod 0700 /data
curl -fsS http://127.0.0.1:5006/health
```

Per impostare la password prima di attivare la route, da un dispositivo con
accesso SSH via Tailscale eseguire `ssh -N -L 5006:127.0.0.1:5006 mini-pc`
con il consueto utente SSH. Aprire `http://localhost:5006/`, impostare la
password del server e conservarla nel gestore delle password. Chiudere il
tunnel SSH al termine.

Sul mini PC abilitare la route dedicata con l'utente operatore di Tailscale,
oppure con `sudo`, e ricreare Homepage per collegarla alla rete Docker.

```bash
tailscale serve --bg --https=8471 --set-path=/ http://127.0.0.1:5006
tailscale serve status
docker compose up -d --no-deps homepage
```

Da un dispositivo autorizzato nella Tailnet aprire **Finanze → Actual Budget**.
Se la policy Tailscale limita le porte, deve consentire al dispositivo di
raggiungere `mini-pc:8471` via TCP.

[Installazione Docker di Actual Budget](https://actualbudget.org/docs/install/docker/) ·
[HTTPS con Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)

## Registro degli accessi

Da PowerShell, il primo comando mostra gli ultimi 50 eventi di login in ora
italiana. Il secondo include anche le richieste di convalida riuscite.

```powershell
tailscale ssh tommaso@mini-pc bash /opt/raspberry-server/scripts/actual-budget-access.sh
tailscale ssh tommaso@mini-pc bash /opt/raspberry-server/scripts/actual-budget-access.sh --all
```

**Accesso** indica un login riuscito con la configurazione a password del
server. **Respinto** e **Limitato** indicano un errore del client o il
superamento del limite di richieste. **Convalida** indica che Actual ha
verificato una sessione o una chiave API. Può avvenire automaticamente,
anche subito dopo il login. Una sessione salvata può restare valida con il
dispositivo spento. Il registro non misura la presenza online.

Il modulo `config/actual-budget/access.cjs` viene caricato da Node tramite
`NODE_OPTIONS`. Osserva le risposte HTTP di login, configurazione iniziale
e convalida. Per le richieste HTTPS inoltrate da Tailscale Serve tramite il
gateway Docker registra l'IP della Tailnet e cerca il nome del nodo con
MagicDNS. Se non riesce a risolverlo, conserva l'IP e mostra `-`. Per i
collegamenti diretti registra l'IP visto dal container. Browser e sistema
operativo sono dedotti dallo User-Agent e possono risultare imprecisi.

I file giornalieri in `/data/login-audit/` sono riservati a root (directory
`0700`, file `0600`). La pulizia avviene all'avvio e ogni ora e mantiene il
giorno UTC corrente e i 29 precedenti. Il registro esclude corpi delle
richieste e risposte, URL, intestazioni complete, password, token e bilanci.
L'eventuale copia completa di `/data` include anche il registro.

I test locali si eseguono con `node --test tests/actual_budget_access.test.cjs`.
Dopo gli aggiornamenti di Actual controllare che il processo avvii ancora
`/app/app.js` e verificare con un accesso di prova che gli eventi vengano
scritti. Se la raccolta fallisce, cercare `Actual access audit` nei log
del container. Il modulo lascia proseguire le richieste anche in caso di
errore di scrittura.

## Backup e ripristino

Per salvare un bilancio usare **Settings → Data → Export data** e conservare
lo ZIP in una posizione protetta. Per ripristinarlo, importarlo dalla
schermata di selezione dei bilanci. Per una copia completa del server,
fermare `actual-budget` e copiare `${DATA_DIR}/actual-budget` preservando
permessi e proprietari. Ripristinare quella directory a container fermo e
riavviarlo con la versione compatibile con i dati copiati. Il backup Restic
automatico del mini PC non include questa directory.

[Backup ed esportazione di Actual Budget](https://actualbudget.org/docs/backup-restore/backup/)

## Aggiornamenti

Renovate monitora la versione e il digest di `ACTUAL_BUDGET_IMAGE` sulla
branch `master`. Dopo aver esaminato le note di rilascio, salvato i dati e
approvato la PR, riportare il valore aggiornato nel `.env` del mini PC.

```bash
docker compose pull actual-budget
docker compose up -d --wait actual-budget
curl -fsS http://127.0.0.1:5006/health
```

Aprire l'app dalla Tailnet e verificare che un bilancio esistente si apra e
si sincronizzi. [Note di rilascio di Actual Budget](https://github.com/actualbudget/actual/releases)
