# Raspberry Pi `rack-pi`

Questa procedura aggiunge un Raspberry Pi 4 da 4 GB con Raspberry Pi OS Lite
64 bit. Il Raspberry offre il DNS secondario e la diagnostica del rack e
coordina i backup del mini PC. Network UPS Tools (NUT) controlla l'UPS Eaton e
arresta ordinatamente i sistemi durante un blackout. Sensori e ventole non
fanno parte di questa fase: non vengono installati servizi placeholder né
accessi GPIO non verificati.

## Ruoli e confini

Sul Raspberry, Tailscale, Restic e i timer systemd girano sull'host. Docker
esegue Pi-hole, Homepage, Uptime Kuma, Nebula Sync e Rest Server. Rest Server
ascolta soltanto sull'IPv4 Tailscale configurato e accetta dal mini PC snapshot
append-only: il client remoto non può cancellare o sovrascrivere i pack già
presenti.

I repository sul disco USB sono separati:

```text
/mnt/rack-backup/repositories
├── minipc
│   ├── state       repository storico migrato
│   └── photos      contenuti Immich (tag photos) e Nextcloud (tag nextcloud)
└── rack-pi
    └── state       configurazione e stato locale del Raspberry
```

Il mini PC conserva le chiavi Restic dei propri repository `state` e
`photos`. La chiave di `rack-pi/state` resta sul Raspberry. L'account SSH `pibackup` ha
una sola chiave forzata, valida esclusivamente dall'IP Tailscale di `rack-pi`, e
può eseguire soltanto `scripts/remote-backup.sh` tramite una regola sudo esatta.

## 1. Installazione pulita

Installare Raspberry Pi OS Lite 64 bit sulla SanDisk da 64 GB, impostare
hostname `rack-pi`, abilitare SSH con chiave e collegare Ethernet. La vecchia
installazione viene deliberatamente sostituita senza immagine di rollback.
Prima di formattare, verificare comunque che Vaultwarden e Pi-hole siano già
attivi sul mini PC e che password e repository Restic siano apribili.

Nel FRITZ!Box 7530 AX creare prenotazioni DHCP stabili per `mini-pc` e
`rack-pi`. Poi sul Raspberry:

```bash
sudo git clone https://github.com/GianniGiuffo/PiServer.git /opt/raspberry-server
sudo chown -R "$USER:$USER" /opt/raspberry-server
cd /opt/raspberry-server
sudo bash rack-pi/scripts/bootstrap.sh

sudo tailscale up --ssh --hostname=rack-pi
sudo tailscale set --accept-dns=false
tailscale ip -4
tailscale status --json | jq -r '.Self.DNSName'
```

La vecchia macchina Tailscale `piserver` va eliminata dalla console soltanto
dopo avere verificato `rack-pi`; la nuova installazione riceve una nuova
identità e non riusa lo stato Tailscale della microSD formattata.

## 2. Configurazione del core

```bash
cd /opt/raspberry-server/rack-pi
cp .env.example .env
chmod 600 .env
nano .env
```

Inserire IP/FQDN Tailscale reali. `RACK_PI_TAILSCALE_IP` deve coincidere con
`tailscale ip -4`: Rest Server viene pubblicato esclusivamente su quell'IP.
Usare password Pi-hole lunghe e alfanumeriche per non rendere ambiguo il
formato `URL|password` di Nebula Sync.

Avviare prima Pi-hole senza Nebula Sync, generare nelle API Pi-hole v6 una
password applicazione su entrambi i Pi-hole e inserirle rispettivamente in
`MINIPC_PIHOLE_SYNC_PASSWORD` e `RACK_PI_PIHOLE_SYNC_PASSWORD`. Il replica ha
`webserver.api.app_sudo=true`, necessario per importare le configurazioni con
una password applicazione.

```bash
bash scripts/preflight.sh
docker compose up -d pihole docker-socket-proxy monitoring-api homepage uptime-kuma
sudo bash scripts/configure-tailscale-serve.sh
docker compose up -d nebula-sync
docker compose logs --tail=100 nebula-sync
sudo systemctl enable --now rack-core-stack.service
```

