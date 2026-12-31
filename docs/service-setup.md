# Configurazione iniziale dei servizi

## Homepage

Homepage è già configurato dai file in `config/homepage`. Si apre su:

```text
https://TAILSCALE_FQDN/
```

Le statistiche Docker passano attraverso `docker-socket-proxy`, che consente
soltanto letture. Per aggiungere collegamenti modificare `services.yaml` e
committare la modifica: il dashboard rimane così riproducibile da Git.

La prima riga di Homepage, prima di ogni altro servizio e senza barra di
ricerca o intestazione richiudibile, contiene quattro card sempre visibili e
della stessa larghezza:

- **Server**: CPU, memoria, temperatura e uptime dell'host;
- **NAS**: stato del mount, spazio libero, capacità e percentuale usata;
- **Rete**: traffico istantaneo e controllo coordinato dei due Pi-hole;
- **Raspberry**: stato, servizi e tempo dall'ultimo backup riuscito.

Il contenitore vuoto degli information widget viene nascosto da `custom.css`.
Nelle quattro card di sistema ogni etichetta (per esempio **CPU**) è mostrata
sopra al relativo valore; il CSS è limitato agli ID `system-*` e non cambia i
widget degli altri servizi.

`monitoring-api` legge soltanto i file necessari sotto `/proc` e `/sys` e i
JSON locali con lo stato di media e backup. Non monta `/srv/media` e non riceve
socket Docker o systemd. Sul Raspberry consulta il proxy Docker di sola lettura
per aggregare lo stato dei servizi; la sua API è esposta soltanto in Tailnet.
`media-status.timer` aggiorna capacità e stato del
NAS ogni minuto; se `/srv/media` non è un mount reale, la banda NAS mostra
**Non montato**. Il NAS non è quindi una dipendenza di avvio di Homepage.
Se lo stack media è abilitato, `media-recovery.timer` ritenta ogni minuto il
mount e l'avvio dei servizi dopo un'assenza temporanea dello storage.

L'interfaccia di rete è rilevata automaticamente ignorando loopback, Docker e
Tailscale. Per fissarla esplicitamente, trovare quella della route predefinita:

```bash
ip route show default
```

e impostare, per esempio, `SERVER_NETWORK_INTERFACE=enp1s0` in `.env`. Non
eseguire `source .env`: i segreti contenuti nel file possono includere caratteri
interpretati dalla shell.

La temperatura dipende dai sensori esposti dal kernel: se non appare,
installare/verificare `lm-sensors` prima di cambiare Homepage:

```bash
sudo apt install lm-sensors
sensors
```

Lo script Restic aggiorna
`/srv/raspberry-server/data/monitoring/backup.json` dopo ogni esito, riuscito o
fallito. Il file contiene soltanto stato e orari, non credenziali. Per
inizializzarlo da uno snapshot Restic già esistente e leggere il prossimo
orario calcolato da systemd:

```bash
sudo bash scripts/refresh-backup-status.sh auto
```

La banda mostra orari relativi aggiornati da Homepage. `backup-status.timer`
ricalcola ogni cinque minuti il prossimo avvio effettivo; il backup resta
programmato alle 04:15 con un ritardo casuale massimo di un'ora. Quando è
attivo `rack-pi`, il prossimo avvio effettivo è gestito dal timer sul Raspberry;
il mini PC conserva questo orario soltanto come fallback visuale.

Homepage mostra due controlli distinti per i servizi configurati:

- il controllo Docker indica se il processo è avviato e, quando presente, usa
  anche l'`healthcheck` definito nel Compose;
- `siteMonitor` esegue una richiesta HTTP interna e verifica che
  l'applicazione risponda davvero.

I link delle card servizio usano `target: _blank` e si aprono in una nuova
scheda. Il controllo Pi-hole usa un backend loopback pubblicato da Tailscale
Serve: verifica l'identità Tailnet, non invia password al browser e ripristina
il primo nodo se l'aggiornamento del secondo fallisce.

