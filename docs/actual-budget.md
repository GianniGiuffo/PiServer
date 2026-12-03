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