Nebula Sync opera ogni 15 minuti in modalità selettiva. Replica gruppi, adlist,
domain list, client e record/configurazioni DNS, ma non DHCP, upstream o
listening mode. Il mini PC resta la sorgente di verità per Pi-hole.
Sul Raspberry lo storico query Pi-hole è limitato a 30 giorni, i log Docker
ruotano e journald è limitato a 200 MB per contenere le scritture sulla microSD.

### llama.cpp

Sul Raspberry installare il servizio e selezionare un modello Q4_K_M.

```bash
sudo bash /opt/raspberry-server/rack-pi/scripts/install-llama-cpp.sh granite-350m
```

Questo comando attiva `granite-4.0-350m-Q4_K_M` per i test rapidi. Per tornare
a `LFM2.5-2.6B-Q4_K_M`, eseguire lo stesso comando con `lfm-2.6b`. I file GGUF
restano sul Pi e il cambio di modello riavvia il servizio. Entrambi i modelli
usano 4096 token di contesto e uno slot di generazione.

Da un dispositivo della tailnet, aprire la scheda **llama.cpp**
in Homepage o `https://RACK_PI_FQDN:8458/`. L’API compatibile OpenAI è su
`https://RACK_PI_FQDN:8458/v1`.

### Protezione UPS Eaton

Collegare il cavo USB dati dell'UPS Eaton al Raspberry. Il driver NUT
`usbhid-ups` supporta i modelli Eaton USB recenti e la configurazione limita la
ricerca al vendor USB Eaton `0463`. Verificare prima che il dispositivo sia
visibile:

```bash
lsusb | grep -i '0463\|eaton\|mge'
```

Il mini PC usa una chiave e un account distinti dai backup. Copiare in modo
controllato `/etc/rack-pi/ssh/minipc-power.pub` dal Raspberry al mini PC, poi
eseguire sul mini PC dalla repository. Se l'installazione è precedente a questa
funzione, installare prima `ethtool` con `sudo apt install ethtool`:

```bash
sudo bash scripts/install-ups-power-client.sh \
  /percorso/minipc-power.pub IP_TAILSCALE_RACK_PI INTERFACCIA_LAN
```

L'installer apre OpenSSH sulla sola porta `2223` per l'utente `pipower`, limita
la chiave all'IP Tailscale del Raspberry e al solo comando di spegnimento, e
mantiene Wake-on-LAN attivo sulla scheda indicata. Verificare nel BIOS anche il
Wake-on-LAN da S5. Annotare MAC Ethernet e broadcast LAN con `ip link` e
`ip -4 route`; non usare il MAC Tailscale.

Sul mini PC leggere la fingerprint Ed25519 già usata per il backup. Sul
Raspberry fissarla in un file `known_hosts` separato per la porta di controllo:

```bash
sudo bash rack-pi/scripts/pin-minipc-host-key.sh \
  IP_TAILSCALE_MINIPC SHA256:FINGERPRINT_VERIFICATA 2223 \
  /etc/rack-pi/ssh/known_hosts-power
sudo nano /etc/rack-pi/ups.env
sudo bash rack-pi/scripts/setup-ups.sh
```

In `/etc/rack-pi/ups.env` inserire l'IP Tailscale del mini PC, il suo MAC
Ethernet e il broadcast LAN. Le soglie predefinite sono:

- a batteria, al `40%`, richiesta di arresto ordinato del mini PC;
- al ritorno della rete prima del 15%, Wake-on-LAN del mini PC, perché le prese
  UPS non hanno subito un ciclo e l'opzione BIOS per il ritorno AC non basta;
- al `15%`, nuova richiesta prudenziale al mini PC, attesa di 90 secondi,
  arresto del Raspberry e comando NUT di spegnimento alle prese;
- al ritorno della rete dopo lo spegnimento totale, l'UPS rialimenta le prese e
  i due computer ripartono grazie alle rispettive impostazioni di accensione.