Per questo Aurral può risultare `running` ma `unhealthy`: il processo Node è
ancora vivo, mentre `/api/health/live` non risponde. L'healthcheck di Aurral
parte dopo 30 secondi, viene eseguito ogni 30 secondi e richiede tre errori
consecutivi prima di dichiarare il container non sano. Lidarr controlla
`/ping`; slskd include già nell'immagine upstream un controllo su `/health`,
ma il Compose riduce a 45 secondi il periodo iniziale upstream di un'ora.

Un container `unhealthy` non viene riavviato automaticamente dalle policy
`restart`: queste reagiscono all'uscita del processo, non allo stato di salute.
Questa scelta evita cicli di riavvio e conserva i log per la diagnosi. Uptime
Kuma resta responsabile di storico e notifiche.

Verificare gli stati con:

```bash
docker compose -f compose.yaml -f compose.media.yaml ps
docker inspect --format '{{json .State.Health}}' \
  raspberry-server-aurral-1 | jq
```

## Uptime Kuma

Aprire `https://TAILSCALE_FQDN:8448/` e creare il primo amministratore. Aggiungere
almeno questi monitor HTTP:

| Nome | URL visto dal container |
| --- | --- |
| Sito | `https://tommasofrancescon.it/` |
| Vaultwarden | `http://vaultwarden/` |
| Pi-hole | `http://pihole/admin/` |
| Nextcloud | `http://nextcloud/status.php` |
| Jellyfin | `http://jellyfin:8096/health` |
| Seerr | `http://seerr:5055/api/v1/settings/public` |
| Immich | `http://immich-server:2283/api/server/ping` |
| StreamingCommunity | `http://streamingcommunity:8000/login` |
| Aurral | `http://aurral:3001/api/health/live` |
| Navidrome | `http://navidrome:4533/` |
| Lidarr | `http://lidarr:8686/ping` |
| slskd | `http://slskd:5030/health` |
| n8n | `http://n8n:5678/` |

Sul Raspberry usare `https://MINIPC_TAILSCALE_FQDN:8469/alive` per monitorare
Vaultwarden attraverso Tailscale Serve. Il monitor sul mini PC verifica
direttamente il container.

Configurare una notifica esterna, ad esempio email o Telegram, altrimenti un
monitor sullo stesso server non può avvisare quando l'intero host è spento.
Selezionare **Embedded MariaDB** alla prima configurazione. Uptime Kuma resta
sull'SSD locale perché il database non deve risiedere su NFS/SMB.
Impostare una retention moderata, per esempio 30 giorni, per evitare che la
cronologia aumenti inutilmente la dimensione del backup Restic.

## Pi-hole

Aprire `https://TAILSCALE_FQDN:8444/admin/`. Verificare:

```bash
dig @127.0.0.1 example.com
dig @TAILSCALE_IP example.com
```

Il secondo test va eseguito da un altro dispositivo Tailnet. Impostare Pi-hole
come DNS DHCP del router e come nameserver globale Tailscale soltanto dopo il
test. Il mini PC mantiene `accept-dns=false`.

Riutilizzare le due password applicazione già configurate per nebula-sync:
copiarle rispettivamente da `MINIPC_PIHOLE_SYNC_PASSWORD` e
`RACK_PI_PIHOLE_SYNC_PASSWORD` del Raspberry a
`MINIPC_PIHOLE_CONTROL_PASSWORD` e `RACK_PI_PIHOLE_CONTROL_PASSWORD` sul mini
PC. Indicare inoltre l'identità Tailnet autorizzata in
`PIHOLE_CONTROL_ALLOWED_TAILSCALE_LOGINS`. Applicare le route e avviare il
controller:

```bash
sudo bash scripts/configure-tailscale-serve.sh
sudo systemctl enable --now pihole-control.service
```

Sul Raspberry rieseguire `sudo bash scripts/configure-tailscale-serve.sh` per
pubblicare la sola API di stato sulla porta Tailnet 8456.

## Nextcloud

Aprire `https://TAILSCALE_FQDN:8445/`. L'account iniziale usa
`NEXTCLOUD_ADMIN_USER` e `NEXTCLOUD_ADMIN_PASSWORD`; creare poi un utente
quotidiano non amministratore.

In **Administration settings > Basic settings**, scegliere `Cron` come sistema
per i job in background. Il container `nextcloud-cron` esegue `/cron.sh`.

