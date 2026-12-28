# PiServer sul Dell OptiPlex e Raspberry `rack-pi`

Configurazione riproducibile per un home server Debian 13 con Docker Compose.
La repo contiene configurazione, script di bootstrap, unità systemd, backup
Restic e procedura di disaster recovery. Password, database e dati utente non
vengono salvati in Git.

Hardware di riferimento:

- Dell OptiPlex 7050 Tiny;
- Intel i5-7500 con Intel HD 630 e `/dev/dri/renderD128`;
- 16 GB di RAM;
- SSD interno da 240 GB per sistema, configurazioni e database;
- WD Elements USB da 500 GB in ext4 sul mini PC, montato in `/srv/media`;
- Raspberry Pi 4 da 4 GB con Raspberry Pi OS Lite 64 bit e microSD da 64 GB;
- HDD USB ext4 distinto da 500 GB sul Raspberry, montato in `/mnt/rack-backup`
  per i repository Restic.

Il Raspberry è un secondo host indipendente: offre Pi-hole secondario,
Homepage e Uptime Kuma, coordina via SSH ristretto i backup del mini PC e serve
i repository Restic in modalità append-only sulla Tailnet. La configurazione è
in [`rack-pi`](rack-pi) e la procedura completa è in
[`docs/rack-pi.md`](docs/rack-pi.md). NUT protegge ora il rack; il controllo ventole sarà aggiunto
soltanto dopo la scelta dell'hardware.

## Servizi