Il driver usa `ignorelb`: gli eventuali segnali hardware `LB` prematuri non
avviano lo spegnimento. La condizione critica deriva esclusivamente dalla
percentuale configurata e deve restare valida per 30 secondi consecutivi.
L'autonomia stimata non può dichiarare la batteria critica, perché a carichi
molto bassi può essere imprecisa. Ogni cambio `OL`, `OB` o `LB` e ogni variazione
di carica durante un blackout viene salvata nel journal persistente.

Controllare il servizio e i dati esposti a Homepage:

```bash
systemctl status nut-server nut-monitor rack-ups-orchestrator
upsc eaton@localhost
curl -fsS http://127.0.0.1:8082/ups | jq
journalctl -u rack-ups-orchestrator -n 100 --no-pager
```

Prima di affidarsi all'automazione, salvare il lavoro e collaudare una volta il
ciclo reale sotto supervisione. Prima verificare senza togliere alimentazione
con `sudo upsdrvctl -t shutdown`; infine usare `sudo upsmon -c fsd`, sapendo che
quest'ultimo comando spegne davvero entrambi i computer e cicla le prese UPS.

## 3. DNS con FRITZ!Box 7530 AX

FRITZ!OS 8.25 offre un solo campo **Server DNS locale** nel DHCP. Per usare
realmente entrambi i Pi-hole senza trasferire il DHCP al mini PC, lasciare che i
client usino il FRITZ!Box come resolver e configurare:

1. **Internet > Dati di accesso > Server DNS**;
2. DNSv4 preferito: IP LAN del Pi-hole sul mini PC;
3. DNSv4 alternativo: IP LAN del Pi-hole su `rack-pi`;
4. disabilitare il fallback automatico a DNS pubblici, altrimenti il filtro può
   essere aggirato quando i Pi-hole non rispondono;
5. non configurare mai il FRITZ!Box come upstream dei Pi-hole: entrambi usano
   direttamente Quad9 e così non si crea un loop.

Applicare lo stesso principio a IPv6: configurare come DNSv6 preferito e
alternativo gli indirizzi ULA stabili dei due Pi-hole, se disponibili. Dopo il
rinnovo del lease, controllare da almeno un client sia `resolvectl status`
(Linux) sia `ipconfig /all` (Windows): non deve comparire un resolver IPv6
pubblico capace di aggirare il FRITZ!Box/Pi-hole. Se gli ULA non sono ancora
stabili, non dichiarare conclusa la migrazione DNS finché questo percorso non è
stato corretto e verificato.

Questa modalità privilegia la continuità DNS ma Pi-hole vede il FRITZ!Box come
client aggregato. Se in futuro serviranno statistiche per singolo dispositivo,
si potrà trasferire DHCP a Pi-hole e distribuire entrambi gli IP con DHCP option
6; non è incluso in questa fase.

Nella console Tailscale aggiungere entrambi gli IPv4 Tailscale come global
nameserver e mantenere MagicDNS. I due server DNS mantengono
`accept-dns=false` per non interrogare sé stessi.

## 4. Preparare il disco USB da 500 GB

Il disco deve essere dedicato, sano ed ext4. Identificarlo tramite modello,
seriale e `/dev/disk/by-id`; non usare alla cieca `/dev/sda`:

```bash
lsblk -e7 -o NAME,PATH,SIZE,MODEL,SERIAL,TRAN,FSTYPE,MOUNTPOINTS
ls -l /dev/disk/by-id/ | grep usb
```

La formattazione distrugge il contenuto. Solo dopo avere controllato il percorso
esatto, creare GPT, una partizione ext4 e l'etichetta `rack-backup`. Montarla in
`/mnt/rack-backup` tramite UUID con:

```fstab
UUID=UUID_REALE /mnt/rack-backup ext4 defaults,noatime,nofail,x-systemd.device-timeout=30s 0 2
```

Il disco di backup è dedicato e sempre collegato: viene quindi montato
normalmente durante il boot. `nofail` permette comunque al Raspberry di
avviarsi se il disco è assente, mentre evita un livello `autofs` sovrapposto al
filesystem ext4.

```bash
sudo systemctl daemon-reload
sudo mount /mnt/rack-backup
findmnt -T /mnt/rack-backup
```