I file risiedono in `/srv/media/nextcloud`; configurazione, app e PostgreSQL
restano sull'SSD. ONLYOFFICE Docs è integrato tramite il connettore Nextcloud;
Stirling PDF richiede il login amministratore e include OCR italiano e inglese
e conversioni LibreOffice. Setup,
limiti di risorse e verifiche sono in [documents.md](documents.md).
Homepage raccoglie Nextcloud, Stirling PDF e ONLYOFFICE in **File e documenti**;
la card ONLYOFFICE apre i file Nextcloud, dove si usa l'editor.

Per usare Nextcloud senza VPN, seguire [la guida all'attivazione](public-sharing.md).
Gli account esistenti funzionano anche su `https://cloud.tommasofrancescon.it`,
dove si possono copiare i link nativi di condivisione. La Tailnet resta
disponibile per l'accesso di riserva.

## Jellyfin

Aprire `https://TAILSCALE_FQDN:8446/`, creare l'amministratore e aggiungere le
librerie sotto `/media`.

In **Dashboard > Playback > Transcoding**:

1. scegliere Intel Quick Sync, oppure VA-API se QSV non funziona;
2. usare `/dev/dri/renderD128`;
3. abilitare solo codec mostrati dal test `vainfo`;
4. non abilitare AV1 sull'Intel HD 630;
5. impostare `/cache` come percorso transcodifica.

Verificare forzando temporaneamente una qualità più bassa e controllando:

```bash
docker compose -f compose.yaml -f compose.media.yaml exec jellyfin \
  /usr/lib/jellyfin-ffmpeg/vainfo
sudo intel_gpu_top
```

La directory `/media` è montata in sola lettura: Jellyfin non può cancellare i
file originali. Aggiungere inoltre una libreria dedicata con percorso
`/app/videos`: è la directory dei file creati dal downloader, montata in sola
lettura anche dentro Jellyfin.

### Upgrade a Jellyfin 12 e Jellyfin Helper

Jellyfin 12 converte il database al primo avvio e non consente un downgrade
senza ripristino. Prima dell'upgrade verificare di essere almeno su `10.10.7`,
controllare che non esistano utenti i cui nomi differiscono soltanto per
maiuscole/minuscole e rimuovere i plugin di terze parti non compatibili.

Creare e verificare uno snapshot completo, quindi aggiornare la variabile
`JELLYFIN_IMAGE` della `.env` alla versione revisionata in `.env.example`:

```bash
sudo JELLYFIN_FULL_BACKUP=true bash scripts/backup.sh
docker compose -f compose.yaml -f compose.media.yaml pull jellyfin
docker compose -f compose.yaml -f compose.media.yaml up -d jellyfin
docker compose -f compose.yaml -f compose.media.yaml logs -f jellyfin
```

Non interrompere le migrazioni. Quando `/System/Info/Public` riporta la nuova
versione e `/health` risponde, eseguire una scansione completa di tutte le
librerie. Il primo passaggio può durare sensibilmente più del normale.

Installare poi la release verificata di Jellyfin Helper. Lo script installa
anche la versione Jellyfin 12.1 di File Transformation e la sua dipendenza
Newtonsoft.Json 13.0.1, assente dall'archivio upstream. Helper viene compilato
dal tag 3.0.0.2 con tre compatibility file revisionati in
`patches/jellyfin-helper`: alias dei generi italiani per TMDb e una scheda
**Discovery** compatibile con la navigazione React di Jellyfin 12. Lo script
controlla versione Jellyfin e SHA-256 di tutti gli artefatti, conserva eventuali
versioni precedenti e ripristina i plugin se Jellyfin non torna sano:

```bash
bash scripts/install-jellyfin-helper.sh
```

La sola attività Recommendations può essere portata su `Activate` dopo aver
revisionato i risultati: è quella che alimenta Discovery. Lasciare in `Dry Run`
le attività di pulizia o cancellazione finché i relativi log non sono stati
revisionati. Discovery è una scheda del client web, non una libreria Jellyfin;
compare nella barra superiore e nel menu laterale quando esistono suggerimenti
per l'utente corrente.

## Seerr

Aprire `https://TAILSCALE_FQDN:8457/` e completare il wizard usando Jellyfin:

1. impostare `http://jellyfin:8096` come URL interno del server;
2. autenticarsi con l'amministratore solo per il setup iniziale;
3. sincronizzare tutte le librerie Jellyfin interessate;
4. in modalità priorità lasciare vuote le liste Radarr e Sonarr di Seerr:
   il bridge usa le proprie credenziali e gestisce il fallback verso Arr;
5. copiare l'API key Seerr nelle impostazioni di Jellyfin Helper e usare
   `http://seerr:5055` come URL interno;
6. lasciare le richieste in approvazione manuale e verificare che i titoli già
   presenti in Jellyfin non vengano proposti dalla discovery.

La configurazione risiede in `/srv/raspberry-server/data/seerr` ed entra nel
backup Restic. La card corrispondente è nella sezione **Media** di
Homepage.

Per l’accesso esterno seguire la [procedura Cloudflare](cloudflare-tunnel.md#seerr).
Il login rimane quello di Seerr. Mantenere la chiave API sulle integrazioni interne.

### Aggiornamento del 26 dicembre 2026

Il mini PC eseguiva già [Seerr 3.5.2](https://github.com/seerr-team/seerr/releases/tag/v3.5.2).
Il downloader e il bridge sono passati da 2.9.1 a
[2.10.1](https://github.com/EdoardoFiore/StreamingCommunity-downloader/releases/tag/v2.10.1)
con la stessa immagine della [PR #123](https://github.com/GianniGiuffo/PiServer/pull/123).
I tag e i digest sono in `.env.example`.

A servizi fermi sono stati trasferiti da admin a Tommaso 24 film, 7 serie
e 13 richieste Seerr. Il confronto con il backup ha confermato tutti gli ID
e gli stati delle richieste. Credenziali, permessi, sessioni e autore delle
approvazioni sono rimasti invariati durante la migrazione. Le
[regole per le nuove richieste](#approvazioni-in-seerr) sono state configurate
separatamente.

I 10 test del bridge sono passati senza rete. Dopo il riavvio, i tre database
SQLite hanno superato il controllo di integrità. Il downloader conserva 79
richieste (53 completate, 19 negate e 7 fallite). Le 14 lavorazioni storiche
del bridge risultano concluse, 6 con `done` e 8 con `fallback_done`.

Le copie private si trovano sul mini PC in
`~/service-backups/seerr-sc-20261226/`. Per un ripristino fermare bridge,
downloader e Seerr, salvare lo stato corrente e verificare eventuali nuove
richieste. Usare le copie a freddo `offline/sc`, `offline/bridge` e
`offline/db` per le rispettive directory del downloader, del bridge e di
`seerr/db`, preservando proprietari e permessi. Ripristinare la sola
`STREAMINGCOMMUNITY_IMAGE` da `pre/stack.env` insieme al database precedente.
Riavviare Seerr e downloader prima del bridge e ricontrollare integrità e stati.
La directory `stage` contiene solo la prova di aggiornamento.

## Radarr, Sonarr, Prowlarr e qBittorrent

Le interfacce sono disponibili esclusivamente sulla Tailnet:

| Servizio | URL |
| --- | --- |
| Radarr | `https://TAILSCALE_FQDN:8458/` |
| Sonarr | `https://TAILSCALE_FQDN:8459/` |
| Prowlarr | `https://TAILSCALE_FQDN:8460/` |
| qBittorrent | `https://TAILSCALE_FQDN:8461/` |

Per le [richieste autorizzate](#approvazioni-in-seerr), il bridge prova prima
StreamingCommunity e usa Radarr/Sonarr per titoli assenti, episodi mancanti o
download falliti. Radarr e Sonarr sono configurati solo nel bridge.
Tutti i container che manipolano file usano lo stesso percorso interno `/data`:
Radarr importa in `/data/Films`, Sonarr in `/data/Series` e qBittorrent usa
`/data/.arr-downloads/{complete,incomplete}`. Jellyfin indicizza già le due
librerie finali.

La porta peer BitTorrent `6881` non viene pubblicata da Docker e UPnP/NAT-PMP
devono restare disabilitati. Le connessioni in uscita funzionano comunque,
anche se alcuni peer non raggiungibili in uscita potrebbero ridurre la velocità.

Configurare un profilo che preferisca release italiane, accetti l'inglese come
fallback e privilegi il 1080p. Il 2160p va lasciato come fallback di qualità,
non come scelta preferita.
Gli indexer Prowlarr sono intenzionalmente rinviati: finché non
vengono aggiunti, le richieste possono essere registrate ma non completate
automaticamente.

Le configurazioni risiedono in `/srv/raspberry-server/data/{radarr,sonarr,
prowlarr,qbittorrent}` e sono incluse nel backup Restic. I media e i
download sotto `/srv/media` restano esclusi dal backup di configurazione.

## StreamingCommunity downloader

Aprire `https://TAILSCALE_FQDN:8450/`. Il servizio è Tailnet-only e
l'autenticazione Jellyfin è obbligatoria.

Al primo accesso:

1. indicare `http://jellyfin:8096` come URL server Jellyfin;
2. accedere con un amministratore Jellyfin per inizializzare il pannello;
3. importare da **Utenti** solo gli account che devono usare il downloader;
4. concedere i permessi minimi necessari;
5. nelle impostazioni usare `/app/videos` come percorso libreria;
6. impostare manualmente il dominio sorgente corrente richiesto
   dall'applicazione;
7. limitare download paralleli e transcodifiche per non saturare CPU e RAM.

Configurazione, utenti, sessioni, richieste e API key Jellyfin risiedono in
`/srv/raspberry-server/data/streamingcommunity` e sono inclusi nel backup
Restic. I video e i segmenti temporanei risiedono in `/srv/media/downloads` e
sono esclusi dal backup di configurazione.

Usare il pannello esclusivamente per contenuti che si è autorizzati a
scaricare. Downloader e bridge condividono `STREAMINGCOMMUNITY_IMAGE`.
Prima di aggiornarli, effettuare un backup, verificare i test del bridge
e fissare insieme il tag e il digest della nuova release.

### Approvazioni in Seerr

Usare il normale pulsante **Request**, poi aprire **Richieste**. Per un
utente standard il bridge cerca prima dell’approvazione. Sulla scheda della
richiesta mostra i titoli compatibili e l’anno quando disponibile. Premere
il titolo desiderato per confermare. Se manca un risultato adatto, scegliere
**Cerca alternativa** per autorizzare Radarr o Sonarr, **Riprova** per
aggiornare la ricerca o **Annulla richiesta** per rifiutarla. La scelta vale
anche per gli episodi futuri delle sole stagioni richieste. Se il download
è incompleto il bridge prova la sorgente alternativa per i soli mancanti.

| Richiedente | Regola sul mini PC |
| --- | --- |
| admin | Automatico dalla richiesta #4, come prima |
| Tommaso | Dalla #18 conferma personalmente il risultato o la ricerca alternativa |
| NormalUser | Escluso dal bridge anche dopo approvazione in Seerr. L’account resta attivo |
| Altri utenti Jellyfin | Dalla #18 il richiedente conferma personalmente il risultato o la ricerca alternativa, anche con una sola corrispondenza |

In Seerr 3.5.2 assegnare a Tommaso **Request** e **View Requests**
(`32 + 16384 = 16416`). Il permesso nativo **Manage Requests** include
l’approvazione automatica delle proprie richieste. Tommaso mantiene la
visibilità delle richieste altrui e le azioni amministrative del bridge.
Lasciare ai nuovi utenti il solo permesso predefinito **Request** (`32`).
Le regole riguardano le richieste di film e serie supportate, non la watchlist.
Il bridge registra chi ha confermato e usa la propria chiave lato server per
approvare la richiesta su Seerr. L’approvazione nativa di un gestore da sola
non autorizza il download di una richiesta di un altro utente.

Il bridge controlla ogni cinque minuti gli utenti Seerr abilitati alle
richieste e ripete la verifica alla presa in carico. L’estensione
`scripts/seerr_downloader.py` importa per ID Jellyfin con il solo permesso
`REQUEST` (2 nel downloader). Conserva i permessi esistenti. Solo l’account
tecnico SeerrBridge con `MANAGE_REQUESTS` e ID `SEERR_SERVICE_ACCOUNT_ID`
(2 sul mini PC) può delegare ordini. I nuovi ordini sono intestati al
richiedente. Per un ordine aperto identico il downloader aggiunge un
sottoscrittore. Un’identità assente o disabilitata richiede verifica.

Nel file `.env` del mini PC impostare una volta `SEERR_TOMMASO_USER_ID=3`
e `SEERR_BRIDGE_MIN_REQUEST_ID=18`. Su una nuova installazione usare l’ID
Seerr del profilo Jellyfin Tommaso e il prossimo ID di `media_request`
(`SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name='media_request'),0)+1`).
Non ricalcolare la soglia ai riavvii. Nel file privato del bridge
`SEERR_REQUEST_USER_ID` identifica ancora NormalUser, ora escluso.
`SEERR_ADMIN_MIN_REQUEST_ID` resta la soglia separata per admin.
Il bridge verifica le identità all’avvio. Dopo una modifica, ricrearlo con
`docker compose -f compose.yaml -f compose.media.yaml up -d --no-deps --force-recreate --wait seerr-streamingcommunity-bridge`.

### Priorità per le richieste Seerr

Lasciare vuote le liste Radarr e Sonarr in Seerr per evitare invii diretti
prima del webhook. Il bridge ricontrolla il database ogni dieci secondi,
salva lo stato su disco e usa le API degli Arr per il fallback.

Un TMDB ID uguale, oppure titolo e anno esatti e univoci, costituisce una
corrispondenza certa. I due gestori confermano personalmente le associazioni
dubbie nelle proprie schede. Tre errori consecutivi della sorgente consentono
il fallback per i lavori già autorizzati.

### Estensione della scheda Richieste

Caddy instrada le navigazioni HTML e `/seerr-bridge/*` verso `seerr-front`.
Il bridge aggiunge il riferimento a `config/seerr-front/requests.js` nella
risposta HTML. L’immagine Seerr resta originale. La scheda è associata alla
chiave React `request-list-ID` di Seerr 3.5.2. Se cambia, l’estensione non
aggiunge comandi alla scheda. Verificare anche la navigazione interna da
Discover a Requests dopo ogni aggiornamento. Il backend diagnostico su
127.0.0.1:5056 rimane privo dell’estensione.

La sessione Seerr viene verificata con `/api/v1/auth/me`. La scelta contiene
l’indice di un risultato salvato e il codice dell’offerta. Il server verifica
proprietario, titolo TMDB e stagioni prima di eseguirla. La tabella
`decisions` di `bridge.db` conserva una sola azione per richiesta. Gli utenti
vedono i propri stati, gli episodi e le percentuali disponibili. Tommaso e
admin vedono anche i dettagli tecnici e possono riprovare, chiedere una
ricerca alternativa o fermare il monitoraggio quando consentito dallo stato.
Fermare il monitoraggio lascia attivi eventuali trasferimenti già avviati.

I risultati mostrano copertina, trama, anno e dettagli quando disponibili.
Dopo la conferma la pagina passa a **Tutte le richieste**. L’etichetta
**In download** segue lo stato del trasferimento del downloader, anche se
Seerr aggiorna prima la disponibilità in libreria. L’ordine e il
trasferimento usano l’identità del richiedente nel downloader. La decisione
automatica resta registrata a nome dell’account tecnico.

Sul mini PC è attivo il bot Telegram dedicato al bridge. Per configurarlo
su un’altra installazione aggiungere nel file privato del bridge
`BRIDGE_TELEGRAM_BOT_TOKEN`, `BRIDGE_TELEGRAM_CHAT_ID` e
`BRIDGE_TELEGRAM_ENABLED=1`, poi ricreare il bridge. Gli avvisi riguardano
disponibilità, interruzione, intervento e verifica titolo. Includono solo
numero della richiesta e stato.

Se StreamingCommunity scarica il film, Radarr non riceve alcuna richiesta. Per
le serie il bridge confronta i singoli episodi richiesti con quelli completati:
Sonarr cerca solo gli episodi mancanti o falliti, mai l'intera stagione già
presa in carico da StreamingCommunity. Le richieste e gli intenti di ricerca
sono persistenti per impedire duplicati dopo i riavvii. Il bridge registra la
presa in carico nella tabella `work` di `bridge.db`. Lascia la richiesta
**Approvata** in Seerr. L’admin è l’unico account con approvazione
automatica nel bridge.

### Disponibilità, serie seguite e controllo delle 03:00

- Il bridge verifica circa ogni cinque minuti il catalogo Jellyfin e, dopo
  il passaggio a Radarr o Sonarr, i file e le code di importazione.
  Una risposta positiva del downloader o l’invio di una ricerca agli Arr
  non bastano a chiudere una richiesta. In `monitoring` il lavoro resta
  persistente senza scadenza, anche dopo un riavvio.
- Seerr aggiorna la disponibilità con le proprie scansioni. Il bridge
  confronta gli identificativi del film oppure stagione e numero di ogni
  episodio in Jellyfin, escludendo gli episodi virtuali. Verifica solo le
  stagioni richieste. Una serie parzialmente disponibile può quindi avere
  una richiesta completata. Per correggere stati rimasti indietro verifica
  anche la disponibilità in Seerr prima di aggiornare `season_request` o
  `media_request`. Queste correzioni SQLite non generano notifiche native.
- Alle **03:00 Europe/Rome** il primo ciclo utile ripete la ricerca su
  StreamingCommunity per i contenuti ancora mancanti. Il campo `slot` nel
  contesto salva il giorno di elaborazione. Dopo un fermo si recupera
  l’ultima scansione dovuta. Il controllo esclude episodi già presenti,
  in coda, non ancora trasmessi o privi di data. Non rilancia ogni notte
  i comandi di ricerca degli Arr. Se le code non sono verificabili evita
  nuovi invii al downloader.
- Per una serie in produzione il bridge mantiene in `follow_seasons` le
  sole stagioni selezionate. Aggiorna i metadati ogni quattro ore anche
  dopo il completamento. Una nuova stagione richiede una nuova richiesta.
  Il comando nativo **Segui** del downloader si estende a tutta la serie.
  Evitare di attivarlo per queste richieste. Sul mini PC le iscrizioni
  tecniche 4 e 5 sono state sostituite dal monitoraggio delle richieste
  #12 (stagione 1) e #10 (stagioni 1 e 2).
- La rimozione o il rifiuto su Seerr interrompe i nuovi invii del bridge.
  Le iscrizioni manuali del downloader hanno un ciclo di vita indipendente.

Prima di aggiornare Seerr o il downloader verificare gli schemi, il modulo
ASGI del downloader e i test con `python -m unittest discover -s tests -p 'test_seerr*.py'`.
Verificare le configurazioni Caddy pubblica e privata. Salvare copie coerenti
di panel.db, bridge.db e db.sqlite3 e controllare che non ci siano download
attivi prima di ricreare streamingcommunity, seerr-streamingcommunity-bridge
e seerr-front. Ricaricare anche Caddy pubblico. Per il ripristino fermare il
bridge, ripristinare insieme configurazione e script precedenti e controllare
gli ordini creati nel frattempo prima di ripristinare eventuali database.

Se una serie non ha TVDB ID su TMDB, l'unico percorso di ricerca usato dalla
finestra Seerr è inoltrato da `seerr-front` al bridge. Il bridge interroga Sonarr
per titolo e restituisce i suoi TVDB ID reali. Il fallback diretto può anche
risolvere un titolo/anno univoco senza TVDB ID; risultati ambigui richiedono
una decisione manuale. Le altre API native restano inoltrate direttamente a Seerr.

Per attivare questa modalità su un'installazione esistente: eseguire prima il
backup Restic, aggiornare i file del repository sul mini PC, poi eseguire come
root `python3 scripts/activate-seerr-priority.py prepare`. Solo dopo aver
verificato configurazione e servizi, fermare Seerr e il vecchio bridge, quindi
eseguire `python3 scripts/activate-seerr-priority.py activate` e avviare
Seerr, bridge e `seerr-front`. Lo script conserva una copia privata delle
impostazioni Seerr precedenti. Non riconfigurare manualmente Radarr o Sonarr
nell'interfaccia Seerr: riattiverebbe l'invio immediato dell'admin.

Per inizializzare una nuova installazione, dopo aver creato `NormalUser` in
Seerr con il solo permesso **Request (32)** ed aver configurato il pannello
StreamingCommunity, eseguire come root
`python3 scripts/provision-seerr-streamingcommunity-bridge.py`. Lo script crea
un account tecnico Jellyfin `SeerrBridge`, gli assegna nel pannello i soli
permessi **Request** e **Manage Requests** e salva le credenziali in
`/etc/raspberry-server/seerr-streamingcommunity-bridge.env`. La password
iniziale è conservata nello stesso percorso come
`seerr-bridge-jellyfin-password`, con accesso limitato a root. Lo stato del
bridge è in `/srv/raspberry-server/data/seerr-streamingcommunity-bridge` ed è
incluso nel backup Restic.

Per aggiornare una configurazione già attiva, eseguire come root
`python3 scripts/configure-seerr-bridge-webhook.py`, poi ricreare il container
del bridge. Il listener è raggiungibile solo sulla rete Docker: non pubblica
alcuna porta sull'host.

## Aurral, Lidarr, slskd e Navidrome

La procedura completa, inclusi percorsi, onboarding, test e backup,
è in [music-stack.md](music-stack.md). Tutti e quattro i pannelli sono
raggiungibili direttamente dalla Tailnet; i container restano comunque legati
al loopback.

## Immich senza machine learning

Aprire `https://TAILSCALE_FQDN:8447/` e creare il primo amministratore.
Il Compose non contiene `immich-machine-learning`.

In **Administration > Settings**:

1. disabilitare interamente Machine Learning, compresi smart search,
   riconoscimento facciale, OCR e duplicate detection ML;
2. impostare concorrenza 1 per conversione video e generazione thumbnail;
3. in Video transcoding scegliere Quick Sync;
4. limitare i thread a 1 o 2;
5. impostare il dominio esterno al relativo URL Tailscale.

La prima importazione resta il momento più pesante. Non eseguirla mentre una
transcodifica Jellyfin sta saturando il mini PC.

Foto e video sono in `/srv/media/immich`; PostgreSQL è in
`/srv/raspberry-server/data/immich/postgres`. Non modificare manualmente la
struttura interna della libreria Immich.

## Vaultwarden

Con Tailscale connesso, aprire `https://TAILSCALE_FQDN:8469/` e impostare lo
stesso URL come server self-hosted nei client Bitwarden.

Dopo il restore:

1. verificare più elementi contro il JSON conservato sul PC;
2. verificare allegati, organizzazioni e passkey se usati;
3. sincronizzare telefono e browser;
4. creare e cancellare un elemento di prova;
5. controllare 2FA e recovery code;
6. lasciare `VAULTWARDEN_SIGNUPS_ALLOWED=false`.

Non importare il JSON se il restore completo funziona: Bitwarden non deduplica
gli elementi importati.

## n8n

Aprire `https://TAILSCALE_FQDN:8449/`. Ollama e i modelli AI locali non fanno
parte dello stack.

Il proxy WebDAV Nextcloud non pubblica porte. n8n lo raggiunge su
`http://nextcloud-readonly:8080`; la configurazione dei relativi strumenti AI
è descritta in [ai-connectors.md](ai-connectors.md).

GitHub e DeepL non richiedono container aggiuntivi: si configurano come nodi
nativi collegati al connettore **Tool** dell'AI Agent, usando credenziali create
nell'interfaccia n8n. La procedura, i permessi GitHub di sola lettura e le
cautele privacy per DeepL sono in
[n8n-github-deepl.md](n8n-github-deepl.md).

## Cockpit Files sul mini PC

Installazione separata sull'host Debian, login Linux con elevazione root,
Homepage e accesso esclusivo via Tailscale Serve: [procedura completa](cockpit-files.md).
