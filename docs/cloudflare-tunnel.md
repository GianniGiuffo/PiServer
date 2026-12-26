# Pubblicare il sito con Cloudflare Tunnel

Il percorso HTTPS pubblico è:

```text
Browser (HTTPS) -> Cloudflare -> encrypted outbound tunnel -> cloudflared -> Caddy -> sito
```

Il tunnel funziona anche con CGNAT perché il mini PC apre una connessione
uscente verso Cloudflare. [PairDrop, Jellyfin e AlterSend](direct-access.md)
usano invece gli inoltri IPv4 del FRITZ!Box. PairDrop e Jellyfin condividono
la porta `443/TCP` e usano record Cloudflare in modalità **DNS only**.

## 1. Portare il DNS del dominio su Cloudflare

1. Accedere a Cloudflare e scegliere **Add a domain**.
2. Inserire `tommasofrancescon.it`.
3. Confrontare i record rilevati e conservare tutti quelli necessari per posta
   e verifiche: in particolare `MX`, `TXT`, SPF, DKIM e DMARC.
4. Presso il registrar sostituire i nameserver autorevoli con quelli indicati
   da Cloudflare.
5. Attendere che la zona risulti **Active**. Non cancellare i record della
   posta.

I record del tunnel verranno creati in seguito. Non puntare record pubblici
all'indirizzo Tailscale o a un indirizzo CGNAT.

## 2. Configurare il tunnel gestito

1. Aprire **Networking** > **Tunnels** > **Create a tunnel**.
2. Riutilizzare il tunnel esistente durante la migrazione oppure crearne uno
   chiamato `pi-server`.
3. Nella schermata di installazione scegliere **Docker** e copiare soltanto il
   token dopo `--token`. Non eseguire il comando mostrato: il connettore è già
   incluso nel Compose.
4. Sul mini PC modificare il file locale:

```bash
cd /opt/raspberry-server
nano .env
```

5. Inserire il token tra apici:

```dotenv
CLOUDFLARE_TUNNEL_TOKEN='paste-the-entire-token-here'
```

6. Avviare o ricreare lo stack e controllare il connettore:

```bash
docker compose up -d
docker compose ps cloudflared caddy
docker compose logs --tail=100 cloudflared
```

Attendere che Cloudflare mostri il connettore come **Healthy**.

## 3. Hostname pubblici

In Cloudflare aprire **Networking** > **Tunnels** > `pi-server` > **Routes** >
**Add route** > **Published application**. Selezionare **HTTP** e usare
`http://caddy:80` come URL del servizio. `caddy` è il nome interno Docker.

| Public hostname | Service URL |
| --- | --- |
| `tommasofrancescon.it` | `http://caddy:80` |
| `cloud.tommasofrancescon.it` | `http://caddy:80`, [seguendo la procedura Nextcloud](public-sharing.md) |
| `music.tommasofrancescon.it` | `http://caddy:80`, [solo condivisioni Navidrome](public-sharing.md#navidrome) |
| `seerr.tommasofrancescon.it` | `http://caddy:80`, [login Seerr](#seerr) |
| `penpot.tommasofrancescon.it` | `http://caddy:8089`, [dopo aver verificato inviti e SMTP](penpot.md#collaboratori-esterni) |

Per un secondo sito aggiungere una route dopo aver impostato `SITE_2_DOMAIN`.
Vaultwarden usa Tailscale Serve sulla porta `8469`. Rimuovere l'eventuale
route del vecchio hostname dal tunnel e il relativo record DNS pubblico.
Non pubblicare Homepage, Immich,
Jellyfin, Pi-hole, Uptime Kuma, l'editor n8n o la chat n8n. Gli endpoint n8n
restano raggiungibili esclusivamente tramite Tailscale.

### Seerr

Sul mini PC il dominio è definito da `SEERR_PUBLIC_DOMAIN=seerr.tommasofrancescon.it`
nel file `.env`. Su una nuova installazione, completare prima il
[setup privato](service-setup.md#seerr), quindi applicare il dominio con
`docker compose up -d --no-deps caddy`. Il percorso privato su Tailscale
`8457` resta disponibile anche senza DNS pubblico.

Per attivare la pubblicazione, scegliere in **Networking → Tunnels** il tunnel
che serve già `cloud.tommasofrancescon.it`. In **Routes → Add route → Published
application** impostare i campi seguenti e premere **Save**.

| Campo | Valore |
| --- | --- |
| Subdomain | `seerr` |
| Domain | `tommasofrancescon.it` |
| Path | lasciare vuoto |
| Service | tipo `HTTP`, indirizzo `caddy:80` |
| HTTP Host Header | lasciare vuoto per conservare l’hostname pubblico |

La [dashboard crea il record DNS](https://developers.cloudflare.com/tunnel/concepts/routing/)
quando si salva la [route](https://developers.cloudflare.com/cloudflare-one/networks/routes/add-routes/).
Non serve un inoltro sul router. Il connettore raggiunge Caddy sulla rete
Docker `tunnel-ingress`. Non indirizzare il tunnel a `localhost` o al downloader.

Con Tailscale disattivato e una finestra privata, aprire
`https://seerr.tommasofrancescon.it/login`, verificare l’accesso con un
account ordinario e controllare la watchlist. Prima del login,
`/api/v1/auth/me` deve rispondere `401`. Per sospendere l’accesso esterno
rimuovere la sola route Seerr e verificare che il relativo record DNS sia
stato rimosso.

## 4. Verificare il percorso pubblico

Con il Wi-Fi disattivato su un telefono aprire:

- `https://tommasofrancescon.it`

Il sito restituisce una risposta 404 di Caddy finché non è configurato il
deploy statico. Questo conferma comunque il funzionamento del tunnel; poi va
configurato `site-1` e, solo se serve, `site-2`.

## Note di sicurezza

- Il browser usa HTTPS, il tunnel è cifrato e Caddy è raggiungibile soltanto
  dalla rete Docker privata.
- Non salvare il token del tunnel in GitHub. `.env` è ignorato da Git e viene
  incluso nel backup Restic cifrato.