Non creare manualmente il marker: `setup-repositories.sh` lo fa solo dopo avere
verificato un mount ext4 reale.

### Disconnessioni e alimentazione USB

L'UUID di `/etc/fstab` identifica il filesystem anche quando il kernel rinomina
il disco da `/dev/sda` a `/dev/sdb`. Il percorso resta `/mnt/rack-backup`;
`check-backup-disk.sh` rifiuta UUID diversi e filesystem read-only o shutdown.

Un container già avviato può conservare il vecchio bind mount dopo una
disconnessione. `rack-rest-server.service` è legato al mount systemd e ricrea
il solo container Rest Server a ogni avvio. Il timer
`rack-rest-server-recovery.timer` verifica ogni minuto che host e container
vedano lo stesso filesystem e riescano a leggere le configurazioni Restic.
Quando il disco ritorna recupera il servizio, senza riattivare un Rest Server
disabilitato intenzionalmente e senza interferire con backup o manutenzione.
Lo stesso controllo viene eseguito prima di invocare il backup del mini PC.

I servizi del mini PC vengono fermati soltanto dopo una lettura autenticata
del repository, con timeout breve. Durante il trasferimento verso Rest Server
un controllo ogni 15 secondi rileva la perdita del repository e interrompe
Restic, consentendo il riavvio ordinato delle applicazioni. Non si deve
attendere la sequenza completa di retry HTTP 500.

Queste protezioni software non risolvono una sottotensione fisica. In presenza
di avvisi `Undervoltage detected` o ripetute disconnessioni USB, verificare
alimentatore e cavi; se necessario alimentare separatamente l'hard disk.
Non scollegare il disco durante le scritture e non aumentare artificialmente
i limiti di corrente USB.

## 5. Migrare senza perdere lo storico

Sul mini PC fermare la vecchia pianificazione, eseguire l'ultimo snapshot locale
e annotare repository e password:

```bash
sudo systemctl stop backup.timer backup-recovery.timer
sudo systemctl start backup.service
sudo journalctl -u backup.service -n 100 --no-pager
sudo cat /etc/raspberry-server/backup.env
```

Spostare fisicamente la vecchia chiavetta sul Raspberry e montarla in sola
lettura in un percorso distinto. Copiare il **contenuto del repository**, non la
directory mount generica, conservando metadati e senza cancellare la sorgente:

```bash
sudo install -d -m 0700 /mnt/old-restic
sudo mount -o ro /dev/disk/by-id/PARTIZIONE_STORICA /mnt/old-restic
sudo install -d -m 0700 /mnt/rack-backup/repositories/minipc/state
sudo rsync -aHAX --numeric-ids --info=progress2 \
  /mnt/old-restic/PERCORSO_REPOSITORY/ \
  /mnt/rack-backup/repositories/minipc/state/
```

Copiare inoltre l'esatta `/etc/restic/password` del mini PC in
`/etc/rack-pi/restic-minipc-password` sul Raspberry, mode `0600`. Non generare
una nuova password per lo storico.

```bash
sudo bash /opt/raspberry-server/rack-pi/scripts/setup-repositories.sh
sudo systemctl enable --now rack-rest-server.service
```

Lo script verifica lo storico, crea i repository foto/rack-pi, genera password
distinte e crea l'utente HTTP `minipc`. Conservare fuori dai server tutte le
password in `/etc/rack-pi/restic-*password`.

## 6. Client ristretto sul mini PC

Sul Raspberry copiare la sola chiave pubblica in staging sul mini PC. Sul mini
PC installare l'account, indicando l'IP Tailscale reale di `rack-pi`:

```bash
cd /opt/raspberry-server
sudo bash scripts/install-remote-backup-client.sh \
  /percorso/minipc-backup.pub IP_TAILSCALE_RACK_PI
```

L'installer aggiunge a OpenSSH la porta dedicata `2222`, accessibile soltanto
all'utente `pibackup` con chiave. È necessaria perché Tailscale SSH intercetta
la porta Tailnet `22`; l'accesso interattivo Tailscale SSH esistente resta
invariato. La chiave forzata accetta inoltre come sorgente soltanto l'IP
Tailscale di `rack-pi`.

