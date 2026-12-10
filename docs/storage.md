# Storage locale, USB e disco di rete

## Struttura

L'SSD interno da 240 GB contiene sistema operativo, immagini Docker,
configurazioni e database:

```text
/opt/raspberry-server
├── repository Git
└── .env

/srv/raspberry-server
├── data
│   ├── caddy
│   ├── immich/postgres
│   ├── jellyfin/config
│   ├── jellyfin/cache
│   ├── kapowarr
│   ├── komga
│   ├── omnibus/config  database SQLite, credenziali, metadati
│   ├── omnibus/redis   coda persistente dei lavori
│   ├── aurral
│   ├── lidarr
│   ├── navidrome
│   ├── navidrome-cache
│   ├── n8n
│   ├── nextcloud/html
│   ├── nextcloud/postgres
│   ├── pihole
│   ├── prowlarr
│   ├── qbittorrent
│   ├── radarr
│   ├── seerr
│   ├── sonarr
│   ├── streamingcommunity
│   ├── slskd
│   ├── uptime-kuma
│   └── vaultwarden
├── sites
└── staging
```

Il mini PC usa attualmente un WD Elements USB da 500 GB in ext4. Sia il disco
USB sia un futuro storage di rete usano la struttura sotto `/srv/media`.

```text
/srv/media
├── .piserver-media
├── Comics          libreria permanente Kapowarr, letta da Jellyfin
├── downloads
│   ├── Films       libreria film Jellyfin e root folder Radarr
│   ├── Series      libreria serie Jellyfin e root folder Sonarr
│   ├── .kapowarr-downloads  transito fumetti, escluso da Jellyfin
│   ├── .omnibus/{downloads,watched,unmatched}  transito e importazione Omnibus
│   └── .arr-downloads
│       ├── complete
│       └── incomplete
├── immich       foto e video gestiti da Immich
├── jellyfin     film, serie e musica
├── music
│   ├── library  libreria permanente Lidarr
│   ├── aurral   flow e playlist finali
│   └── .downloads/slskd/{complete,incomplete}
└── nextcloud    directory dati di Nextcloud
```

Non usare `/srv/media` per PostgreSQL, SQLite, Redis o configurazioni. I database
richiedono locking POSIX affidabile e bassa latenza; restano sull'SSD locale.
qBittorrent, Radarr e Sonarr montano tutti `downloads` come `/data`:
questa identità dei percorsi permette importazioni atomiche e hardlink senza
copie aggiuntive. I download incompleti non vengono mai indicizzati da Jellyfin.

## Disco USB temporaneo

Il filesystem ext4 preserva i permessi Linux attesi dai container. Il disco
USB del Raspberry in `/mnt/rack-backup` è fisicamente distinto e ospita i
repository Restic. Il backup dei dati di Immich e Nextcloud parte ogni notte
dal Raspberry.

Il 2 dicembre 2026 il test SMART breve del WD Elements si è concluso senza
errori. I settori pendenti, riallocati e non correggibili erano a zero. Il test
esteso è rinviato fino alla verifica della prima copia sul Raspberry.

Prima di formattare identificare il disco tramite modello, seriale e percorso
stabile `/dev/disk/by-id`. Non usare ciecamente nomi come `/dev/sda`: possono
cambiare tra un avvio e l'altro.

```bash
lsblk -e7 -o NAME,PATH,SIZE,MODEL,SERIAL,TRAN,FSTYPE,TYPE,MOUNTPOINTS
ls -l /dev/disk/by-id/ | grep usb
```

Soltanto dopo avere verificato che il disco selezionato non contiene dati da
conservare, creare una tabella GPT, una partizione ext4 e l'etichetta
`piserver-test`. Sostituire il placeholder con il percorso `by-id` esatto del
disco intero, senza suffisso `-part1`:

```bash
MEDIA_DISK=/dev/disk/by-id/CHANGE_ME
test -b "${MEDIA_DISK}"
readlink -f "${MEDIA_DISK}"
lsblk -o NAME,PATH,SIZE,MODEL,SERIAL,FSTYPE,MOUNTPOINTS "${MEDIA_DISK}"

sudo parted --script "${MEDIA_DISK}" \
  mklabel gpt \
  mkpart primary ext4 1MiB 100%
sudo partprobe "${MEDIA_DISK}"
sudo udevadm settle
sudo mkfs.ext4 -L piserver-test "${MEDIA_DISK}-part1"
```

Ricavare l'UUID:

```bash
sudo blkid "${MEDIA_DISK}-part1"
```

Aggiungere a `/etc/fstab`, sostituendo `UUID_REALE`:

```fstab
UUID=UUID_REALE /srv/media ext4 defaults,noatime,nofail,x-systemd.automount,x-systemd.device-timeout=10s 0 2
```

Applicare e verificare:

```bash
sudo systemctl daemon-reload
sudo mount /srv/media
ls /srv/media
findmnt -no SOURCE,FSTYPE,OPTIONS /srv/media
```

L'origine deve essere la partizione USB e il filesystem deve risultare `ext4`.

## Disco definitivo in LAN