| Servizio | Accesso | Dati |
| --- | --- | --- |
| Sito statico | pubblico, Cloudflare Tunnel | build riproducibile dalla repo del sito |
| Vaultwarden | Tailnet, porta 8469 | SSD locale + Restic |
| Pi-hole DNS | LAN e Tailnet | SSD locale + Restic |
| Homepage | Tailnet, porta 443 | configurazione in Git |
| PairDrop | HTTPS su `pairdrop.tommasofrancescon.it`, HTTP Basic e [limite per IP](docs/direct-access.md#pairdrop-su-https) | trasferimenti WebRTC, certificato Caddy su volume Docker |
| AlterSend Personal | App AlterSend e inoltro IPv4 `49737/UDP`, codice su Homepage via Tailnet | identità del relay su volume Docker e Restic |
| Uptime Kuma | Tailnet, porta 8448 | SSD locale + Restic |
| Nextcloud | Login Nextcloud su `cloud.tommasofrancescon.it` via tunnel, dopo l'attivazione; fallback Tailnet 8445 | DB/config su SSD, file su `/srv/media` |
| Stirling PDF | solo Tailnet, porta 8463, login amministratore | config su SSD + Restic, OCR italiano/inglese |
| ONLYOFFICE Docs | Tailnet 8464 + risorse browser dell'editor su `cloud…/office/` | config su SSD + Restic, connettore nel DB Nextcloud |
| Penpot | Tailnet 8470 + sottodominio via Cloudflare Tunnel, account su invito | PostgreSQL e asset su SSD + Restic |
| [Simpastil](docs/simpastil.md) | solo Tailnet 8473, console e sincronizzazione Android | PostgreSQL, chiavi e configurazione in Restic |
| Actual Budget | solo Tailnet, Conto Tommaso 8471 e Conto Chiara 8472, password separate | bilanci e database su SSD + Restic, [registro degli accessi](docs/actual-budget.md#registro-degli-accessi) per 30 giorni |
| Jellyfin | HTTPS pubblico via Caddy con [limite per IP](docs/direct-access.md#jellyfin-su-https), Tailnet `8446` per amministrazione | config su SSD, media su `/srv/media` |
| Kapowarr | solo Tailnet, porta 8466 | DB su SSD, fumetti in `/srv/media/Comics`, libreria Jellyfin **Fumetti** |
| Komga | solo Tailnet, porta 8467 | lettura pagina per pagina di `/srv/media/Comics`; account e progressi su SSD |
| Omnibus | solo Tailnet, porta 8468 | scoperta e gestione fumetti/manga nella stessa `Comics`; database e coda su SSD |
| Seerr | Tailnet `8457` e [Cloudflare Tunnel](docs/cloudflare-tunnel.md#seerr) dopo l’attivazione della route | config su SSD, discovery collegata a Jellyfin |
| Radarr | Tailnet, porta 8458 | config su SSD, film in `/srv/media/downloads/Films` |
| Sonarr | Tailnet, porta 8459 | config su SSD, serie in `/srv/media/downloads/Series` |
| Prowlarr | Tailnet, porta 8460 | config su SSD, indexer condivisi con Radarr/Sonarr |
| qBittorrent | Tailnet, porta 8461 | config su SSD, transito in `/srv/media/downloads/.arr-downloads` |
| Immich senza ML | Tailnet, porta 8447 | DB su SSD, foto/video su `/srv/media` |
| StreamingCommunity downloader | Tailnet, porta 8450 | config su SSD, download su `/srv/media` |
| Aurral | Tailnet, porta 8451 | config su SSD, musica su `/srv/media/music` |
| Navidrome | Tailnet 8452 + `/share/*` pubblico via Cloudflare Tunnel | DB su SSD, musica in sola lettura |
| Lidarr | Tailnet, porta 8453 | config su SSD, libreria su `/srv/media/music` |
| slskd | Tailnet, porta 8454 | config su SSD, transito su `/srv/media/music` |
| n8n | Tailnet, porta 8449 | SSD locale + Restic |
| Nextcloud read-only connector | solo rete Docker per n8n | nessun dato proprio |
| Area privata del sito | Tailnet, porta 8443 | build del sito |
| Controller PC gaming | Tailnet, porta 8455 | stato minimo su SSD, nessuna credenziale Windows |
| Cockpit Files | solo Tailnet, porta 8465, login Linux + privilegi amministrativi | filesystem dell'host; configurazione Cockpit + Restic |
| Controllo Pi-hole doppio | Tailnet, porta 8456 | nessuna credenziale nel browser |

Tailscale è installato sull'host, non in Docker. Cloudflare espone il sito,
Nextcloud con il suo login e le condivisioni native dopo
[l'attivazione](docs/public-sharing.md), e `/share/*` di Navidrome.
Il sottodominio Penpot usa l'autenticazione di Penpot, con inviti
e verifica email via Brevo. Editor, webhook e chat n8n restano nella Tailnet.
Il FRITZ!Box inoltra al mini PC le connessioni IPv4 su `443/TCP` per PairDrop
e Jellyfin e su `49737/UDP` per AlterSend. Caddy distingue i due servizi
HTTPS tramite il dominio e mantiene separati i contatori degli accessi falliti.

## Tre stack indipendenti

- `compose.yaml`: servizi core, sempre disponibili e senza dati utente sul NAS;
  comprende Stirling PDF e ONLYOFFICE Docs; l'editing Office dipende da Nextcloud;
- `compose.media.yaml`: Nextcloud, Jellyfin, Immich, downloader e stack
  musicale; parte solo dopo la verifica del mount `/srv/media`;
- `compose.automation.yaml`: n8n e PostgreSQL.

Le unità `core-stack.service`, `media-stack.service` e
`automation-stack.service` li avviano automaticamente e in ordine. I servizi
media usano `restart: on-failure` anziché avviarsi direttamente con Docker:
questo impedisce loro di precedere il mount di rete durante il boot.

## Installazione sintetica

La procedura completa è in [docs/first-boot.md](docs/first-boot.md).

```bash
sudo git clone https://github.com/GianniGiuffo/PiServer.git /opt/raspberry-server
sudo chown -R "$USER:$USER" /opt/raspberry-server
cd /opt/raspberry-server
sudo bash scripts/bootstrap.sh

sudo tailscale up --ssh --hostname=mini-pc
sudo tailscale set --accept-dns=false

cp .env.example .env
chmod 600 .env
nano .env
bash scripts/preflight.sh

docker compose up -d caddy pihole vaultwarden docker-socket-proxy monitoring-api homepage uptime-kuma
sudo bash scripts/configure-tailscale-serve.sh
```

Durante la migrazione non avviare ancora `cloudflared`: prima ripristinare e
verificare Vaultwarden, poi seguire il cutover in
[docs/first-boot.md](docs/first-boot.md).

Non abilitare `media-stack.service` finché il disco di rete non è montato,
contiene il marker `.piserver-media` e supera
`scripts/check-media-mount.sh`. Vedi [docs/storage.md](docs/storage.md).

## Aggiornamenti

La selezione dei servizi aggiornata il 13 ottobre 2026, i database compatibili
e i comandi mirati per mini-PC e rack-pi sono in
[docs/service-updates-2026-10.md](docs/service-updates-2026-10.md).
La pulizia e gli aggiornamenti Vaultwarden/Prowlarr/Jellyfin/Seerr sono in
[docs/media-updates-2026-10.md](docs/media-updates-2026-10.md).
Per [Seerr 3.5.2 e StreamingCommunity 2.10.1](docs/service-setup.md#aggiornamento-del-26-dicembre-2026)
sono documentati il trasferimento della watchlist, i controlli e il ripristino.
Il precedente deploy di StreamingCommunity 2.6.0 è in
[docs/streamingcommunity-update-2026-10.md](docs/streamingcommunity-update-2026-10.md).

Il sito viene controllato ogni minuto e ricostruito soltanto quando cambia il
commit remoto. Le immagini dei servizi non vengono aggiornate automaticamente.

```bash
sudo systemctl start backup.service
bash scripts/update-images.sh core
sudo systemctl restart core-stack.service
```

Ripetere con `media` o `automation` dopo avere letto le note di rilascio.
`update-images.sh` scarica esclusivamente le versioni selezionate in `.env`.

Aurral è fissato alla versione `2.10.0` e usa moduli locali montati dal
compose per il fallback musicale, la validazione delle versioni dei brani e
la gestione della coda dei download.
**Prima di cambiare `AURRAL_IMAGE`, rivedere tutte le patch e i relativi
mount**: un aggiornamento dell'immagine non aggiorna questi moduli, che
continuerebbero a sostituire il codice della nuova versione. Seguire la
[procedura di aggiornamento delle patch Aurral](patches/aurral/README.md#aggiornare-aurral).

Renovate può proporre nuove immagini del mini-PC con PR su branch separati
e notifiche attraverso StatusBot, eseguendo i controlli dal Raspberry. Merge
e deploy restano manuali, incluse le versioni fissate e Aurral con patch locali.
Installazione e limiti in [docs/renovate.md](docs/renovate.md).

## Backup

Il Raspberry avvia il backup Restic ogni giorno tra le **04:15 e le 05:15**,
ora locale. Il mini PC salva configurazioni e database nel repository di stato
e aggiunge due snapshot nel repository dei contenuti sul disco dedicato.

| Tag | Contenuto |
| --- | --- |
| `nextcloud` | Tutti i file di tutti gli utenti, dump PostgreSQL, configurazione, app personalizzate e temi presenti |
| `photos` | Directory dati completa di Immich, con foto e video di tutti gli utenti e dump PostgreSQL |

Il job dei contenuti di Nextcloud e Immich esclude le directory di Jellyfin,
musica e download. Gli snapshot Nextcloud restano conservati senza una
scadenza automatica. Consultare la [configurazione di rack-pi](docs/rack-pi.md#7-backup-dei-dati-di-immich-e-nextcloud)
e la [guida al backup e ripristino](docs/backup-and-restore.md).

## Documentazione

- [Prima installazione](docs/first-boot.md)
- [Storage di rete e struttura delle directory](docs/storage.md)
- [Condividere film e serie con un amico via NFSv4 e Tailscale](docs/media-nfs-tailscale.md)
- [Migrazione dal Raspberry Pi](docs/minipc-migration.md)
- [Backup e ripristino](docs/backup-and-restore.md)
- [Raspberry rack-pi, DNS secondario e backup remoto](docs/rack-pi.md)
- [Renovate, PR degli aggiornamenti e notifiche Telegram](docs/renovate.md)
- [Penpot sul mini PC, collaborazione esterna e ripristino](docs/penpot.md)
- [Simpastil, primo accesso e ripristino](docs/simpastil.md)
- [Actual Budget sul mini PC](docs/actual-budget.md)
- [Accesso remoto e sicurezza](docs/security.md)
- [PairDrop, Jellyfin e AlterSend sul mini PC](docs/direct-access.md)
- [Configurazione iniziale dei servizi](docs/service-setup.md)
- [Cockpit Files e gestione amministrativa del mini PC](docs/cockpit-files.md)
- [PDF, OCR e ONLYOFFICE integrato in Nextcloud](docs/documents.md)
- [Stack musicale](docs/music-stack.md)
- [Kapowarr e libreria Fumetti](docs/comics.md)
- [Komga e lettura su Android](docs/komga.md)
- [Omnibus: scoperta, richieste e gestione della raccolta](docs/omnibus.md)
- [Cloudflare Tunnel](docs/cloudflare-tunnel.md) — configurazione dei siti pubblici
- [Nextcloud pubblico e condivisioni Navidrome](docs/public-sharing.md)
- [Connettore AI: Nextcloud in sola lettura](docs/ai-connectors.md)
- [Connettori AI: GitHub in sola lettura e DeepL](docs/n8n-github-deepl.md)
- [Cloud gaming privato con Switch, Sunshine e Tailscale](docs/cloud-gaming.md)
