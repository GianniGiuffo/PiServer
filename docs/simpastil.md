# Simpastil sul mini PC

[Server ufficiale](https://github.com/LucaPisl/simpastil) per la sincronizzazione
Android e la console web. Il progetto Compose `simpastil` è separato dagli
altri servizi. [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)
termina HTTPS su `8473` e inoltra a `127.0.0.1:34857`. Niente Funnel,
Cloudflare, inoltro dal router o porta host per PostgreSQL. Homepage mostra
il container API in **Servizi principali** senza entrare nella rete del database.

## Primo accesso

Con Tailscale connesso, da PowerShell eseguire il comando solo quando si è
pronti a creare il primo amministratore.

```powershell
tailscale ssh tommaso@mini-pc 'cd /opt/raspberry-server/data/simpastil && docker compose --env-file secret/compose.env run --rm --no-deps provision rotate-bootstrap'
```

Entro 30 minuti aprire `https://<TAILSCALE_FQDN>:8473/#/setup` e inserire il
codice monouso, email e password. Evitare di condividere il codice. Attivare
il secondo fattore e conservare i codici di recupero. Per Android creare una
chiave monouso in **Keys** e usare `https://<TAILSCALE_FQDN>:8473` come server.
Il profilo `smtp` è disattivato. Senza posta si usano chiavi e link manuali
per il recupero. Nella v1.3.0 il worker senza SMTP si riavviava di continuo.

## Ledger e sincronizzazione

Sul mini PC il Medication Ledger è attivo dal 29 dicembre 2026. La nuova
installazione predefinita lo lascia inattivo. Il passaggio è irreversibile.
Al ripristino usare uno snapshot con Ledger attivo e verificare che
`GET /api/v1/capabilities` restituisca `medicationLedgerActive: true` e
`recordedMiss: true`. Non ripetere l'attivazione su un database già migrato.
Vedere i [limiti del ripristino e della compatibilità](https://github.com/LucaPisl/simpastil/blob/v1.3.0/DEPLOYMENT.md#appendix-medication-ledger-activation).

Sul telefono con Tailscale connesso premere **Settings → Sync → Sync now**.
Le scorte iniziali possono precedere le cancellazioni in coda. Verificare
**Synced** e, in **Fix sync problems → Copy diagnostics**, controllare che
`Unsent changes` e `awaitingLedger` siano entrambi a zero. Verificare anche
**Record missed doses** nelle impostazioni dei promemoria.

Due snapshot locali aggiuntivi, con tag `pre-ledger` e `post-ledger`, si trovano
nel repository Restic `data/simpastil/backups/restic-ledger` con password in
`data/simpastil/secret/restic-ledger-password`. Per recuperare lo stato
successivo al passaggio scegliere `post-ledger`. Il backup notturno sul
Raspberry prosegue separatamente.

## Installazione da zero

Sul mini PC, come utente Docker e operatore Tailscale con Homepage già
raggiungibile su HTTPS 443. La directory `data/` è esclusa da Git. I segreti
sono protetti dalla directory a permessi 0700. Non rigenerarli al ripristino.

```bash
set -euo pipefail
cd /opt/raspberry-server
repo=$PWD
source scripts/read-stack-path.sh
fqdn=$(read_stack_value .env TAILSCALE_FQDN)
tag=$(read_stack_value .env.example SIMPASTIL_RELEASE)
test ! -e data/simpastil
install -d -m 0700 data/simpastil
cd data/simpastil
(umask 022 && git clone --depth 1 --branch "$tag" https://github.com/LucaPisl/simpastil.git upstream)
openssl s_client -connect "$(tailscale ip -4):443" -servername "$fqdn" \
  -verify_hostname "$fqdn" -verify_return_error </dev/null 2>/dev/null |
  openssl x509 -out cert.pem
chmod 644 cert.pem
bash upstream/scripts/init-deploy.sh --domain "$fqdn" --https-port 8473 \
  --project simpastil --secrets-dir "$PWD/secret" --backup-dir "$PWD/backups" \
  --tls host-proxy --cert "$PWD/cert.pem"
sed -i -e 's/^API_HOST_PORT=8473$/API_HOST_PORT=34857/' \
  -e "/^COMPOSE_FILE=/s|$|:$repo/compose.simpastil.yaml|" secret/compose.env
printf '%s\n' SIMPASTIL_UPDATE_CHECK=off NGINX_HOST_IP=127.0.0.1 >> secret/compose.env
git -C upstream rev-parse HEAD > secret/revision
dc=(docker compose --env-file "$PWD/secret/compose.env")
"${dc[@]}" config --quiet
"${dc[@]}" up -d --build --wait --wait-timeout 180
"${dc[@]}" ps
curl -fsS http://127.0.0.1:34857/api/v1/health/ready
tailscale serve --bg --https=8473 --set-path=/ http://127.0.0.1:34857
tailscale serve status
```

Attendere lo stato `healthy` dell'API. Controllare `tailnet only` e
`/api/v1/health/ready` da un altro nodo. Il certificato pubblico serve a
registrare l'impronta nei backup. A ogni rinnovo aggiornare `cert.pem`
con lo stesso comando, ricreare `scheduled-backup` e verificare l'impronta
sui client. La chiave privata TLS resta in Tailscale.

## Backup e ripristino

Il timer di `rack-pi` avvia il backup di stato del mini PC. Prima di fermare
altri servizi, `scripts/stage-simpastil.sh` usa il generatore di backup della
release installata per creare un nuovo dump PostgreSQL in formato custom,
manifest e inventario dei permessi. Verifica i checksum e include `secret/`
e `cert.pem`. Un errore interrompe il backup. Lo staging viene rimosso
all'uscita. Il volume PostgreSQL live resta escluso. Le copie locali in
`backups/` (periodiche e prima delle migrazioni) restano indipendenti.

1. Dal repository Restic `minipc/state`, ripristinare in una directory privata
   lo stesso `/srv/raspberry-server/staging/simpastil.XXXXXXXX` completo.
   Verificare `sha256sum -c checksums.sha256` dentro `export/bundle`.
2. Su un host di recupero con Docker Compose e Node.js, ricostruire sotto
   `/opt/raspberry-server/data/simpastil` la directory privata con `secret/`,
   `cert.pem`, `backups/` vuota e `upstream/` alla revisione di `secret/revision`.
   Copiare anche `export/bundle` sotto la stessa directory. Conservare i permessi
   e verificare i percorsi assoluti in `secret/compose.env`.
3. Usare un **progetto nuovo**, rete e porta libere. Dalla directory ripristinata
   eseguire la [procedura ufficiale](https://github.com/LucaPisl/simpastil/blob/v1.3.0/DEPLOYMENT.md#restore-into-a-fresh-project).

```bash
base=$PWD
set -a
. "$base/secret/compose.env"
set +a
export API_HOST_PORT=34858 SIMPASTIL_SUBNET=10.200.9.0/24
cd upstream
docker compose build
./scripts/restore.sh --project simpastil-restore --input-dir "$base/export/bundle" \
  --jwt-public-key "$base/secret/jwt_public.pem" --totp-key "$base/secret/totp_encryption_key" \
  --outbox-key "$base/secret/delivery_payload_key" --tls-cert "$base/cert.pem"
curl -fsS http://127.0.0.1:34858/api/v1/health/ready
```

Prima di passare al progetto recuperato verificare login e sincronizzazione.
Adeguare nome progetto e porta in `secret/compose.env`, container in Homepage
e destinazione di Serve. Avviare il backup periodico e provare un nuovo dump.
Conservare il vecchio volume fino a verifica conclusa.

## Aggiornamenti

Renovate segue `SIMPASTIL_RELEASE` in `.env.example`. Dopo la revisione
della PR leggere le note di migrazione e verificare uno snapshot Restic.
In `data/simpastil/upstream` recuperare e selezionare il tag approvato
con `git fetch origin tag "$tag"` e `git switch --detach "$tag"`. Verificare
il Compose risultante, compresi binding, servizi, immagini e digest PostgreSQL.
Seguire [Upgrade](https://github.com/LucaPisl/simpastil/blob/main/DEPLOYMENT.md#upgrade)
con `--env-file "$PWD/../secret/compose.env"`. Ricostruire insieme API e backup,
controllare la readiness e registrare `git rev-parse HEAD > ../secret/revision`.
Riprovare lo staging dopo ogni aggiornamento perché usa `writeBackupBundle`
dell'immagine upstream.