Preferire NFSv4 quando il NAS/router lo supporta correttamente. Sostituire
`NAS_IP` ed `/export/piserver`:

```fstab
NAS_IP:/export/piserver /srv/media nfs4 rw,noatime,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=30s 0 0
```

Poi:

```bash
sudo systemctl daemon-reload
sudo mount /srv/media
findmnt /srv/media
```

Se il dispositivo offre soltanto SMB, creare
`/etc/raspberry-server/media.credentials`:

```ini
username=CHANGE_ME
password=CHANGE_ME
```

Impostare `chmod 600` e usare una riga simile:

```fstab
//NAS_IP/PiServer /srv/media cifs credentials=/etc/raspberry-server/media.credentials,vers=3.1.1,rw,noperm,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=30s 0 0
```

Con SMB le autorizzazioni sono controllate principalmente dal server SMB.
Limitare la share al solo mini PC e non esporla a Internet.

## Preparazione del filesystem media

Questi comandi devono essere eseguiti soltanto dopo che `findmnt` conferma il
mount USB o remoto:

```bash
mountpoint /srv/media
sudo mkdir -p /srv/media/{downloads,immich,jellyfin,nextcloud}
sudo mkdir -p \
  /srv/media/downloads/{Films,Series} \
  /srv/media/downloads/.arr-downloads/{complete,incomplete} \
  /srv/media/Comics /srv/media/downloads/.kapowarr-downloads \
  /srv/media/downloads/.omnibus/{downloads,watched,unmatched} \
  /srv/media/music/library \
  /srv/media/music/aurral \
  /srv/media/music/.downloads/slskd/{complete,incomplete}
sudo touch /srv/media/.piserver-media
```

Configurare i permessi necessari sul filesystem locale o sul NAS:

- Immich deve poter scrivere in `immich`;
- `downloads` deve essere scrivibile dal downloader e leggibile dal
  `PUID`/`PGID` usato da Jellyfin; su ext4 usare proprietario `root:PGID` e
  mode `2770`. Anche `Films`, `Series` e `.arr-downloads` devono essere
  scrivibili dal `PUID`/`PGID` condiviso da qBittorrent, Radarr e Sonarr;
- l'UID `33` di `www-data` deve poter scrivere in `nextcloud`;
- l'utente indicato da `PUID` deve almeno leggere `jellyfin`.
- `Comics` e `downloads/.kapowarr-downloads` devono appartenere a `PUID:PGID`
  con mode `2770`. Kapowarr scrive in entrambe; Jellyfin monta soltanto
  `Comics` in sola lettura come `/comics`. Anche Komga monta `Comics` in sola
  lettura: utenti, progressi e metadati sono nel suo `/config` sull'SSD.
  Omnibus monta la stessa `Comics` in scrittura come `/data/comics`; la sua
  area di transito è `downloads/.omnibus`, montata come `/data`.
- `music` e tutte le sottodirectory devono appartenere a `PUID:PGID`; Lidarr,
  Aurral e slskd scrivono in aree distinte e Navidrome le monta in sola lettura.

Verificare:

```bash
cd /opt/raspberry-server
sudo bash scripts/check-media-mount.sh
sudo systemctl enable --now media-stack.service
```

Se il mount o il marker non esistono, lo script termina prima di invocare
Docker. Non creare il marker sull'SSD locale.

## Storage media assente

I servizi core continuano a funzionare. I servizi media restano fermi oppure
falliscono senza creare directory locali sostitutive. `media-recovery.timer`
controlla ogni minuto: se `media-stack.service` è abilitato, tenta il mount,
verifica marker e struttura e riavvia lo stack quando lo storage ritorna. Non
riattiva mai uno stack disabilitato intenzionalmente.

Per non attendere il prossimo controllo, quando il NAS torna:

```bash
sudo mount /srv/media
sudo systemctl restart media-stack.service
sudo bash scripts/refresh-media-status.sh
```

Prima di scollegare il disco o spegnere il NAS:

```bash
sudo systemctl stop media-stack.service
sudo umount /srv/media
```

La stessa procedura vale prima di scollegare il disco USB.

## Sostituire il disco temporaneo

Prima di spostare o riutilizzare il disco del mini PC, verificare che entrambi
i tag `photos` e `nextcloud` abbiano uno snapshot riuscito e provare a
recuperare file dai due snapshot. Conservare il disco sorgente durante il
collaudo della migrazione.
[Verifica del backup dei contenuti](backup-and-restore.md#verifica-a-campione-dei-contenuti-sul-raspberry)

Prima di sostituire il disco:

```bash
sudo systemctl disable --now media-stack.service
sudo umount /srv/media
findmnt /srv/media
```

Copiare i dati sul disco definitivo prima di cambiare la riga in
`/etc/fstab`. I database e le configurazioni sull'SSD devono rimanere
associati alla stessa libreria.

Dopo avere montato il nuovo storage nello stesso percorso `/srv/media`,
ricreare o copiare le directory, compreso l'albero `music`, e il marker, eseguire
`check-media-mount.sh` e riabilitare `media-stack.service`.
