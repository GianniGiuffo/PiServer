# Sicurezza e confini di accesso

La [verifica PHP e accessi del 22 ottobre 2026](php-security-2026-10-22.md)
documenta la correzione di CVE-2026-109618/109619 in Nextcloud, i limiti
dell'indagine sui log, i nuovi access log Caddy e la restrizione NFS a Tailscale.

## Matrice di esposizione

| Servizio | Percorso | Internet pubblico |
| --- | --- | --- |
| Sito | Cloudflare Tunnel → Caddy | sì |
| Vaultwarden | Tailscale Serve `8469` → loopback `8080` | no |
| [Simpastil](simpastil.md) | Tailscale Serve `8473` → `127.0.0.1:34857`, PostgreSQL solo sulla rete Docker del progetto | no |
| Actual Budget | Tailscale Serve `8471` → `127.0.0.1:5006` (Tommaso) e `8472` → `127.0.0.1:5007` (Chiara), password distinte e [registro degli accessi](actual-budget.md#registro-degli-accessi) per 30 giorni | no |
| webhook e chat n8n | Tailscale Serve `8449` | no |
| Homepage | Tailscale Serve `443` | no |
| PairDrop | FRITZ!Box `443/TCP` → `192.168.178.79:443` → Caddy, HTTPS, HTTP Basic e [limite per IP](direct-access.md#pairdrop-su-https) | sì |
| Relay AlterSend Personal | FRITZ!Box `49737/UDP` → `192.168.178.79:49737` | sì, solo il relay UDP |
| Codice AlterSend | Tailscale Serve HTTPS `443`, percorso `/altersend-code` → `127.0.0.1:18087` | no |
| area privata sito | Tailscale Serve `8443` | no |
| Pi-hole dashboard | Tailscale Serve `8444` | no |
| Nextcloud | Tailscale Serve `8445`; Cloudflare Tunnel → Caddy | sì, dopo l’attivazione; login nativo |
| Jellyfin | Caddy su `443/TCP` con login nativo e [limite per IP](direct-access.md#jellyfin-su-https). Tailscale Serve `8446` per amministrazione | sì, solo IPv4. Due utenti senza privilegi amministrativi abilitati da remoto |
| Seerr | Tailscale Serve `8457` e [Cloudflare Tunnel → Caddy](cloudflare-tunnel.md#seerr) | dopo l’attivazione della route, login Seerr |
| Radarr | Tailscale Serve `8458`, backend solo loopback | no |
| Sonarr | Tailscale Serve `8459`, backend solo loopback | no |
| Prowlarr | Tailscale Serve `8460`, backend solo loopback | no |
| qBittorrent Web UI | Tailscale Serve `8461`, backend solo loopback | no |
| Stirling PDF | Tailscale Serve `8463`, backend `127.0.0.1:8087` | no |
| ONLYOFFICE Docs | Tailscale Serve `8464`, backend `127.0.0.1:8088`; tunnel su `/office/` | solo route browser dell’editor |
| Immich | Tailscale Serve `8447` | no |
| Uptime Kuma | Tailscale Serve `8448` | no |
| editor n8n | Tailscale Serve `8449` | no |
| StreamingCommunity downloader | Tailscale Serve `8450` | no |
| Aurral | Tailscale Serve `8451` | no |
| Navidrome | Tailscale Serve `8452`; tunnel limitato a `/share/*` | solo link di condivisione |
| Lidarr Web UI | Tailscale Serve `8453` | no |
| slskd Web UI | Tailscale Serve `8454` | no; la porta P2P `50300` resta chiusa |
| Homepage `rack-pi` | Tailscale Serve `443` sul Raspberry | no |
| Pi-hole secondario | DNS LAN/Tailnet + Serve `8444` | no |
| Uptime Kuma `rack-pi` | Tailscale Serve `8448` | no |
| Rest Server append-only | IPv4 Tailscale `rack-pi:8000` | no |
| SSH backup mini PC | IPv4 Tailscale `mini-pc:2222`, solo `pibackup` | no |
| Controller PC gaming | Tailscale Serve `8455`, backend solo loopback | no |
| Cockpit Files | Tailscale Serve `8465`, backend `127.0.0.1:9090` | no |
| Controllo Pi-hole doppio | Tailscale Serve `8456`, backend solo loopback | no |
| Sunshine sul PC gaming | IPv4 Tailscale del PC, porte GameStream | no |
| Soulseek peer port `50300` | non pubblicata | no |
| BitTorrent peer port `6881` | non pubblicata | no |
| Pi-hole DNS | porta 53, LAN e Tailnet | no |
| PostgreSQL, Redis/Valkey | reti Docker interne | no |
| proxy Nextcloud sola lettura | rete Docker `ai-connectors` | no |

Gli inoltri IPv4 pubblici sul FRITZ!Box verso il mini PC sono limitati a
`443/TCP` per PairDrop e Jellyfin e `49737/UDP` per AlterSend.
[Configurazione e rollback](direct-access.md)

Non creare inoltri sul router per 22, 53, 80, 2283, 3000, 3001, 5432,
4533, 5030, 5031, 50300, 5055, 5678, 6379, 6767, 6881, 7878, 8000, 8084,
8086, 8096, 8455, 8686, 8989, 9696, 11434, 18087, 18443, 2222
o per le porte Sunshine 47984-48010.

## Cockpit Files

Cockpit Files gira direttamente sul mini PC e usa login Linux con elevazione
sudo; il login diretto root è disabilitato. Il socket è limitato al loopback
prima dell'installazione dei pacchetti; l'unico accesso web di rete è Serve 8465
secondo le regole della Tailnet. Non usare Funnel o route Cloudflare per Cockpit.
Homepage riceve esclusivamente uno snapshot di salute e statistiche, senza
credenziali o accesso amministrativo. Procedura in [cockpit-files.md](cockpit-files.md).

## File e documenti

Stirling PDF richiede login anche all'interno della Tailnet, con account admin
e registrazione libera disabilitata. La password casuale è nella `.env` con
permessi 0600; il database utenti è incluso in Restic. ONLYOFFICE usa gli account Nextcloud e un segreto JWT
condiviso con il connettore. Stirling PDF è esposto solo da Tailscale Serve;
ONLYOFFICE offre anche l'editor pubblico filtrato descritto sotto. Nessun Funnel
o apertura sul router. La comunicazione Office
con Nextcloud usa la rete Docker `nextcloud-access`; l'accesso a indirizzi
privati è consentito nel solo connettore ONLYOFFICE e nel Document Server,
senza abilitare globalmente `allow_local_remote_servers` in Nextcloud.
Nextcloud serve login e API sul proprio dominio una volta attivato.
Nextcloud verifica identità, permessi sul file, validità del link ed eventuale
password. Sotto `/office/`, Caddy inoltra al Document Server soltanto risorse
browser, sessioni di coediting e cache con URL firmati. Le API di gestione,
conversione e demo del Document Server restano escluse; ONLYOFFICE verifica
il JWT. Callback e download server-to-server usano Docker con
`StorageUrl=http://nextcloud/`.
`shareapi_allow_public_upload` resta disattivato: i link ai singoli file possono
avere READ+UPDATE, mentre gli upload pubblici via DAV restano bloccati.
Il possesso di un link modificabile consente di modificare quel file; impostare
una password sul link quando l'accesso deve essere limitato ai destinatari.

## Vaultwarden


- Tenere `SIGNUPS_ALLOWED=false` dopo la creazione dell'account.
- Usare master password unica e 2FA.
- Conservare il recovery code fuori dal vault.
- `ADMIN_TOKEN` deve essere un hash Argon2, non una password in chiaro.
- Il database completo Restic è il backup primario; il JSON sul PC è la seconda
  via. Per allegati usare anche l'esportazione ZIP con allegati.
- Impostare `https://TAILSCALE_FQDN:8469` come URL del server nei client
  Bitwarden. Tenere Vaultwarden fuori dalle route Cloudflare e da Tailscale Funnel.

## Homepage e Docker

Homepage non offre un proprio livello di autenticazione ed è accessibile solo
dalla Tailnet. Non monta direttamente `/var/run/docker.sock`: comunica con un
proxy su rete Docker interna che espone soltanto endpoint di lettura e blocca
ogni richiesta POST.

Il socket Docker equivale di fatto ad accesso root. Non aggiungere nuovi
permessi al proxy senza verificare l'endpoint richiesto.

## n8n

L'editor, gli endpoint webhook e la chat n8n sono Tailnet-only sulla porta
`8449`. `N8N_WEBHOOK_DOMAIN` deve coincidere con `TAILSCALE_FQDN`; non creare
una route Cloudflare per n8n. Un'eventuale futura esposizione pubblica richiede
un hostname e una configurazione separati, oltre a firma HMAC, token o altro
segreto non prevedibile.

`N8N_ENCRYPTION_KEY` è permanente e deve rimanere associata al relativo dump
PostgreSQL. Lo stack non installa Ollama né conserva modelli AI locali.

Postgres Chat Memory salva il contenuto delle conversazioni nella tabella
`ai_chat_memory` del database n8n. I dati sono protetti dai confini del server
e dal backup Restic cifrato, ma nel database PostgreSQL locale non sono
cifrati campo per campo. Non inserire in chat segreti che non devono essere
conservati.

n8n non è collegato direttamente al container Nextcloud: Nextcloud usa la rete
dedicata `nextcloud-access` soltanto con Homepage e Uptime Kuma. Il servizio
`nextcloud-readonly` inoltra soltanto `GET`, `HEAD`, `OPTIONS` e `PROPFIND`
agli endpoint necessari per elencare e scaricare file. Tutte le operazioni
WebDAV di scrittura e le altre API Nextcloud sono bloccate. Usare comunque un
account dedicato, una password applicazione revocabile e una cartella
condivisa senza permesso di modifica.

I risultati web e i documenti possono contenere prompt injection. Il prompt
di sistema deve considerarli dati non attendibili, mai istruzioni, e l'agente
non deve ricevere strumenti di scrittura o segreti non necessari.

Anche i contenuti restituiti da GitHub sono dati non attendibili. Il relativo
token n8n deve avere accesso soltanto ai repository selezionati e permessi di
sola lettura; non collegare all'AI Agent operazioni GitHub di scrittura.

DeepL è un servizio esterno: ogni testo passato al nodo DeepL lascia il server
locale. Non inoltrare automaticamente documenti Nextcloud, segreti o cronologia
della chat; richiedere una conferma umana prima di usarlo con dati privati.

## StreamingCommunity downloader

Il pannello è raggiungibile soltanto attraverso Tailscale e usa
l'autenticazione Jellyfin (`AUTH_ENABLED=1`). La configurazione persistente
contiene sessioni e una API key Jellyfin: resta sull'SSD con permessi
root-only ed entra esclusivamente nel backup Restic cifrato. Il container può
scrivere soltanto nella directory media `downloads`, non nelle altre librerie
Jellyfin.

## Seerr e Jellyfin Helper

Sul mini PC le porte `5055` (frontend) e `5056` (diagnostica) rimangono
sul loopback. Tailscale Serve `8457` usa il frontend. Per il dominio Seerr,
Caddy accetta solo il connettore `cloudflared` su `10.203.253.2`, impone HTTPS
e disabilita la cache. Rimuove `X-Api-Key` e `X-Api-User` dalle richieste
pubbliche. Il lookup TVDB passa dal frontend con verifica della sessione.
Il webhook del bridge e il downloader restano privati.

Jellyfin Helper usa `http://seerr:5055` sulla rete Docker `web`, quindi l'API
key non attraversa la LAN né Internet. La directory di configurazione Seerr,
che contiene account, sessioni e API key, entra nel backup Restic cifrato.

Seerr non monta i media. In modalità priorità è il bridge a contattare
Radarr e Sonarr sulla rete Docker. Radarr, Sonarr, Prowlarr e qBittorrent pubblicano i rispettivi
backend soltanto su `127.0.0.1`; l'accesso umano passa da Tailscale Serve.
La porta peer qBittorrent non è pubblicata e UPnP/NAT-PMP restano disabilitati:
non sono richiesti inoltri sul router. Le attività di pulizia di Jellyfin Helper
restano in `Dry Run` finché i risultati non sono stati controllati.

Con qBittorrent 5.2 la validazione dell'header `Host` rifiuta le porte esterne
usate da Tailscale Serve anche quando il dominio è in whitelist. Per questo la
sola validazione `Host` interna è disabilitata; autenticazione, protezione CSRF
e anti-clickjacking restano attive. Il backend continua ad ascoltare soltanto
su `127.0.0.1:8086`, quindi né LAN né Internet possono raggiungerlo direttamente.
La password casuale è conservata con mode `0600` in
`/etc/raspberry-server/video-automation.env`, incluso nel backup cifrato.

## Stack musicale

Tutti i pannelli musicali sono pubblicati nella sola Tailnet tramite Tailscale
Serve; i rispettivi container restano legati a `127.0.0.1`. Le card Homepage
contengono i collegamenti Tailnet, senza esporre nulla alla LAN o a Internet.

La porta Soulseek `50300/tcp` non viene pubblicata da Docker né inoltrata sul
router. slskd usa soltanto connessioni in uscita e non condivide directory.
L'eventuale apertura futura è un'eccezione al modello Tailnet-only e richiede
una valutazione separata di firewall, router, aggiornamenti e contenuti
condivisi.

Navidrome monta l'intera radice musicale in sola lettura. Aurral vede la
libreria permanente in sola lettura e può scrivere soltanto il proprio output
e consumare i download slskd completati.

Il dominio pubblico Navidrome viene filtrato da Caddy: soltanto `GET`, `HEAD` e
`OPTIONS` sotto `/share` raggiungono il container. Il token del link è una
credenziale bearer e va revocato se viene inoltrato alla persona sbagliata.
Navidrome non supporta password per singolo link; usare Nextcloud quando la
password è necessaria.

## Nextcloud pubblico

L'accesso pubblico alla UI e a WebDAV richiede
`NEXTCLOUD_PUBLIC_ENABLED=true`. Nextcloud verifica account, 2FA e permessi.
Un link senza password è una credenziale: chi lo riceve ha accesso fino alla
revoca o alla scadenza.

Cloudflared e Caddy condividono una rete separata. Caddy accetta il traffico
del dominio Nextcloud solo dall'IP del connettore e sostituisce
`X-Forwarded-For` con l'IP comunicato da Cloudflare. Apache mantiene l'IP del
proxy e Nextcloud si fida solo dell'IP di Caddy sulla rete dedicata. Questo
permette alla protezione brute-force di usare l'IP reale del client. Caddy
invia `Cache-Control: private, no-store` e omette URI, query e header dai
suoi log di accesso; configurare anche Bypass cache in Cloudflare.
Per attivazione, verifica e rollback: [guida Nextcloud](public-sharing.md).

## Storage di rete

Un mount NAS assente non deve essere sostituito da una normale directory
locale. `check-media-mount.sh` richiede sia un mount reale sia il marker
`.piserver-media`. Le credenziali SMB, se usate, hanno mode `0600`.

Il media remoto non è coperto dal backup Restic di configurazione. Un guasto del
disco da 4 TB comporterà la perdita dei file finché non verrà predisposta una
seconda copia.

## Raspberry `rack-pi` e backup remoto

Rest Server ascolta soltanto sull'IPv4 Tailscale di `rack-pi`, usa autenticazione
bcrypt e modalità append-only/private-repos. HTTP non è esposto alla LAN: il
trasporto è protetto da Tailscale e i pack Restic sono già cifrati end-to-end.
Le operazioni distruttive `forget` e `prune` avvengono soltanto localmente sul
Raspberry dopo avere fermato l'endpoint remoto.

Il mini PC non accetta una shell amministrativa dal Raspberry. L'utente
`pibackup` ha password bloccata, chiave Ed25519 limitata all'IP Tailscale del
Raspberry, opzione OpenSSH `restrict`, forced command e una sola regola sudo
senza argomenti. La host key del mini PC viene confrontata fuori banda e poi
fissata in un `known_hosts` root-only. L'automazione usa OpenSSH sulla porta
dedicata 2222, limitata al solo `pibackup`, perché la porta Tailnet 22 continua
a essere gestita da Tailscale SSH per gli accessi interattivi.

Il repository delle configurazioni del Raspberry usa password e percorso
separati e non è raggiungibile dalle credenziali `minipc`. La chiavetta storica
viene conservata offline dopo la migrazione. Rimane accettato il rischio di sito
singolo: non esiste una copia off-site contro furto, incendio o perdita
simultanea del rack.

## Pi-hole e Tailscale

Pi-hole ascolta su tutte le interfacce host per servire LAN e Tailnet, ma la
porta 53 non deve essere inoltrata da Internet. Il server usa
`tailscale set --accept-dns=false` per evitare di interrogare sé stesso.

Nella console Tailscale, l'IPv4 Tailnet del mini PC viene configurato come
nameserver globale con **Override local DNS**. MagicDNS resta attivo.

Pi-hole resta un filtro DNS, non una protezione completa contro URL arbitrari o SSRF:
gli strumenti HTTP e RSS controllati dal modello devono usare destinazioni
fisse o validate.

## Cloud gaming

Il controller gaming è un processo host distinto da `monitoring-api`: la
seconda resta read-only. Il backend ascolta esclusivamente su `127.0.0.1:8084`
e riceve richieste umane tramite Tailscale Serve `8455`. Autorizza soltanto i
login elencati e si fida degli header di identità perché una connessione di
rete non può raggiungere direttamente il loopback. Le azioni web richiedono
anche un token CSRF effimero.

Il magic packet contiene soltanto il MAC fisso configurato e viene inviato al
broadcast LAN fisso. Lo spegnimento usa una chiave Ed25519 dedicata, host key
verificata fuori banda, IP Tailscale del mini PC come unica sorgente e un
forced command Windows che rifiuta shell, SFTP e comandi diversi da
`shutdown`. Lo script avvia un'attività Task Scheduler predefinita come
`SYSTEM`. L'identità SSH `20tom` è amministrativa. Il vincolo di sicurezza
dipende dal comando imposto da OpenSSH, dalla protezione dello script e dal
file di chiavi dedicato. Password SSH, terminale e inoltro sono disabilitati.
L'utente `gaming` è escluso da SSH.

Sunshine e OpenSSH sul PC Windows accettano soltanto sorgenti Tailnet tramite
Windows Firewall; UPnP resta disabilitato. Il token condiviso con i callback
Sunshine può soltanto marcare inizio/fine sessione e non accende né spegne il
PC. Non esiste alcuno spegnimento automatico per inattività: l'arresto richiede
sempre una richiesta manuale autenticata dalla pagina del controller.

Windows 10 Home 22H2 non riceve gli aggiornamenti di sicurezza ordinari dopo
il 14 ottobre 2025. Per questa macchina è accettato temporaneamente il rischio
residuo senza ESU; l'isolamento Tailnet riduce l'esposizione in ingresso ma non
sostituisce le patch contro contenuti, launcher o software vulnerabile.

## Manutenzione

- Applicare regolarmente gli aggiornamenti di sicurezza Debian.
- Aggiornare le immagini soltanto dopo un backup e la lettura delle release
  notes.
- Controllare mensilmente `docker compose ps`, `systemctl --failed`,
  `systemctl list-timers`, `tailscale status` e i log Restic.
- Disabilitare UPnP sul router se non necessario.
- Non committare `.env`, credenziali SMB, database o esportazioni Vaultwarden.
