# Backup e ripristino

Questa pagina descrive anche la modalità standalone storica, nella quale il
repository è collegato direttamente al mini PC. La modalità raccomandata con il
Raspberry usa invece il timer e il disco USB su `rack-pi`; la migrazione completa
è in [rack-pi.md](rack-pi.md). Lo stesso `scripts/backup.sh` supporta entrambe:
con `RESTIC_SKIP_RETENTION=true` il mini PC aggiunge snapshot a Rest Server
append-only e retention/prune vengono eseguiti localmente dal Raspberry.

## Backup di stato

Ogni notte `scripts/backup.sh` crea uno snapshot Restic cifrato contenente:

- `.env`;
- configurazioni reali dei siti e `backup.env`;
- directory completa di Vaultwarden;
- [Simpastil](simpastil.md#backup-e-ripristino), dump PostgreSQL a caldo,
  manifest, permessi, chiavi e configurazione in `STAGING_DIR/simpastil.XXXXXXXX`;
- entrambe le istanze [Actual Budget](actual-budget.md#backup-e-ripristino),
  copiate a turno a servizio fermo nella directory di staging prima del
  trasferimento, con riavvio immediato delle istanze attive;
- Pi-hole e Caddy;
- database e impostazioni Uptime Kuma;
- Penpot sul mini PC, con dump PostgreSQL, asset e oggetti dei progetti, `.env`, Compose, Caddyfile e route Tailscale. Per il ripristino vedere [Penpot](penpot.md#ripristino);
- volume del relay AlterSend Personal se contiene `seed.hex`, più il relativo
  `.env` se presente. Il seed conserva l'identità del relay. Dopo il
  ripristino, rigenerare il codice con l'IPv4 corrente e riattivare cron e
  Tailscale Serve. [Ripristino AlterSend](direct-access.md#backup-e-rollback)
- database/configurazione Jellyfin, esclusi log, cache, metadata generati e
  transcodifiche;
- database e configurazione Seerr;
- database e configurazioni di Radarr, Sonarr, Prowlarr, qBittorrent,
  esclusi log, cache e copertine ricostruibili;
- configurazione, utenti, sessioni e richieste del downloader;
- database e configurazioni di Aurral, Lidarr, slskd e Navidrome;
- configurazione Nextcloud e dump PostgreSQL;
- configurazione/database Stirling PDF e definizioni pipeline;
- dati di configurazione ONLYOFFICE e connettore nel dump DB Nextcloud;
- dump PostgreSQL Immich;
- configurazione e dump PostgreSQL n8n, inclusa la tabella
  `ai_chat_memory` con la cronologia delle chat;

Vaultwarden, Pi-hole, Uptime Kuma, Jellyfin, Seerr, Radarr, Sonarr, Prowlarr,
qBittorrent, il downloader e i quattro servizi musicali vengono fermati
brevemente per rendere coerenti i rispettivi database e file di stato.
Nextcloud entra in maintenance mode soltanto durante il proprio dump PostgreSQL
e torna disponibile appena il dump è completo. n8n e Immich vengono fermati
mentre viene creato il loro dump PostgreSQL. Immich riparte subito dopo il dump;
gli altri servizi fermati ripartono nella fase finale del backup, anche in caso
di errore.

Prima di un upgrade major di Jellyfin usare un backup completo che includa
anche i metadata ricostruibili ma necessari per un rollback identico:

```bash
sudo JELLYFIN_FULL_BACKUP=true bash scripts/backup.sh
```

`JELLYFIN_FULL_BACKUP=true` rimuove soltanto l'esclusione dei metadata per
quella esecuzione; log e transcodifiche temporanee restano esclusi.

Prima di fermare qualsiasi servizio viene verificata la leggibilità effettiva
del repository con `restic cat config`, senza cache né lock e con timeout di
30 secondi. Un repository non disponibile lascia le applicazioni online.
Per Rest Server, `run-restic-backup.py` sorveglia anche il trasferimento: se il
repository diventa illeggibile, interrompe Restic e lascia allo script il
riavvio dei servizi. I backup riusciti mantengono il timeout di trasferimento
configurato; non vengono interrotti soltanto perché sono lunghi.

Stirling PDF viene fermato per rendere coerente il database locale in
`stirling-pdf/configs` e riavviato dalla cleanup anche in caso di errore.
ONLYOFFICE 9.3.1 usa PostgreSQL incorporato: il backup genera `onlyoffice.sql`
con `pg_dump`, senza copiare la directory PostgreSQL live. Il segreto JWT e la
password amministratore Stirling sono nella `.env`, le chiavi persistenti in
`onlyoffice/data`, mentre il connettore è salvato con le app e il DB Nextcloud.
Per il ripristino specifico vedere [documents.md](documents.md#ripristino).

### Contenuti esclusi dal backup di stato

- `/srv/media`, quindi file Nextcloud, foto/video Immich, media Jellyfin,
  musica e download;
- database PostgreSQL live;
- Redis/Valkey;
- cache e thumbnail ricostruibili;
- checkout e release del sito.
- cache, log, pacchetti OCR scaricabili e output documenti Stirling/ONLYOFFICE.

## Backup dei dati di tutti gli utenti

Il repository dei contenuti risiede sul disco dedicato del Raspberry in
`/mnt/rack-backup/repositories/minipc/photos`. Il timer giornaliero
`rack-backup.timer` avvia il job tra le 04:15 e le 05:15, nel fuso
`Europe/Rome`.
`scripts/remote-backup.sh` tenta nell'ordine lo stato del mini PC, Nextcloud
e Immich. Se un passaggio fallisce, il job tenta comunque gli altri e riporta
l'errore.

| Tag | Sorgenti e contenuto |
| --- | --- |
| `nextcloud` | `/srv/media/nextcloud`, con i file di tutti gli utenti, il dump PostgreSQL, la configurazione, le app personalizzate e i temi presenti |
| `photos` | `/srv/media/immich` per intero, con foto e video di tutti gli utenti, e il dump PostgreSQL |

Nextcloud è in manutenzione con il cron sospeso per il dump e la copia dei
propri file. Immich rimane disponibile durante la copia dei contenuti. Il suo
dump precede la scansione, quindi un nuovo upload avvenuto durante la copia
può essere abbinato al database nello snapshot successivo. Film, serie,
musica e download richiedono un proprio backup se devono essere recuperabili.

Ogni snapshot dei contenuti include il proprio dump sotto
`/var/cache/raspberry-server/photos/database-dumps/`. Usare il dump nello
stesso snapshot dei file durante un ripristino. Le istruzioni per attivare i
due servizi su entrambi gli host sono in
[rack-pi.md](rack-pi.md#7-backup-dei-dati-di-immich-e-nextcloud).

## Configurazione Restic

Esempio con disco USB montato in `/mnt/piserver-backup`:

Individuare UUID e filesystem senza basarsi sul nome variabile `/dev/sdX`:

```bash
lsblk -f
sudo blkid
sudo install -d -m 0750 /mnt/piserver-backup
```

Per un filesystem `ext4`, aggiungere a `/etc/fstab` una riga con l'UUID reale:

```fstab
UUID=UUID_REALE /mnt/piserver-backup ext4 defaults,noatime,nofail,x-systemd.automount,x-systemd.idle-timeout=10min,x-systemd.device-timeout=10s 0 2
```

L'automount consente di recuperare il disco dopo una riconnessione; il timeout
di inattività smonta il filesystem reale dieci minuti dopo l'ultima operazione,
riducendo il tempo nel quale una rimozione fisica sarebbe pericolosa. Applicare
la configurazione e verificare che origine e filesystem siano quelli attesi:

```bash
sudo systemctl daemon-reload
sudo mount /mnt/piserver-backup
findmnt -T /mnt/piserver-backup
```

Soltanto dopo questa verifica creare il marker identificativo:

```bash
sudo touch /mnt/piserver-backup/.piserver-restic-backup
```

Configurare poi Restic:

```bash
sudo install -d -m 0700 /etc/restic /etc/raspberry-server
sudo sh -c 'umask 077; openssl rand -base64 48 > /etc/restic/password'
sudo tee /etc/raspberry-server/backup.env >/dev/null <<'EOF'
RESTIC_REPOSITORY=/mnt/piserver-backup/restic-piserver
RESTIC_PASSWORD_FILE=/etc/restic/password
RESTIC_MOUNTPOINT=/mnt/piserver-backup
EOF
sudo chmod 600 /etc/raspberry-server/backup.env /etc/restic/password

sudo bash -c '
  set -a
  source /etc/raspberry-server/backup.env
  set +a
  restic init
'
```

`scripts/check-backup-target.sh` richiede un mount reale, rifiuta `autofs` e
percorsi locali sostitutivi e verifica il marker o la configurazione del
repository Restic. In questo modo un disco assente o errato non può far
scrivere il backup sull'SSD del server.

Per SFTP/S3 usare il relativo `RESTIC_REPOSITORY` e omettere
`RESTIC_MOUNTPOINT`. Eventuali credenziali restano in `backup.env`, mode `0600`.

La password Restic deve avere almeno due copie indipendenti fuori dal server e
non deve esistere soltanto dentro Vaultwarden.

## Primo backup e verifica

```bash
cd /opt/raspberry-server
sudo bash scripts/backup.sh

sudo bash -c '
  set -a
  source /etc/raspberry-server/backup.env
  set +a
  restic snapshots --latest 5
  restic check --read-data-subset=5%
  restic ls latest --tag pi-server |
    grep -E "vaultwarden|pihole|uptime-kuma|seerr|radarr|sonarr|prowlarr|qbittorrent|streamingcommunity|aurral|lidarr|slskd|navidrome|nextcloud.sql|immich.sql|n8n.sql"
'

sudo systemctl enable --now backup.timer backup-recovery.timer
systemctl list-timers backup.timer
sudo bash scripts/refresh-backup-status.sh auto
```

L'ultimo comando inizializza la banda **Backup Restic** di Homepage usando lo
snapshot più recente disponibile e il prossimo avvio effettivo del timer.
Dopo ogni esecuzione `backup.sh` aggiorna automaticamente stato, ultimo
successo e prossimo avvio; un errore conserva la data dell'ultimo backup
riuscito e imposta lo stato su **Fallito**. `backup-status.timer`, installato
insieme alle altre unità, riallinea il prossimo orario ogni cinque minuti.
`backup-recovery.timer` controlla ogni cinque minuti soltanto quando l'ultimo
backup riuscito ha più di 26 ore. Se il supporto è tornato disponibile, avvia
subito il backup perso senza attendere la notte seguente. Non opera quando
`backup.timer` è disabilitato.

Ogni esecuzione ha inoltre un lock esclusivo e timeout espliciti. Per un
repository locale, Restic rimuove automaticamente gli eventuali lock rimasti
da un processo interrotto, dopo avere verificato che nessun altro backup sia
attivo. La cache locale sotto `/var/cache/raspberry-server` evita che prune
ricarichi e ricostruisca inutilmente gli indici a ogni esecuzione.

## Rimozione e riconnessione del disco USB

Non scollegare il supporto mentre `backup.service` è attivo. Prima della
rimozione:

```bash
sudo systemctl stop backup.timer backup-recovery.timer
sudo systemctl stop backup.service
sudo sync
sudo umount /mnt/piserver-backup
```

Dopo che `umount` termina, non accedere di nuovo al percorso prima di avere
scollegato il disco: l'automount lo monterebbe nuovamente. Dopo la
riconnessione:

```bash
sudo systemctl start backup.timer backup-recovery.timer
```

Il recovery timer monta e verifica il supporto soltanto se il backup è
scaduto. Per forzare immediatamente una verifica e un backup:

```bash
cd /opt/raspberry-server
sudo bash scripts/check-backup-target.sh
sudo systemctl start backup.service
sudo journalctl -u backup.service -n 100 --no-pager
```

Se una rimozione improvvisa produce errori di filesystem, non inizializzare e
non formattare il disco. Identificare prima la partizione con `lsblk -f`,
smontarla e usare `fsck` sul dispositivo esatto; non eseguire `fsck` su un
filesystem montato.

La retention standalone è di 7 snapshot giornalieri, 4 settimanali e 12 mensili. I vecchi
snapshot con tag storico `raspberry-server` non vengono eliminati
automaticamente dal nuovo tag `pi-server`.

Su `rack-pi` la conservazione dipende dal tag. Lo stato del mini PC e del
Raspberry conserva 14 giorni, 2 mesi settimanali e 1 anno mensile. Immich
(`photos`) conserva 7 giorni, 1 mese settimanale e 6 mesi mensili. Gli
snapshot `nextcloud` e i tag storici restano conservati senza scadenza
automatica. Ogni snapshot è un punto di ripristino datato e permette di
recuperare le versioni dei file presenti a quella data. La conservazione
degli snapshot Nextcloud può far crescere l'occupazione del repository.

## Restore test non distruttivo

```bash
restore_dir=$(mktemp -d)
sudo bash -c "
  set -a
  source /etc/raspberry-server/backup.env
  set +a
  restic restore latest --tag pi-server \
    --include '/srv/raspberry-server/data/vaultwarden/**' \
    --target '${restore_dir}'
"
sudo find "${restore_dir}" -type f | head
echo "Test conservato in ${restore_dir}; ispezionarlo prima di eliminarlo."
```

Non importare il JSON Vaultwarden sopra un vault già ripristinato: l'import non
deduplica e creerebbe copie.

### Verifica a campione dei contenuti sul Raspberry

La verifica è separata dai timer di backup. Attendere la conclusione del
job, controllare il suo esito e aprire il repository dei contenuti da
`rack-pi`. Per il primo backup, verificare che esistano i nuovi snapshot
di entrambi i tag.

```bash
sudo journalctl -u rack-backup.service --no-pager -n 100
sudo jq '{status, photos_last_success, nextcloud_last_success, next_run}' \
  /srv/rack-pi/data/monitoring/backup.json
sudo -i
set -euo pipefail
source /etc/rack-pi/backup.env
contents=(restic -r "${PHOTOS_REPOSITORY}" --password-file "${PHOTOS_PASSWORD_FILE}")
"${contents[@]}" snapshots --tag "${PHOTOS_TAG:-photos}"
"${contents[@]}" snapshots --tag "${NEXTCLOUD_TAG:-nextcloud}"
```

In quella shell sostituire `ID_IMMICH` e `ID_NEXTCLOUD` con gli ID appena
verificati. Da ciascun elenco scegliere un file effettivo. Per Immich
scegliere una foto e un video originali da `upload` o `library`. Per Nextcloud
scegliere un file dalla directory `files` di un utente.

```bash
immich_snapshot=ID_IMMICH
nextcloud_snapshot=ID_NEXTCLOUD
"${contents[@]}" ls --recursive "${immich_snapshot}" /srv/media/immich
"${contents[@]}" ls --recursive "${nextcloud_snapshot}" /srv/media/nextcloud
```

Sostituire i tre percorsi di esempio con quelli scelti e ripristinare in una
directory di prova. Il comando estrae solo i file indicati. Verificare che i
campioni si aprano e che i dump contengano SQL.

```bash
immich_photo='/srv/media/immich/upload/PERCORSO_FOTO'
immich_video='/srv/media/immich/upload/PERCORSO_VIDEO'
nextcloud_file='/srv/media/nextcloud/UTENTE/files/PERCORSO_FILE'
restore_test=$(mktemp -d)
dump_dir=/var/cache/raspberry-server/photos/database-dumps
"${contents[@]}" dump "${immich_snapshot}" "${immich_photo}" \
  > "${restore_test}/${immich_photo##*/}"
"${contents[@]}" dump "${immich_snapshot}" "${immich_video}" \
  > "${restore_test}/${immich_video##*/}"
"${contents[@]}" dump "${nextcloud_snapshot}" "${nextcloud_file}" \
  > "${restore_test}/nextcloud-${nextcloud_file##*/}"
"${contents[@]}" dump "${immich_snapshot}" "${dump_dir}/immich.sql" \
  > "${restore_test}/immich.sql"
"${contents[@]}" dump "${nextcloud_snapshot}" "${dump_dir}/nextcloud.sql" \
  > "${restore_test}/nextcloud.sql"
wc -c "${restore_test}"/*
```

## Disaster recovery completo

1. Installare Debian 13, clonare la repo ed eseguire `bootstrap.sh`.
2. Ricreare `/etc/restic/password` e `backup.env`.
3. Preparare un nuovo `.env` partendo dalla versione corrente di
   `.env.example`.
4. Non avviare ancora gli stack.
5. Ripristinare in staging:

```bash
sudo install -d -m 0700 /srv/restore
sudo bash -c '
  set -a
  source /etc/raspberry-server/backup.env
  set +a
  restic restore latest --tag pi-server --target /srv/restore
'
```

Restic mantiene i percorsi assoluti sotto il target. La vecchia `.env` si trova
quindi normalmente in:

```text
/srv/restore/opt/raspberry-server/.env
```

Confrontarla con il nuovo `.env.example` e copiare domini e segreti. Non
sostituire i nuovi valori dipendenti dall'host.

## Ripristino dei servizi core

Con Docker fermo:

```bash
sudo systemctl stop docker
sudo rsync -aHAX \
  /srv/restore/srv/raspberry-server/data/vaultwarden/ \
  /srv/raspberry-server/data/vaultwarden/
sudo rsync -aHAX \
  /srv/restore/srv/raspberry-server/data/pihole/ \
  /srv/raspberry-server/data/pihole/
sudo rsync -aHAX \
  /srv/restore/srv/raspberry-server/data/caddy/ \
  /srv/raspberry-server/data/caddy/
sudo rsync -aHAX \
  /srv/restore/srv/raspberry-server/data/uptime-kuma/ \
  /srv/raspberry-server/data/uptime-kuma/
sudo systemctl start docker
sudo systemctl start core-stack.service
```

Per Vaultwarden il restore della directory completa è la via primaria. Il JSON
sul PC è una seconda via se il database non fosse recuperabile.

La configurazione del downloader può essere ripristinata, sempre con il
container fermo, tramite:

```bash
sudo rsync -aHAX \
  /srv/restore/srv/raspberry-server/data/streamingcommunity/ \
  /srv/raspberry-server/data/streamingcommunity/
```

Questo recupera utenti, sessioni, richieste, pianificazioni e API key Jellyfin;
i file scaricati sotto `/srv/media/downloads` devono invece provenire dal
backup separato del disco media.

Lo stato dello stack musicale si ripristina con i container fermi:

```bash
sudo systemctl stop media-stack.service
for service in aurral lidarr slskd navidrome; do
  sudo rsync -aHAX \
    "/srv/restore/srv/raspberry-server/data/${service}/" \
    "/srv/raspberry-server/data/${service}/"
done
```

Questo recupera utenti, configurazioni, preferiti, playlist e cronologia. La
cache Navidrome e ogni file sotto `/srv/media/music` restano esclusi e devono
provenire dall'eventuale backup separato del disco media.

Lo stack di automazione video si ripristina allo stesso modo, mantenendo ferme
le applicazioni SQLite e qBittorrent:

```bash
sudo systemctl stop media-stack.service
for service in radarr sonarr prowlarr qbittorrent; do
  sudo rsync -aHAX \
    "/srv/restore/srv/raspberry-server/data/${service}/" \
    "/srv/raspberry-server/data/${service}/"
done
sudo rsync -aHAX \
  /srv/restore/etc/raspberry-server/video-automation.env \
  /etc/raspberry-server/video-automation.env
sudo chmod 600 /etc/raspberry-server/video-automation.env
```

I file sotto `/srv/media/downloads`, inclusi transito qBittorrent e librerie
finali, non fanno parte di questo backup di configurazione.

## Ripristino PostgreSQL

Usare dump e configurazioni appartenenti allo stesso snapshot. Eseguire questi
comandi soltanto su database locali nuovi e vuoti.

I percorsi degli esempi si riferiscono al backup di stato. Per recuperare i
file di uno dei due servizi, importare invece il dump estratto insieme ai
suoi dati dal repository dei contenuti. Il percorso dentro ciascuno
snapshot è `/var/cache/raspberry-server/photos/database-dumps/immich.sql` o
`/var/cache/raspberry-server/photos/database-dumps/nextcloud.sql`.

Nextcloud:

```bash
docker compose -f compose.yaml -f compose.media.yaml \
  up -d nextcloud-postgres
docker compose -f compose.yaml -f compose.media.yaml \
  exec -T nextcloud-postgres psql -U nextcloud -d nextcloud \
  < /srv/restore/srv/raspberry-server/staging/nextcloud.sql
```

Immich:

```bash
docker compose -f compose.yaml -f compose.media.yaml \
  up -d immich-postgres
docker compose -f compose.yaml -f compose.media.yaml \
  exec -T immich-postgres psql -U immich -d immich \
  < /srv/restore/srv/raspberry-server/staging/immich.sql
```

n8n:

```bash
sudo rsync -aHAX \
  /srv/restore/srv/raspberry-server/data/n8n/n8n/ \
  /srv/raspberry-server/data/n8n/n8n/
docker compose -f compose.yaml -f compose.automation.yaml \
  up -d n8n-postgres
docker compose -f compose.yaml -f compose.automation.yaml \
  exec -T n8n-postgres psql -U n8n -d n8n \
  < /srv/restore/srv/raspberry-server/staging/n8n.sql
```

Il valore `N8N_ENCRYPTION_KEY` deve essere quello dello stesso snapshot.

## Ripristino media

Il restore delle configurazioni non ricrea i file esclusi. Prima di avviare lo
stack media:

```bash
mountpoint /srv/media
test -f /srv/media/.piserver-media
sudo bash scripts/check-media-mount.sh
```

Per popolare un disco dati nuovo, selezionare sul Raspberry gli ID come nella
[verifica a campione](#verifica-a-campione-dei-contenuti-sul-raspberry).
Usare una directory di staging su un volume con spazio sufficiente e
separato dai dati in uso.

```bash
restore_root=/percorso/volume-di-ripristino
"${contents[@]}" restore "${immich_snapshot}" --target "${restore_root}/immich"
"${contents[@]}" restore "${nextcloud_snapshot}" --target "${restore_root}/nextcloud"
```

Le directory dati ripristinate si trovano sotto `srv/media/` nei rispettivi
alberi di staging. Ripristinarle con proprietari e permessi, insieme a
configurazione, app personalizzate e temi Nextcloud. Importare per ciascun
servizio il dump estratto dallo stesso snapshot.
La configurazione Nextcloud dello snapshot può avere la manutenzione attiva.
Dopo aver ripristinato file e database, disattivarla con
`occ maintenance:mode --off` e verificare l'accesso degli utenti.

## Verifica finale

```bash
bash scripts/preflight.sh
sudo bash scripts/configure-tailscale-serve.sh
sudo systemctl restart core-stack.service
sudo systemctl restart media-stack.service
sudo systemctl restart automation-stack.service
sudo systemctl start backup.service
```

Verificare login e sincronizzazione Vaultwarden, query DNS, dashboard,
monitoraggi, file Nextcloud, una transcodifica Jellyfin, un upload Immich e un
workflow n8n. Verificare inoltre login Aurral/Navidrome, stato Soulseek e una
scansione musicale prima di cancellare `/srv/restore` o il vecchio disco.

## Configurazione Cockpit Files

Se presente, il backup di stato include `/etc/cockpit`, l'override del socket
`/etc/systemd/system/cockpit.socket.d` e la sorgente backports dedicata.
I pacchetti, le unità e la route privata sono riproducibili: dopo un restore
seguire [cockpit-files.md](cockpit-files.md).