Sul mini PC installare `config/backup/remote-state-backup.env.example` come
`/etc/raspberry-server/backup.env`. Usare:

- la password HTTP contenuta sul Raspberry in
  `/etc/rack-pi/rest-server-minipc-password` dentro la URL;
- la vecchia `/etc/restic/password` per cifrare/aprire lo storico;
- `RESTIC_SKIP_RETENTION=true`, perché il client è append-only.
- `BACKUP_TIMER_MANAGED_EXTERNALLY=true`, affinché reinstallazioni future delle
  unità mantengano disabilitati i timer locali gestiti ora da `rack-pi`.

Installare `config/backup/photos-backup.env.example` come
`/etc/raspberry-server/photos-backup.env` con permessi `0600`. Durante
l'installazione lasciare `PHOTO_BACKUP_ENABLED=false` e
`NEXTCLOUD_BACKUP_ENABLED=false` fino alla verifica di `/srv/media` e del
repository di destinazione. La URL usa le credenziali HTTP di Rest Server del
backup di stato e il percorso `/minipc/photos`. Il file
`RESTIC_PASSWORD_FILE` sul mini PC deve contenere la chiave di cifratura di
`PHOTOS_PASSWORD_FILE` sul Raspberry. Trasferire la chiave su un canale
cifrato e conservarla in un file di root con permessi `0600`, ad esempio
`/etc/restic/piserver-user-data-password`.

Sul mini PC leggere la fingerprint host Ed25519 reale:

```bash
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
```

Poi sul Raspberry fissarla, senza accettazione TOFU automatica:

```bash
sudo bash rack-pi/scripts/pin-minipc-host-key.sh \
  IP_TAILSCALE_MINIPC SHA256:FINGERPRINT_VERIFICATA 2222
sudo nano /etc/rack-pi/orchestrator.env
sudo systemctl start rack-backup.service
sudo journalctl -u rack-backup.service -n 200 --no-pager
```

## 7. Backup dei dati di Immich e Nextcloud

Sul mini PC impostare `PHOTO_SOURCE` e `NEXTCLOUD_SOURCE` in
`/etc/raspberry-server/photos-backup.env`. I percorsi di esempio sono
`/srv/media/immich` e `/srv/media/nextcloud`. Abilitare
`PHOTO_BACKUP_ENABLED=true` e `NEXTCLOUD_BACKUP_ENABLED=true` sul mini PC.
In `/etc/rack-pi/backup.env` impostare `PHOTOS_ENABLED=true` e
`NEXTCLOUD_ENABLED=true`. Il job:

- richiede che `/srv/media` sia un mount reale con `.piserver-media`;
- rifiuta sorgenti che risolvono fuori dal mount;
- esegue nell'ordine il backup di stato del mini PC, Nextcloud, Immich e
  infine lo stato del Raspberry;
- salva i file di tutti gli utenti Nextcloud, inclusa l'intera directory dati,
  con il dump PostgreSQL, la configurazione, le app personalizzate e i temi
  presenti. La copia usa il tag `nextcloud`, con Nextcloud in manutenzione e
  il cron sospeso;
- acquisisce un dump PostgreSQL di Immich prima di copiare foto e video di
  tutti gli utenti insieme al resto della directory dati nello snapshot con
  tag `photos`. Immich resta disponibile durante questa copia.

Per Immich, un upload iniziato durante la scansione può risultare abbinato al
database nella copia successiva. Entrambi i backup partono ogni giorno, tra le
04:15 e le 05:15. Il recupero automatico può accodare un nuovo tentativo quando
uno snapshot abilitato manca o ha più di 26 ore.

