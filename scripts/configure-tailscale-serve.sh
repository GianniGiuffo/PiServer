#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "Run with sudo after Tailscale is authenticated." >&2
  exit 1
fi

if [[ $(tailscale status --json | jq -r '.BackendState // empty') != "Running" ]]; then
  echo "Tailscale is not connected. Run: sudo tailscale up --ssh --hostname=mini-pc" >&2
  exit 1
fi

# Each application gets a dedicated Tailnet-only HTTPS port because most of
# these applications do not support being hosted below a URL subpath.
tailscale serve reset
tailscale serve --bg --https=443 --set-path=/ http://127.0.0.1:3000
if [[ -s "$(dirname -- "$0")/../config/direct-access/altersend/.runtime/code/relay-code" ]]; then
  tailscale serve --bg --https=443 --set-path=/altersend-code http://127.0.0.1:18087
fi
tailscale serve --bg --https=8443 --set-path=/ http://127.0.0.1:8083
tailscale serve --bg --https=8444 --set-path=/ http://127.0.0.1:8081
tailscale serve --bg --https=8445 --set-path=/ http://127.0.0.1:18084
tailscale serve --bg --https=8446 --set-path=/ http://127.0.0.1:8096
tailscale serve --bg --https=8447 --set-path=/ http://127.0.0.1:2283
tailscale serve --bg --https=8448 --set-path=/ http://127.0.0.1:3001
tailscale serve --bg --https=8449 --set-path=/ http://127.0.0.1:5678
tailscale serve --bg --https=8450 --set-path=/ http://127.0.0.1:8000
tailscale serve --bg --https=8451 --set-path=/ http://127.0.0.1:3002
tailscale serve --bg --https=8452 --set-path=/ http://127.0.0.1:4533
tailscale serve --bg --https=8453 --set-path=/ http://127.0.0.1:8686
tailscale serve --bg --https=8454 --set-path=/ http://127.0.0.1:5030
tailscale serve --bg --https=8455 --set-path=/ http://127.0.0.1:8084
tailscale serve --bg --https=8456 --set-path=/ http://127.0.0.1:8085
tailscale serve --bg --https=8457 --set-path=/ http://127.0.0.1:5055
tailscale serve --bg --https=8458 --set-path=/ http://127.0.0.1:7878
tailscale serve --bg --https=8459 --set-path=/ http://127.0.0.1:8989
tailscale serve --bg --https=8460 --set-path=/ http://127.0.0.1:9696
tailscale serve --bg --https=8461 --set-path=/ http://127.0.0.1:8086
tailscale serve --bg --https=8463 --set-path=/ http://127.0.0.1:8087
tailscale serve --bg --https=8464 --set-path=/ http://127.0.0.1:8088
tailscale serve --bg --https=8465 --set-path=/ http://127.0.0.1:9090
tailscale serve --bg --https=8466 --set-path=/ http://127.0.0.1:5656
tailscale serve --bg --https=8467 --set-path=/ http://127.0.0.1:25600
tailscale serve --bg --https=8468 --set-path=/ http://127.0.0.1:3003
tailscale serve --bg --https=8469 --set-path=/ http://127.0.0.1:8080
tailscale serve --bg --https=8470 --set-path=/ http://127.0.0.1:9001
tailscale serve --bg --https=8471 --set-path=/ http://127.0.0.1:5006
tailscale serve --bg --https=8472 --set-path=/ http://127.0.0.1:5007
tailscale serve --bg --https=8473 --set-path=/ http://127.0.0.1:34857

echo
echo "Private services configured:"
echo "  443  Homepage"
echo "  8443 private website"
echo "  8444 Pi-hole"
echo "  8445 Nextcloud"
echo "  8446 Jellyfin"
echo "  8447 Immich"
echo "  8448 Uptime Kuma"
echo "  8449 n8n"
echo "  8450 StreamingCommunity downloader"
echo "  8451 Aurral"
echo "  8452 Navidrome"
echo "  8453 Lidarr"
echo "  8454 slskd"
echo "  8455 Gaming PC controller"
echo "  8456 Pi-hole control"
echo "  8457 Seerr"
echo "  8458 Radarr"
echo "  8459 Sonarr"
echo "  8460 Prowlarr"
echo "  8461 qBittorrent"
echo "  8463 Stirling PDF"
echo "  8464 ONLYOFFICE Docs"
echo "  8465 Cockpit Files (install separately on the host)"
echo "  8466 Kapowarr"
echo "  8467 Komga"
echo "  8468 Omnibus"
echo "  8469 Vaultwarden"
echo "  8470 Penpot"
echo "  8471 Actual Budget (Conto Tommaso)"
echo "  8472 Actual Budget (Conto Chiara)"
echo "  8473 Simpastil"
echo
echo "Confirm with: tailscale serve status"
