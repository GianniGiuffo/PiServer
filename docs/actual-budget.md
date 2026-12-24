# Actual Budget sul mini PC

Le due schede in **Finanze** aprono server indipendenti. Ogni istanza ha
password, bilanci, sessioni e configurazione bancaria propri. Entrambe usano
la stessa immagine `ACTUAL_BUDGET_IMAGE` e hanno una rete Docker dedicata
con Homepage per il controllo di stato.

| Scheda | Servizio Compose | Tailscale Serve HTTPS | Backend locale | Directory sotto `DATA_DIR` |
| --- | --- | --- | --- | --- |
| Conto Tommaso | `actual-budget` | `8471` | `127.0.0.1:5006` | `actual-budget` |
| Conto Chiara | `actual-budget-chiara` | `8472` | `127.0.0.1:5007` | `actual-budget-chiara` |

## Installazione

In `/opt/raspberry-server/.env` impostare `ACTUAL_BUDGET_IMAGE` al valore
di `.env.example`. Dalla directory del progetto eseguire

```bash
docker compose config --quiet
docker compose pull actual-budget actual-budget-chiara
docker compose up -d --no-deps --wait actual-budget actual-budget-chiara
for service in actual-budget actual-budget-chiara; do
  docker compose exec -T --user 0 "$service" chmod 0700 /data
done
```

Al primo avvio, prima di abilitare le route, creare dal PC un tunnel con
`ssh -N -L 5006:127.0.0.1:5006 -L 5007:127.0.0.1:5007 tommaso@mini-pc`.
Aprire `http://localhost:5006/` e `http://localhost:5007/` e impostare una
password distinta su ogni server nuovo. Conservare le password nel gestore
delle password. Chiudere il tunnel e, sul mini PC, abilitare le route.

```bash
tailscale serve --bg --https=8471 --set-path=/ http://127.0.0.1:5006
tailscale serve --bg --https=8472 --set-path=/ http://127.0.0.1:5007
tailscale serve status
docker compose up -d --no-deps --wait homepage
```

Verificare che entrambe le route riportino `tailnet only`. Se la Tailnet
limita le porte, consentire a ciascun dispositivo solo la porta necessaria.
Per configurare Enable Banking usare l'indirizzo HTTPS dell'istanza corretta
anche nell'URL di ritorno, inclusa la porta, seguito da `/enablebanking/auth_callback`.

[Installazione Docker di Actual Budget](https://actualbudget.org/docs/install/docker/) ·
[HTTPS con Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)

## Registro degli accessi

Da PowerShell, il primo comando mostra gli ultimi 50 eventi di login in ora
italiana. Il terzo legge il registro di Chiara. Il secondo include anche le richieste di convalida riuscite.

```powershell
tailscale ssh tommaso@mini-pc bash /opt/raspberry-server/scripts/actual-budget-access.sh
tailscale ssh tommaso@mini-pc bash /opt/raspberry-server/scripts/actual-budget-access.sh --all
tailscale ssh tommaso@mini-pc bash /opt/raspberry-server/scripts/actual-budget-access.sh --chiara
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

Per esportare un singolo bilancio usare **Settings → Data → Export data**.
Conservare lo ZIP in una posizione protetta e, se necessario, importarlo dalla
schermata di selezione dei bilanci sull'istanza corretta.

Ogni notte `scripts/backup.sh` richiama `scripts/stage-actual-budget.sh`.
Per ciascun server copia tutta `/data` a container fermo e riavvia subito il
servizio se era attivo. Controlla la presenza di `server-files/account.sqlite`
e `user-files` prima di procedere. Lo snapshot di stato Restic comprende le
copie sotto `${STAGING_DIR}/actual.XXXXXXXX/<servizio>/`, inclusi il registro
degli accessi e i dati bancari sincronizzati. Il suffisso cambia ad ogni
esecuzione. Le copie temporanee sono rimosse anche in caso di errore.

Per ripristinare un server, estrarre lo snapshot in una directory privata
seguendo la [procedura Restic](backup-and-restore.md). Individuare la
directory del servizio nella copia di staging. Verificare che contenga il
database e i file utente. Fermare solo il servizio interessato, conservare
la directory corrente per il rollback e ripristinare la copia completa in
`${DATA_DIR}/<servizio>` con proprietario `root:root` e modalità `0700` sulla
directory. Riavviare il servizio e verificare accesso e bilanci. Non unire
i file di due istanze o snapshot diversi.

Test della copia e del riavvio in caso di errore con `bash tests/actual_budget_backup.sh`.

[Backup ed esportazione di Actual Budget](https://actualbudget.org/docs/backup-restore/backup/)

## Aggiornamenti

Renovate monitora la versione e il digest di `ACTUAL_BUDGET_IMAGE` sulla
branch `master`. Dopo aver esaminato le note di rilascio, salvato i dati e
approvato la PR, riportare il valore aggiornato nel `.env` del mini PC.

```bash
docker compose pull actual-budget actual-budget-chiara
docker compose up -d --no-deps --wait actual-budget actual-budget-chiara
curl -fsS http://127.0.0.1:5006/health
curl -fsS http://127.0.0.1:5007/health
```

Aprire entrambe le istanze dalla Tailnet e verificare che un bilancio esistente si apra e
si sincronizzi. [Note di rilascio di Actual Budget](https://github.com/actualbudget/actual/releases)
