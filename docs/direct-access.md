# PairDrop, Jellyfin e AlterSend sul mini PC

## Configurazione in uso

Sul FRITZ!Box 7530 AX, il mini PC `debianServer` ha una prenotazione DHCP
per `192.168.178.79` sulla scheda `enp0s31f6`. Aruba ha attivato l'IPv4
pubblico dinamico. Il confronto tra l'indirizzo WAN del router e l'IPv4
osservato da Internet ha dato lo stesso risultato prima della pubblicazione.

| Servizio | Accesso | Destinazione |
| --- | --- | --- |
| PairDrop | [pairdrop.tommasofrancescon.it](https://pairdrop.tommasofrancescon.it/), HTTPS con credenziali | FRITZ!Box `443/TCP` → `192.168.178.79:443` → Caddy → PairDrop |
| Jellyfin | [jellyfin.tommasofrancescon.it](https://jellyfin.tommasofrancescon.it/), HTTPS con login Jellyfin | Stessa `443/TCP` → Caddy → Jellyfin sulla rete Docker `piserver-jellyfin-ingress` |
| Relay AlterSend Personal | App AlterSend e codice con l'IPv4 pubblico numerico | FRITZ!Box `49737/UDP` → `192.168.178.79:49737` → relay |
| Homepage e codice AlterSend | Tailnet HTTPS `443`, sezione **File e documenti** | Tailscale Serve → Homepage su `127.0.0.1:3000` e pagina `/altersend-code` su `127.0.0.1:18087` |
| PairDrop di prova | HTTPS locale con CA di prova | `127.0.0.1:18443/TCP` sul mini PC |

I due inoltri del FRITZ!Box sono IPv4. Il `443/TCP` pubblico arriva
all'indirizzo LAN di Caddy. Tailscale Serve usa la stessa porta
sull'indirizzo Tailscale del mini PC.

I servizi preesistenti seguono i percorsi descritti nella
[matrice di esposizione](security.md#matrice-di-esposizione). Per Nextcloud e
ONLYOFFICE vale la
[procedura del tunnel](public-sharing.md).

## FRITZ!Box e verifica WAN

1. In **Rete domestica → Rete**, aprire la scheda del mini PC e verificare
   **Assegnare sempre a questo dispositivo di rete lo stesso indirizzo IPv4**
   con `192.168.178.79`.
2. In **Internet → Monitor online**, confrontare l'IPv4 WAN con il valore
   restituito sul mini PC da `curl -4fsS https://api.ipify.org`.
3. In **Internet → Abilitazioni → Abilitazioni porte**, selezionare
   `debianServer` e aggiungere i due inoltri IPv4 della tabella, con la
   stessa porta per il dispositivo e per l'esterno. Attivare ogni regola
   dopo aver verificato il relativo servizio in LAN.

[Guida agli inoltri FRITZ!Box](https://fritz.com/it-it/apps/knowledge-base/fritz-box-7530-ax/893_Configurare-le-abilitazioni-porte-statiche-nel-FRITZ-Box)

## DNS e DDNS Cloudflare

Il progetto `config/direct-access/ddns/` usa Favonia per aggiornare i record
`A` di PairDrop e Jellyfin ogni cinque minuti. Entrambi sono **DNS only**
(nuvola grigia) con TTL di 300 secondi e usano solo IPv4. Il record di prova per
AlterSend è stato rimosso dalla zona Cloudflare e dalla configurazione DDNS.
Il relay usa l'IPv4 pubblicato nel suo codice di abbinamento.

Per ricreare la configurazione, assegnare al token Cloudflare i permessi
**Zone → DNS → Edit** e **Zone → Zone → Read** per la sola zona
`tommasofrancescon.it`. Il token è condiviso con Caddy per i rinnovi DNS-01.
Salvare il valore nel file `ddns/secrets/cloudflare-api-token` con permessi
`0600`, da una sessione SSH privata. In **DNS → Records**, verificare che
il nome PairDrop abbia un unico record `A` coerente con l'IPv4 WAN e
risolvere eventuali record `AAAA` o `CNAME` in conflitto con l'accesso IPv4.

[Token API Cloudflare](https://developers.cloudflare.com/fundamentals/api/get-started/create-token/),
[DNS only](https://developers.cloudflare.com/dns/proxy-status/),
[Configurazione Favonia](https://github.com/favonia/cloudflare-ddns)

```bash
cd /opt/raspberry-server/config/direct-access/ddns
install -d -m 700 secrets
(
  umask 077
  read -rsp 'Token API Cloudflare: ' ddns_token
  printf '\n'
  test -n "$ddns_token" && printf '%s\n' "$ddns_token" > secrets/cloudflare-api-token
)
docker compose run --rm -e UPDATE_CRON=@once cloudflare-ddns && docker compose up -d
docker compose logs --tail=30 cloudflare-ddns
nslookup -type=A pairdrop.tommasofrancescon.it 1.1.1.1
nslookup -type=A jellyfin.tommasofrancescon.it 1.1.1.1
```

Confrontare il risultato DNS con l'indirizzo WAN. All'arresto del DDNS,
`DELETE_ON_STOP=false` conserva i record esistenti.

## PairDrop su HTTPS

L'immagine ufficiale PairDrop `v1.11.3` è fissata per digest. Il servizio
ascolta sulla rete Docker del progetto, su `pairdrop:3000`. Il listener di
produzione è il servizio Compose `caddy-lan`, con gli overlay LAN, ACME e
pubblico. Caddy `2.11.9` usa il modulo Cloudflare `v0.2.4` e Let's Encrypt
con challenge DNS-01. Lo stato ACME e i certificati persistono nel volume
`piserver-direct-access_caddy-lan-data`. La validazione è stata eseguita
prima di aprire il FRITZ!Box.

L'overlay pubblico usa il file `config/direct-access/secrets/pairdrop-public-users`
nel formato `utente hash_bcrypt`. Il prompt HTTP Basic si chiama **PairDrop**.
Caddy rimuove l'intestazione di autenticazione dalla richiesta verso PairDrop.
I log di accesso omettono URI, intestazioni e nome utente e possono indicare
se era presente l'intestazione di autenticazione. La rotazione delle credenziali
è stata collaudata anche dal percorso attraverso l'IPv4 pubblico.

Il dominio PairDrop invia HSTS per un anno (`max-age=31536000`), senza
estenderlo ai sottodomini. Conservare un certificato attendibile anche se
si riporta il servizio in LAN. L'overlay pubblico seleziona il modulo locale
`pairdrop_limit` compilato nell'immagine Caddy tramite xcaddy. Prima di
attivarlo, ricostruire l'immagine come indicato sotto.

Cinque autenticazioni fallite in una finestra mobile di 60 secondi bloccano
per 60 secondi ulteriori autenticazioni dallo stesso IP, anche con la password
corretta. HTTP `429` e `Retry-After` indicano quanto attendere. Le richieste
senza credenziali ricevono `401` e non consumano tentativi. I successi non
consumano tentativi e non azzerano gli errori recenti. Il controllo si applica
anche al WebSocket di PairDrop. Jellyfin è indipendente.

Il contatore usa l'IP della connessione TCP diretta, ignora le intestazioni
inoltrate e si azzera al riavvio di Caddy. I dispositivi dietro lo stesso NAT
possono condividere il blocco. Se si introduce un altro proxy davanti a Caddy,
rivedere questo criterio prima della pubblicazione.

Prima di un ripristino, procurarsi il file delle utenze e il token Cloudflare
da una copia protetta. Sul mini PC, avviare lo stack di produzione conservando
i volumi esistenti. Lo stack media crea la rete di Jellyfin. Lo stack core
crea la rete Docker di Homepage usata dalla sonda.

```bash
cd /opt/raspberry-server/config/direct-access
direct_compose=(docker compose -f compose.yaml -f compose.lan.yaml -f compose.acme.yaml -f compose.public.yaml -f compose.jellyfin.yaml)
"${direct_compose[@]}" config --quiet
"${direct_compose[@]}" build caddy-lan
# Test isolato su loopback con credenziali temporanee e attesa dello sblocco.
python3 test-pairdrop-limit.py
# La validazione usa un overlay senza l'IP statico del Caddy di produzione.
docker compose -f compose.yaml -f compose.lan.yaml -f compose.acme.yaml -f compose.public.yaml run --rm --no-deps \
  -v "$PWD/caddy/jellyfin.caddy:/etc/caddy/extra/jellyfin.caddy:ro" caddy-lan \
  caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
"${direct_compose[@]}" up -d pairdrop caddy-lan
"${direct_compose[@]}" -f compose.monitoring.yaml up -d --no-deps transfer-health
```

Da un client LAN, usare il nome pubblico con `--resolve` per raggiungere
direttamente il mini PC e verificare TLS con le CA di sistema.

```bash
curl -sS -o /dev/null -w 'HTTP %{http_code}\n' \
  --resolve pairdrop.tommasofrancescon.it:443:192.168.178.79 \
  https://pairdrop.tommasofrancescon.it/
```

Una richiesta anonima restituisce `401`. Ripetendo la prova con
`--user NOME_UTENTE`, curl chiede la password e con credenziali valide
restituisce `200`. Il WebSocket autenticato di segnalazione è stato
verificato con risposta `101`. Se il browser continua a chiedere le
credenziali, provare in una scheda privata con quelle correnti e controllare
gli ultimi eventi di `caddy-lan`.

Il login da rete mobile è stato confermato. Per collaudare un trasferimento
tra due reti, spegnere Wi-Fi e Tailscale sul telefono, aprire PairDrop,
abbinare un secondo browser e inviare un piccolo file. I file viaggiano
via WebRTC. `WS_FALLBACK` è disattivato per i dati dei file e Coturn resta
fuori dallo stack attuale. Se la connessione WebRTC diretta fallisce, il
login e la segnalazione possono funzionare anche con il trasferimento
bloccato.

[Documentazione PairDrop](https://github.com/schlagmichdoch/PairDrop/blob/v1.11.3/docs/host-your-own.md),
[Caddy DNS-01](https://caddyserver.com/docs/automatic-https#dns-challenge),
[Modulo Cloudflare](https://github.com/caddy-dns/cloudflare)

## Jellyfin su HTTPS

L'app Jellyfin usa `https://jellyfin.tommasofrancescon.it` con le normali
credenziali Jellyfin. Il backend resta su `127.0.0.1:8096` per Tailscale
Serve. L'overlay `compose.jellyfin.yaml` dà a Caddy l'IP `10.203.253.26`
sulla rete Docker dedicata; l'upstream è `jellyfin:8096`.

In **Dashboard → Rete**, configurare `10.203.253.26` in **Proxy noti**.
Le reti locali in uso sono `127.0.0.0/8`, `192.168.178.0/24` e la rete Docker
`raspberry-server_web` (`172.18.0.0/16` sul mini PC). Verificare la subnet Docker
dopo un ripristino. L'accesso remoto è abilitato per due utenti senza
privilegi amministrativi. L'amministratore usa Tailscale Serve su `8446`.
Il bridge Seerr usa la rete Docker. I log di Caddy omettono URL e intestazioni
di richiesta.

Il modulo locale `jellyfin_login_limit` di Caddy protegge i POST di login per
nome, ID e Quick Connect. Cinque risposte di errore (`400`, `401`, `403` o
`404`) in 60 secondi bloccano i nuovi login dallo stesso IP per 60 secondi
dal quinto errore. La risposta `429` include `Retry-After` in secondi. Il
blocco non si prolunga con i tentativi respinti. Gli accessi riusciti non
azzerano gli errori recenti. Le sessioni aperte e lo streaming restano attivi.

Il contatore usa l'IP della connessione diretta a Caddy ed è separato
da quello di PairDrop. Più dispositivi dietro lo stesso NAT possono condividere
il blocco. I contatori si azzerano al riavvio del proxy. La regola riguarda
il dominio servito da Caddy, inclusi i client LAN che lo usano. Il percorso
Tailscale e il blocco nativo per account di Jellyfin sono indipendenti.

Dopo aver ricostruito `caddy-lan`, eseguire `python3 test-jellyfin-limit.py`
da `config/direct-access` sul mini PC. Il test richiede l'immagine locale
di Jellyfin e `python:3.13.13-alpine3.22`. Avvia un server temporaneo su
loopback senza rete esterna né volumi di produzione. Verifica accesso valido,
errori simultanei, sessione aperta, secondo IP e sblocco dopo un minuto.

`JELLYFIN_PUBLIC` in `config/direct-access/.env` controlla l'accesso da fuori
LAN. Con il valore predefinito `false`, collaudare il certificato e il backend
dal mini PC senza creare il record `A`:

```bash
curl --fail --resolve jellyfin.tommasofrancescon.it:443:192.168.178.79 \
  https://jellyfin.tommasofrancescon.it/health
```

Per pubblicare impostare `JELLYFIN_PUBLIC=true`, ricreare solo `caddy-lan`
con `direct_compose` e avviare il DDNS con entrambi i nomi. Per ritirare
Jellyfin impostare `JELLYFIN_PUBLIC=false` e ricreare `caddy-lan`. Togliere
poi il nome Jellyfin da `IP4_DOMAINS`, riavviare il DDNS ed eliminare il solo
record `A` di Jellyfin nella zona Cloudflare. La regola `443/TCP` serve anche
PairDrop.

[Guida Jellyfin al reverse proxy](https://jellyfin.org/docs/general/post-install/networking/reverse-proxy/)

## AlterSend Personal

Il progetto `config/direct-access/altersend/` usa l'immagine ufficiale
`ghcr.io/altersend/relay` fissata per digest. Il relay ascolta su
`49737/UDP` in modalità rete host. Il file locale `.env` contiene
`RELAY_HOST` con l'IPv4 pubblico numerico e `RELAY_IFACE=enp0s31f6` per
le statistiche di rete. L'identità risiede in `seed.hex` nel volume
`piserver-altersend_relay-data`, montato in `/etc/altersend-relay`.

### Inserire il codice nell'app

1. Con Tailscale attivo, aprire **Homepage → File e documenti → AlterSend**.
2. Premere **Copia codice**.
3. Nell'app aprire **Impostazioni → Connessione → Relay self-hosted** e
   incollare il codice intero, da `relay:` fino all'IPv4 dopo `@`.

Il link porta alla pagina privata [Codice relay AlterSend](https://mini-pc.taila86e78.ts.net/altersend-code).
In alternativa leggere il codice in una sessione SSH privata.

```powershell
ssh tommaso@mini-pc 'cat /opt/raspberry-server/config/direct-access/altersend/.runtime/code/relay-code'
```

Il servizio `relay-code` legge il codice da un file con permessi `0600`.
Docker pubblica il backend sull'host solo in loopback su `127.0.0.1:18087`
e Tailscale Serve espone `/altersend-code` all'interno del tailnet. La
configurazione di Serve in `scripts/configure-tailscale-serve.sh` ripristina
la route quando il file con il codice è presente. La pagina usa
`Cache-Control: no-store`. Trattare il codice come un invito e condividerlo
solo con i dispositivi autorizzati a usare il relay.

[Guida ufficiale AlterSend](https://altersend.com/self-host/setup)

### Aggiornamento dell'IPv4

Il cron di `tommaso` avvia `update-ip.py` ogni cinque minuti. Lo script
rileva l'IPv4 tramite ipify e, quando è diverso da quello in uso,
lo confronta con Cloudflare Trace. Se i risultati coincidono, aggiorna
`RELAY_HOST`, ricrea solo `relay` con il volume esistente e verifica il
codice atteso prima di renderlo disponibile in Homepage. Se il nuovo
avvio fallisce, tenta di ripristinare la configurazione precedente.
Con un IPv4 invariato il container resta in esecuzione.

Il piano Personal include l'IPv4 numerico nel codice. Dopo un cambio di
IP, riaprire la pagina e incollare il nuovo codice in ogni app AlterSend
che usa il relay. Il DDNS di PairDrop è indipendente.

Per reinstallare, impostare l'IPv4 WAN corrente nel file `.env` con
permessi `0600`. Se si ripristina un'installazione esistente, recuperare il
volume con il seed prima del primo avvio. Eseguire come `tommaso` sul mini PC.

```bash
cd /opt/raspberry-server/config/direct-access/altersend
docker compose config --quiet
docker compose pull relay
docker compose up -d relay
/usr/bin/python3 update-ip.py
docker compose up -d --no-deps relay-code
tailscale serve --bg --https=443 --set-path=/altersend-code http://127.0.0.1:18087
```

Aggiungere al crontab utente, conservando le altre voci.

```cron
*/5 * * * * /usr/bin/python3 /opt/raspberry-server/config/direct-access/altersend/update-ip.py
```

Usare `docker compose ps`, `ss -H -lun 'sport = :49737'`,
`crontab -l` e `journalctl -t altersend-ip` per la diagnosi. Se l'app
rifiuta il codice, ricopiarlo per intero dalla pagina. Se lo accetta ma
segnala che il relay è irraggiungibile, verificare l'IPv4 del FRITZ!Box,
la regola `49737/UDP` e la risposta della sonda AlterSend.

## Stato nella Homepage

In `config/homepage/services.yaml`, nella sezione **File e documenti**,
PairDrop apre l'URL pubblico e AlterSend apre la pagina del codice.
Entrambe le schede usano due spie come Penpot.
Una spia indica lo stato del container, l'altra indica l'esito della sonda
locale. L'overlay `compose.monitoring.yaml` collega `transfer-health`
alla rete Docker di PairDrop e a `raspberry-server_monitoring`.

| Endpoint interno su `transfer-health:8080` | Controllo |
| --- | --- |
| `/pairdrop/health` | HTTP su `http://pairdrop:3000/config` |
| `/altersend/health` | Risposta HyperDHT su `192.168.178.79:49737/UDP` |

Le sonde restituiscono `200` o `503`. Le porte pubbliche si verificano
separatamente da una rete esterna.

## Collaudi del 15 dicembre 2026

Su entrambi i domini Caddy ha restituito HSTS per un anno e ha bloccato
il sesto tentativo di autenticazione dopo cinque errori in 60 secondi.
Le prove hanno confermato `429` con `Retry-After`, l'accesso da un secondo
IP e lo sblocco automatico dopo un minuto.

- **PairDrop.** Due sessioni Chrome sullo stesso PC hanno trasferito un file
  di 64 KiB via WebRTC. Il confronto byte per byte ha confermato l'integrità.
- **Jellyfin.** La prova in produzione ha usato un nome utente inesistente.
  Su una copia isolata, una sessione già aperta è rimasta valida durante il
  blocco e un nuovo login con credenziali valide è riuscito dopo lo sblocco.

## Collaudi del 10 dicembre 2026

| Verifica | Esito |
| --- | --- |
| PairDrop | Certificato pubblico verificato in LAN. HTTP `401` da anonimo, pagina `200` e WebSocket `101` con credenziali valide. Accesso confermato da rete mobile. |
| DNS | Record PairDrop verificato contro l'IPv4 WAN. Rimozione del record AlterSend confermata dai due nameserver Cloudflare. |
| AlterSend | Due client di prova dalla LAN hanno raggiunto l'IPv4 pubblico con handshake autenticato e inoltro di 64 byte in ciascuna direzione dopo la rimozione DNS. |
| Homepage | Risposta `200` delle sonde, `503` con servizi irraggiungibili in prova isolata, pagina codice verificata attraverso Tailscale. |
| Aggiornamento IP | Esecuzione reale con IP invariato e cambio IP simulato, inclusi rilevatori discordanti e avvio non riuscito. |

Per collaudare un file grande con AlterSend, partire da un file piccolo,
usare due client su reti distinte e verificare l'integrità e la ripresa del
trasferimento. Per verificare l'inoltro, usare il relay self-hosted, disattivare
il fallback al relay gestito e controllare nell'app o nelle statistiche del
server che il trasferimento passi effettivamente dal relay. Il test di un
file da 50 GB e il collaudo file PairDrop da reti distinte restano da eseguire.

## Backup e rollback

Il backup Restic di stato include il volume AlterSend e, se presente,
il suo `.env` quando trova `seed.hex`. Per ripristinare l'identità,
recuperare quel volume a relay fermo. Il codice in `.runtime/code/` si
rigenera con `update-ip.py`, usando il seed ripristinato e l'IPv4 corrente.
Ripristinare la voce cron e la route Tailscale con la procedura sopra.
Conservare separatamente il token DNS e il file bcrypt di PairDrop.
[Backup e ripristino](backup-and-restore.md#backup-di-stato)

- **PairDrop e Jellyfin in sola LAN.** Disabilitare sul FRITZ!Box l'inoltro `443/TCP`.
  Con il file di utenze LAN `secrets/pairdrop-users` disponibile, ricreare
  solo `caddy-lan` con `compose.yaml`, `compose.lan.yaml` e
  `compose.acme.yaml`. Senza l'overlay pubblico, Caddy limita l'accesso alla
  LAN e conserva il volume del certificato pubblico.
- **Ritirare PairDrop.** Fermare anche il DDNS e rimuovere il record
  PairDrop da Cloudflare se si vuole ritirare il nome.
- **Fermare AlterSend.** Disabilitare l'inoltro `49737/UDP` e rimuovere
  dal crontab la sola riga `update-ip.py`. Rimuovere la route con
  `tailscale serve --bg --https=443 --set-path=/altersend-code off` e
  fermare `relay-code` e `relay` con `docker compose stop relay-code relay`
  nella directory AlterSend. Rimuovere il file generato
  `.runtime/code/relay-code` per mantenere la route disattivata anche quando
  si rilancia lo script Serve. Conservare il volume con il seed.
  [Riferimento Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve#disable-tailscale-serve)

## Listener di prova

Il Compose di base conserva `caddy` sul solo loopback `127.0.0.1:18443/TCP`
e salva la CA di prova nel volume `piserver-direct-access_caddy-data`.
Per verificare quel listener dal mini PC, estrarre la sola CA pubblica e
usarla nel comando di collaudo.

```bash
cd /opt/raspberry-server/config/direct-access
(
  set -e
  ca=$(mktemp)
  trap 'rm -- "$ca"' EXIT
  docker compose exec -T caddy cat /data/caddy/pki/authorities/local/root.crt > "$ca"
  curl -fsS --cacert "$ca" --resolve localhost:18443:127.0.0.1 \
    -o /dev/null -w 'PairDrop HTTP %{http_code}\n' https://localhost:18443/
)
```