Il repository `photos` contiene gli snapshot di entrambi i servizi. Film,
serie, musica e download restano in directory esterne ai due alberi salvati.
Una prima copia può durare ore. Per confermare l'esito, verificare gli
snapshot di entrambi i tag e provare a leggere i file dal repository.
La prova di ripristino è separata dall'avvio automatico del backup.
[Verifica a campione](backup-and-restore.md#verifica-a-campione-dei-contenuti-sul-raspberry)

## 8. Timer, retention e controlli

Dopo un backup manuale riuscito, sul mini PC rendere persistente il passaggio
della pianificazione al Raspberry:

```bash
sudo systemctl disable --now backup.timer backup-recovery.timer
systemctl is-enabled backup.timer backup-recovery.timer
```

Entrambi devono risultare `disabled`. Non mascherarli: le unità restano
disponibili per un eventuale ritorno controllato alla modalità standalone, ma
non partono al boot. `scripts/install-systemd.sh` rispetta
`BACKUP_TIMER_MANAGED_EXTERNALLY=true` e non riabilita il recovery locale.

Sul Raspberry abilitare sia i servizi di boot sia tutti i timer:

```bash
sudo systemctl enable --now \
  docker.service tailscaled.service \
  rack-core-stack.service rack-rest-server.service \
  rack-backup-status.timer rack-storage-status.timer \
  rack-backup.timer rack-backup-recovery.timer \
  rack-retention.timer rack-integrity.timer rack-restore-test.timer
systemctl list-timers 'rack-*'
```

Verificare la persistenza prima del reboot:

```bash
systemctl is-enabled \
  docker.service tailscaled.service \
  rack-core-stack.service rack-rest-server.service \
  rack-backup-status.timer rack-storage-status.timer \
  rack-backup.timer rack-backup-recovery.timer \
  rack-retention.timer rack-integrity.timer rack-restore-test.timer
```

Ogni riga deve essere `enabled`.

- backup giornaliero tra le 04:15 e le 05:15, ora locale del Raspberry;
- controllo orario e nuovo tentativo se manca uno snapshot abilitato o
  l'ultimo risale a oltre 26 ore fa;
- stato e disco aggiornati ogni 5 minuti per Homepage;
- retention/check strutturale settimanale;
- lettura del 10% di ogni repository ogni mese;
- prova trimestrale di ripristino non distruttiva per lo stato e, se
  Immich è attivo, per il marker nel repository dei contenuti.

Sul Raspberry la retention usa finestre temporali. Per lo stato del mini PC
e del Raspberry conserva gli snapshot degli ultimi 14 giorni, più uno alla
settimana entro 2 mesi e uno al mese entro un anno. Per il tag `photos` le
finestre sono 7 giorni, 1 mese settimanale e 6 mesi mensili. Il tag
`nextcloud` resta conservato senza scadenza automatica. Anche i tag storici
`pi-server` e `raspberry-server` restano conservati.

## 9. Homepage e Uptime Kuma

Aprire `https://RACK_PI_FQDN/` e configurare Uptime Kuma su `:8448`. La riga
superiore di Homepage replica il layout del mini PC: cinque card orizzontali
**Server**, **NAS**, **Rete**, **Backup** e **UPS Eaton**, con le etichette sopra
ai valori. La card UPS mostra batteria, alimentazione, autonomia e carico.

La card **Backup** di `rack-pi` mostra l'esito complessivo del job, inclusi
Immich e Nextcloud quando abilitati. Nella Homepage del mini PC la card
**Raspberry** mostra l'età dell'ultimo backup se il job è riuscito, oppure
lo stato dell'ultimo tentativo, per esempio **Fallito**. Se il mini PC non
raggiunge l'API di `rack-pi`, indica **Non disponibile**.

In Uptime Kuma riutilizzare il token e il chat ID del bot Telegram `StatusBot`.
Salvare la notifica con nome `StatusBot · rack-pi`, abilitare il template
Telegram in formato **Plain Text** e usare:

```jinja
Origine: rack-pi
{% if monitorJSON %}Monitor: {{ monitorJSON['name'] }}{% endif %}
{{ msg }}
```

Il prefisso resta presente anche nel messaggio di prova, mentre il nome del
monitor identifica il servizio controllato. Non copiare token o chat ID nei
file Git: rimangono nel database locale di Uptime Kuma, protetto dai permessi
del relativo volume.

Nel Kuma del mini PC modificare allo stesso modo la notifica Telegram già
esistente, sostituendo soltanto la prima riga con `Origine: mini-pc`. In questo
modo ogni messaggio del bot dichiara esplicitamente quale delle due istanze lo
ha generato.

Aggiungere almeno:

- ping mini PC LAN e Tailscale;
- Homepage, Pi-hole, Immich, Vaultwarden e Uptime Kuma del mini PC;
- Penpot del mini PC con monitor HTTP(s) su `https://MINIPC_TAILSCALE_FQDN:8470/readyz`;
- Push monitor **Backup rack**;
- Push monitor **Manutenzione Restic**.

Per evitare falsi `Down`, impostare nei due monitor Push un **Heartbeat
Interval** coerente con i timer: `108000` secondi (30 ore) per **Backup rack** e
`691200` secondi (8 giorni) per **Manutenzione Restic**. Il secondo riceve
comunque almeno il segnale della retention settimanale; integrity e restore
test usano lo stesso monitor e inviano immediatamente un eventuale errore.

Inserire in `/etc/rack-pi/orchestrator.env` le URL base locali dei due Push
monitor, fermandosi prima del primo `?`. Per esempio:

```dotenv
UPTIME_KUMA_BACKUP_PUSH_URL=http://127.0.0.1:3001/api/push/TOKEN_BACKUP
UPTIME_KUMA_MAINTENANCE_PUSH_URL=http://127.0.0.1:3001/api/push/TOKEN_MAINTENANCE
```

Gli script aggiungono autonomamente `status`, `msg` e `ping`; non copiare quindi
la query string mostrata da Kuma. Sul mini PC aggiungere monitor inversi per
`rack-pi`, Pi-hole secondario e Homepage. Poiché il mini PC mantiene
`accept-dns=false`, impostare nel suo `/opt/raspberry-server/.env` anche:

```dotenv
RACK_PI_TAILSCALE_FQDN=rack-pi.example-tailnet.ts.net
RACK_PI_TAILSCALE_IP=100.64.0.4
```

Usare i valori restituiti sul Raspberry da `tailscale status --json | jq -r
'.Self.DNSName'` (rimuovendo il punto finale) e `tailscale ip -4`. Il Compose
del mini PC inserisce questa corrispondenza nel container Uptime Kuma, così i
monitor HTTPS raggiungono Tailscale Serve mantenendo il nome valido del
certificato. Dopo la modifica ricreare soltanto il servizio con `docker compose
up -d --force-recreate uptime-kuma`. Mantenere retention Uptime Kuma contenuta
per limitare le scritture sulla microSD.

## 10. Proposte di aggiornamento del mini-PC

Renovate gira separatamente sul Raspberry e propone aggiornamenti delle
immagini del mini-PC su branch `renovate/*`, con notifiche dello stesso
StatusBot. Non esegue merge, approvazioni o deploy. Le versioni fissate
continuano a ricevere proposte, con avvisi per Aurral e i componenti Immich.
La funzione è opzionale e il suo installer lascia il timer disabilitato
fino alla prima verifica. Seguire [la procedura Renovate](renovate.md).

## Riferimenti dei componenti

- [FRITZ!: configurazione di DNS preferito/alternativo e DNS locale](https://fritz.com/en/apps/knowledge-base/FRITZ-Box-7530/165_configuring-different-dns-servers-in-the-fritz-box)
- [Pi-hole: configurazione con FRITZ!Box](https://docs.pi-hole.net/routers/fritzbox/)
- [Rest Server: append-only, autenticazione e private repositories](https://github.com/restic/rest-server)
- [Restic: sicurezza della retention con repository append-only](https://github.com/restic/restic/blob/master/doc/060_forget.rst#security-considerations-in-append-only-mode)
- [Nebula Sync: replica selettiva per Pi-hole v6](https://github.com/lovelaze/nebula-sync)
- [NUT: driver USB HID per gli UPS Eaton](https://networkupstools.org/docs/man/usbhid-ups.html)
- [NUT: sequenza di spegnimento e ritorno alimentazione](https://networkupstools.org/docs/user-manual.chunked/ar01s06.html)
